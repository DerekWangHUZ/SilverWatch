"""双模混合 RAG 适老护理知识检索器（MaaS Embeddings + 本地 BM25/Tag）。

设计要点：
- 零外部向量库依赖：24 条原子护理知识卡直接加载自 guidelines.json；
- 配置了 LLM_EMBEDDING_MODEL 时：按知识库 SHA256 与模型名缓存向量，使用余弦相似度
  与本地 BM25+Tag 排名执行 Reciprocal Rank Fusion（RRF）；
- 未配置 Embedding 或请求超时/异常时：无感降级为纯本地 BM25 + 结构化标签检索（<=5ms）。
"""
from __future__ import annotations

import hashlib
import json
import logging
import math
import re
from pathlib import Path

from app.ai import llm_client
from app.core.config import get_settings

logger = logging.getLogger(__name__)

_KNOWLEDGE_PATH = Path(__file__).parent / "knowledge" / "guidelines.json"
_CACHE_DIR = Path(__file__).parent / "knowledge" / ".cache"

_CARDS_CACHE: list[dict] | None = None
_CARDS_HASH: str | None = None
_EMBED_CACHE: dict[str, list[list[float]]] = {}


def _load_cards() -> tuple[list[dict], str]:
    global _CARDS_CACHE, _CARDS_HASH
    if _CARDS_CACHE is not None and _CARDS_HASH is not None:
        return _CARDS_CACHE, _CARDS_HASH
    raw = _KNOWLEDGE_PATH.read_text(encoding="utf-8")
    _CARDS_HASH = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
    _CARDS_CACHE = json.loads(raw)
    return _CARDS_CACHE, _CARDS_HASH


def list_all_cards() -> list[dict]:
    cards, _ = _load_cards()
    return list(cards)


def get_card(kb_id: str) -> dict | None:
    cards, _ = _load_cards()
    for c in cards:
        if c["kb_id"] == kb_id:
            return c
    return None


def _tokenize(text: str) -> list[str]:
    """中英文混合分词：英文/数字词 + 中文单字与二元组（bigram）。"""
    text = text.lower()
    tokens: list[str] = re.findall(r"[a-z0-9_]+", text)
    cjk_runs = re.findall(r"[\u4e00-\u9fff]+", text)
    for run in cjk_runs:
        for i, ch in enumerate(run):
            tokens.append(ch)
            if i + 1 < len(run):
                tokens.append(run[i : i + 2])
    return tokens


def _bm25_scores(query_tokens: list[str], docs_tokens: list[list[str]]) -> list[float]:
    n_docs = len(docs_tokens)
    if not n_docs or not query_tokens:
        return [0.0] * n_docs
    avg_dl = sum(len(d) for d in docs_tokens) / n_docs or 1.0
    df: dict[str, int] = {}
    for doc in docs_tokens:
        for tok in set(doc):
            df[tok] = df.get(tok, 0) + 1

    k1, b = 1.5, 0.75
    scores: list[float] = []
    q_set = set(query_tokens)
    for doc in docs_tokens:
        dl = len(doc) or 1
        tf: dict[str, int] = {}
        for tok in doc:
            tf[tok] = tf.get(tok, 0) + 1
        score = 0.0
        for tok in q_set:
            if tok not in tf:
                continue
            freq = tf[tok]
            idf = math.log(1.0 + (n_docs - df.get(tok, 0) + 0.5) / (df.get(tok, 0) + 0.5))
            denom = freq + k1 * (1.0 - b + b * dl / avg_dl)
            score += idf * (freq * (k1 + 1.0)) / denom
        scores.append(score)
    return scores


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na < 1e-9 or nb < 1e-9:
        return 0.0
    return dot / (na * nb)


