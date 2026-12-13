"""SilverWatch AI 量化评测脚本：支持 Fallback / 真实 LLM / 消融对比（v1 vs v2 vs Fallback）。

用法（在 backend/ 目录下）：
  python -m eval.run_eval --mode fallback
  python -m eval.run_eval --mode compare --out ../docs/eval-report.json
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import json
import math
import time
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

from app.ai import llm_client
from app.ai.fallback import build_fallback
from app.ai.interpreter import LLMInterpretation, load_system_prompt
from app.ai.motion_semantics import extract_motion_semantics_from_series
from app.ai.proactive import _analyze_signals
from app.ai.rag import retrieve_knowledge
from app.core.timeutil import TZ_CN
from app.models.entities import EdgeEvent, Elder, TelemetryPoint

BENCHMARK_PATH = Path(__file__).parent / "benchmark_cases.json"
SYNTHETIC_DIR = Path(__file__).resolve().parent.parent.parent / "datasets" / "synthetic"
V1_PROMPT_PATH = Path(__file__).resolve().parent.parent / "app" / "ai" / "prompts" / "v1" / "interpret_system.md"


def _load_csv_series(csv_name: str, *, secondary: bool = False, struggle: bool = False) -> dict:
    path = SYNTHETIC_DIR / csv_name
    t_ms, ax, ay, az, mag, gx, gy, gz, state = [], [], [], [], [], [], [], [], []
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            t_ms.append(float(row["Timestamp_ms"]))
            x = float(row["AccX_g"])
            y = float(row["AccY_g"])
            z = float(row["AccZ_g"])
            rx = float(row["GyroX"])
            ry = float(row["GyroY"])
            rz = float(row["GyroZ"])
            ax.append(x)
            ay.append(y)
            az.append(z)
            m = math.sqrt(x * x + y * y + z * z)
            mag.append(m)
            gx.append(rx)
            gy.append(ry)
            gz.append(rz)
            if m >= 3.0:
                state.append(2)
            elif math.sqrt(rx * rx + ry * ry + rz * rz) >= 40:
                state.append(1)
            else:
                state.append(0)

    impact_idx = max(range(len(mag)), key=lambda i: mag[i])
    impact_t = t_ms[impact_idx]
    t_rel = [t - impact_t for t in t_ms]
    confirm_idx = min(len(t_rel) - 1, impact_idx + 75)
    for i in range(impact_idx, confirm_idx + 1):
        state[i] = 2
    for i in range(confirm_idx, len(state)):
        if "getup" in csv_name and i > confirm_idx + 10:
            state[i] = 1
        else:
            state[i] = 3

    if secondary and impact_idx + 12 < len(mag):
        mag[impact_idx + 5] = 0.95
        mag[impact_idx + 10] = 2.35
        ax[impact_idx + 10] = 1.9
        az[impact_idx + 10] = 1.38
    if struggle and confirm_idx + 18 < len(gy):
        for i in (confirm_idx + 6, confirm_idx + 7, confirm_idx + 8, confirm_idx + 14, confirm_idx + 15, confirm_idx + 16):
            gy[i] = 72.0
            state[i] = 3

    return {
        "t_rel_ms": t_rel,
        "acc_x_g": ax,
        "acc_y_g": ay,
        "acc_z_g": az,
        "acc_mag_g": mag,
        "gyro_x_dps": gx,
        "gyro_y_dps": gy,
        "gyro_z_dps": gz,
        "state": state,
        "impact_index": impact_idx,
        "confirm_index": confirm_idx,
        "rate_hz": 50,
    }


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(pct * (len(ordered) - 1))))
    return round(ordered[idx], 1)


def _score_output(case: dict, output: dict, cards: list[dict]) -> dict:
    sev_ok = output.get("severity") in case["expected_severities"]
    text = json.dumps(
        [
            output.get("headline", ""),
            output.get("narrative", ""),
            output.get("risk_factors", []),
            output.get("recommended_actions", []),
            output.get("reasoning_steps", []),
        ],
        ensure_ascii=False,
    )
    terms = case.get("expected_profile_terms", [])
    term_hits = sum(1 for t in terms if t in text)
    profile_hit_rate = (term_hits / len(terms)) if terms else 1.0

    motion_keywords = ("冲击前", "二次", "姿态", "倾角", "静止", "挣扎", "起身", "确认窗")
    motion_hits = sum(1 for kw in motion_keywords if kw in output.get("narrative", ""))
    motion_coverage = min(1.0, motion_hits / 3.0)

    valid_kb_ids = {c["kb_id"] for c in cards}
    cited = output.get("knowledge_citations") or []
    cited_ids = [c["kb_id"] if isinstance(c, dict) else c for c in cited]
    valid_citations = [kb for kb in cited_ids if kb in valid_kb_ids]
    citation_valid = len(cited_ids) == len(valid_citations)
    has_citation = len(valid_citations) > 0

    return {
        "severity_ok": sev_ok,
        "profile_hit_rate": profile_hit_rate,
        "motion_coverage": motion_coverage,
        "has_citation": has_citation,
        "citation_valid": citation_valid,
    }


async def _eval_incident_track(cases: list[dict], track: str) -> dict:
    latencies: list[float] = []
    schema_ok = 0
    scores: list[dict] = []

    for case in cases:
        series = _load_csv_series(
            case["csv_name"],
            secondary=bool(case.get("secondary_impact_override")),
            struggle=bool(case.get("struggle_override")),
        )
        semantics = extract_motion_semantics_from_series(**series)
        tags = list(case["health_profile"].get("chronic_conditions", [])) + list(case["health_profile"].get("home_hazards", []))
        if case["living_alone"]:
            tags.append("独居")
        if case["alarm_cleared"]:
            tags.append("自行起身")
        else:
            tags.extend(["持续静止", "no_getup"])
        if semantics.get("secondary_impact_detected"):
            tags.extend(["二次磕碰", "secondary_impact"])
        if semantics.get("struggle_attempt_count", 0) > 0:
            tags.extend(["挣扎", "struggle"])

        cards, rag_mode = await retrieve_knowledge(
            f"{case['title']} {' '.join(tags)}",
            tags=tags,
            categories=["emergency_triage", "chronic_care", "home_safety"],
            top_k=4,
        )

        features = {
            "peak_acc_g": case["peak_acc_g"],
            "confirm_latency_ms": case["confirm_latency_ms"],
            "still_duration_ms": case["still_duration_ms"],
            "still_window_ms": 1500,
            "alarm_cleared": case["alarm_cleared"],
            "source": "synthetic",
            "replayed_after_outage": False,
            "living_alone": case["living_alone"],
            "elder_age": case["elder_age"],
            "health_profile": case["health_profile"],
            "motion_semantics": semantics,
            "knowledge_cards": cards,
            "rag_mode": rag_mode,
        }

        t0 = time.perf_counter()
        try:
            if track == "fallback":
                out = build_fallback(features)
                schema_ok += 1
            elif track == "v1_ablation":
                v1_features = {
                    k: features[k]
                    for k in (
                        "peak_acc_g", "confirm_latency_ms", "still_duration_ms",
                        "still_window_ms", "alarm_cleared", "source",
                        "replayed_after_outage", "living_alone",
                    )
                }
                raw = await llm_client.chat_json(
                    V1_PROMPT_PATH.read_text(encoding="utf-8"),
                    json.dumps(v1_features, ensure_ascii=False),
                    tier="fast",
                )
                out = llm_client.parse_json_object(raw)
                if "severity" not in out or "narrative" not in out:
                    raise ValueError("v1 输出缺少关键字段")
                schema_ok += 1
            else:  # v2_full
                raw = await llm_client.chat_json(
                    load_system_prompt(),
                    json.dumps({k: v for k, v in features.items() if k != "rag_mode"}, ensure_ascii=False),
                    tier="fast",
                )
                parsed = LLMInterpretation.model_validate(llm_client.parse_json_object(raw))
                schema_ok += 1
                cards_by_id = {c["kb_id"]: c for c in cards}
                out = parsed.model_dump()
                out["knowledge_citations"] = [
                    cards_by_id[kb_id] for kb_id in dict.fromkeys(parsed.cited_kb_ids) if kb_id in cards_by_id
                ]
            latencies.append((time.perf_counter() - t0) * 1000)
            scores.append(_score_output(case, out, cards))
        except Exception:  # noqa: BLE001
            latencies.append((time.perf_counter() - t0) * 1000)
            scores.append({
                "severity_ok": False,
                "profile_hit_rate": 0.0,
                "motion_coverage": 0.0,
                "has_citation": False,
                "citation_valid": True,
            })

    n = len(cases) or 1
    return {
        "track": track,
        "case_count": len(cases),
        "schema_pass_rate": round(schema_ok / n, 4),
        "latency_ms": {
            "p50": _percentile(latencies, 0.50),
            "p95": _percentile(latencies, 0.95),
            "max": round(max(latencies), 1) if latencies else 0.0,
        },
        "severity_accuracy": round(sum(1 for s in scores if s["severity_ok"]) / n, 4),
        "profile_hit_rate": round(sum(s["profile_hit_rate"] for s in scores) / n, 4),
        "motion_semantics_coverage": round(sum(s["motion_coverage"] for s in scores) / n, 4),
        "rag_citation_rate": round(sum(1 for s in scores if s["has_citation"]) / n, 4),
        "citation_zero_hallucination_rate": round(sum(1 for s in scores if s["citation_valid"]) / n, 4),
    }


def _eval_proactive_cases(proactive_cases: list[dict]) -> dict:
    now_local = datetime(2026, 12, 13, 10, 0, tzinfo=TZ_CN)
    now_naive = now_local.replace(tzinfo=None)
    elder = SimpleNamespace(
        living_mode="居家独居",
        health_profile={"fall_history_90d": 1},
    )

    tp = fp = tn = fn = 0
    details = []
    for case in proactive_cases:
        pattern = case["pattern"]
        points: list[TelemetryPoint] = []
        events: list[EdgeEvent] = []

        # 基线（前 4 天）
        for day in (5, 4, 3, 2):
            day_ts = (now_naive - timedelta(days=day)).replace(hour=10, minute=0)
            for i in range(20):
                points.append(TelemetryPoint(
                    device_id="bs-eval",
                    ts=day_ts + timedelta(seconds=i * 20),
                    ts_iso="",
                    acc_g=[0.05, 0.1, 1.0],
                    acc_peak_g=1.18,
                    gyro_peak_dps=32.0,
                    csi_var=20,
                    state=1 if i < 12 else 0,
                ))
            night_ts = (now_naive - timedelta(days=day)).replace(hour=2, minute=0)
            for i in range(12):
                points.append(TelemetryPoint(
                    device_id="bs-eval",
                    ts=night_ts + timedelta(seconds=i * 20),
                    ts_iso="",
                    acc_g=[0.02, 0.03, 0.99],
                    acc_peak_g=1.01,
                    gyro_peak_dps=4.0,
                    csi_var=12,
                    state=0,
                ))

        # 近 24h
        day_rec = now_naive - timedelta(hours=2)
        walk_n = 2 if pattern in ("activity_drop", "compound") else 12
        for i in range(20):
            walking = i < walk_n
            gait_high = walking and pattern == "compound"
            points.append(TelemetryPoint(
                device_id="bs-eval",
                ts=day_rec + timedelta(seconds=i * 20),
                ts_iso="",
                acc_g=[0.2, 0.2, 1.3],
                acc_peak_g=1.82 if gait_high else (1.18 if walking else 1.01),
                gyro_peak_dps=136.0 if gait_high else (32.0 if walking else 4.0),
                csi_var=22,
                state=1 if walking else 0,
            ))

        night_rec = now_naive.replace(hour=1, minute=30)
        if pattern in ("nocturnal", "compound"):
            for bout in range(3):
                for i in range(7):
                    walking = i < 6
                    points.append(TelemetryPoint(
                        device_id="bs-eval",
                        ts=night_rec + timedelta(minutes=bout * 45, seconds=i * 5),
                        ts_iso="",
                        acc_g=[0.2, 0.3, 1.4],
                        acc_peak_g=1.74 if walking else 1.01,
                        gyro_peak_dps=132.0 if walking else 4.0,
                        csi_var=24,
                        state=1 if walking else 0,
                    ))
        else:
            for i in range(12):
                points.append(TelemetryPoint(
                    device_id="bs-eval",
                    ts=night_rec + timedelta(seconds=i * 20),
                    ts_iso="",
                    acc_g=[0.02, 0.03, 0.99],
                    acc_peak_g=1.01,
                    gyro_peak_dps=4.0,
                    csi_var=12,
                    state=0,
                ))

        if pattern in ("near_miss", "compound"):
            for idx in range(1, 3):
                events.append(EdgeEvent(
                    event_id=f"ev_{case['case_id']}_{idx}",
                    device_id="bs-eval",
                    boot_id=1,
                    evt_seq=idx,
                    type="fall.cancelled",
                    source="synthetic",
                    occurred_at="",
                    ts=now_naive - timedelta(hours=12 * idx),
                    time_quality="estimated",
                    received_at="",
                    payload={},
                ))

        score, _, signals, _ = _analyze_signals(points, events, [], elder, now_local)
        predicted_pos = score >= 30
        expected_pos = bool(case["expected_positive"])
        if predicted_pos and expected_pos:
            tp += 1
        elif predicted_pos and not expected_pos:
            fp += 1
        elif not predicted_pos and not expected_pos:
            tn += 1
        else:
            fn += 1
        details.append({
            "case_id": case["case_id"],
            "risk_score": score,
            "detected_signals": [s.code for s in signals],
            "expected_signals": case["expected_signals"],
        })

    precision = tp / (tp + fp) if (tp + fp) else 1.0
    recall = tp / (tp + fn) if (tp + fn) else 1.0
    return {
        "case_count": len(proactive_cases),
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "details": details,
    }


async def run_evaluation(mode: str) -> dict:
    data = json.loads(BENCHMARK_PATH.read_text(encoding="utf-8"))
    inc_cases = data["incident_cases"]
    pro_cases = data["proactive_cases"]

    tracks: list[dict] = []
    if mode in ("fallback", "compare"):
        tracks.append(await _eval_incident_track(inc_cases, "fallback"))
    if mode in ("llm", "compare"):
        try:
            llm_client.get_client("fast")
            if mode == "compare":
                tracks.append(await _eval_incident_track(inc_cases, "v1_ablation"))
            tracks.append(await _eval_incident_track(inc_cases, "v2_full"))
        except llm_client.LLMNotConfigured as exc:
            tracks.append({"track": "llm_skipped", "reason": str(exc)})

    proactive_result = _eval_proactive_cases(pro_cases)
    return {
        "mode": mode,
        "incident_tracks": tracks,
        "proactive_10hz": proactive_result,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="SilverWatch AI 量化评测")
    parser.add_argument("--mode", choices=["fallback", "llm", "compare"], default="fallback")
    parser.add_argument("--out", default="")
    args = parser.parse_args()
    result = asyncio.run(run_evaluation(args.mode))
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