async def _ensure_corpus_embeddings(cards: list[dict], corpus_hash: str) -> list[list[float]] | None:
    s = get_settings()
    model_name = s.llm_embedding_model.strip()
    if not model_name:
        return None
    cache_key = f"{corpus_hash}:{model_name}"
    if cache_key in _EMBED_CACHE:
        return _EMBED_CACHE[cache_key]

    safe_model = re.sub(r"[^a-zA-Z0-9_.-]+", "_", model_name)
    disk_file = _CACHE_DIR / f"{corpus_hash}_{safe_model}.json"
    if disk_file.exists():
        try:
            loaded = json.loads(disk_file.read_text(encoding="utf-8"))
            if isinstance(loaded, list) and len(loaded) == len(cards):
                _EMBED_CACHE[cache_key] = loaded
                return loaded
        except Exception:  # noqa: BLE001
            pass

    texts = [
        f"{c['title']} | {' '.join(c['tags'])} | {c['summary']}"
        for c in cards
    ]
    vecs = await llm_client.embed_texts(texts)
    if vecs is None or len(vecs) != len(cards):
        return None

    _EMBED_CACHE[cache_key] = vecs
    try:
        _CACHE_DIR.mkdir(parents=True, exist_ok=True)
        disk_file.write_text(json.dumps(vecs), encoding="utf-8")
    except Exception:  # noqa: BLE001
        logger.debug("知识库向量缓存写入磁盘失败，保留内存缓存")
    return vecs


async def retrieve_knowledge(
    query: str,
    *,
    tags: list[str] | None = None,
    categories: list[str] | None = None,
    top_k: int = 4,
) -> tuple[list[dict], str]:
    """检索 Top-K 护理知识卡片，返回 (cards, rag_mode)。

    rag_mode: "hybrid_embedding" | "local_bm25"
    """
    cards, corpus_hash = _load_cards()
    filtered = [
        c for c in cards
        if not categories or c["category"] in categories
    ]
    if not filtered:
        filtered = list(cards)

    tag_set = {t.strip().lower() for t in (tags or []) if t and t.strip()}
    q_text = f"{query} {' '.join(tag_set)}".strip()
    q_tokens = _tokenize(q_text)
    docs_tokens = [
        _tokenize(f"{c['title']} {' '.join(c['tags'])} {c['summary']}")
        for c in filtered
    ]
    bm25 = _bm25_scores(q_tokens, docs_tokens)

    local_scored: list[tuple[int, float]] = []
    for idx, card in enumerate(filtered):
        card_tags = {t.lower() for t in card["tags"]}
        exact_hits = sum(
            1 for t in tag_set
            if t in card_tags or any(t in ct or ct in t for ct in card_tags)
        )
        score = bm25[idx] + exact_hits * 2.5
        local_scored.append((idx, score))
    local_ranked = [idx for idx, _ in sorted(local_scored, key=lambda x: x[1], reverse=True)]

    # 尝试 MaaS Embedding 混合检索（RRF）
    rag_mode = "local_bm25"
    final_indices = local_ranked
    corpus_vecs = await _ensure_corpus_embeddings(cards, corpus_hash)
    if corpus_vecs is not None and q_text:
        q_vecs = await llm_client.embed_texts([q_text])
        if q_vecs and len(q_vecs) == 1:
            q_vec = q_vecs[0]
            id_to_full_idx = {c["kb_id"]: i for i, c in enumerate(cards)}
            vec_scored = [
                (idx, _cosine(q_vec, corpus_vecs[id_to_full_idx[card["kb_id"]]]))
                for idx, card in enumerate(filtered)
            ]
            vec_ranked = [idx for idx, _ in sorted(vec_scored, key=lambda x: x[1], reverse=True)]

            rrf_k = 60.0
            rrf: dict[int, float] = {}
            for rank, idx in enumerate(local_ranked):
                rrf[idx] = rrf.get(idx, 0.0) + 1.0 / (rrf_k + rank + 1)
            for rank, idx in enumerate(vec_ranked):
                rrf[idx] = rrf.get(idx, 0.0) + 1.0 / (rrf_k + rank + 1)
            final_indices = sorted(range(len(filtered)), key=lambda i: rrf.get(i, 0.0), reverse=True)
            rag_mode = "hybrid_embedding"

    selected = [filtered[i] for i in final_indices[:top_k]]
    return selected, rag_mode
