"""导出前后端契约唯一真值：docs/contracts/openapi.yaml。

用法：python scripts/export_contracts.py
由 FastAPI 自动生成 OpenAPI 文档并落盘，供前端 openapi-typescript 生成静态类型。
不依赖第三方 YAML 库：内置轻量块式序列化器（OpenAPI 结构仅含 dict/list/标量）。
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.main import create_app

ROOT = Path(__file__).resolve().parent.parent.parent
CONTRACTS = ROOT / "docs" / "contracts"


def _scalar(value) -> str:
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, (int, float)):
        return str(value)
    s = str(value)
    if s == "" or any(c in s for c in ":{}[],&*#?|-<>=!%@`\"'\n") or s != s.strip():
        return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'
    return s


def _dump(value, indent: int = 0) -> list[str]:
    pad = "  " * indent
    lines: list[str] = []
    if isinstance(value, dict):
        for k, v in value.items():
            key = _scalar(k).strip('"') if isinstance(k, str) else str(k)
            if isinstance(v, dict):
                if v:
                    lines.append(f"{pad}{key}:")
                    lines.extend(_dump(v, indent + 1))
                else:
                    lines.append(f"{pad}{key}: {{}}")
            elif isinstance(v, list):
                if v:
                    lines.append(f"{pad}{key}:")
                    lines.extend(_dump(v, indent + 1))
                else:
                    lines.append(f"{pad}{key}: []")
            else:
                lines.append(f"{pad}{key}: {_scalar(v)}")
    elif isinstance(value, list):
        for item in value:
            if isinstance(item, dict):
                if not item:
                    lines.append(f"{pad}- {{}}")
                    continue
                head = True
                for k, v in item.items():
                    key = str(k)
                    marker = f"{pad}- " if head else f"{pad}  "
                    head = False
                    if isinstance(v, (dict, list)) and v:
                        lines.append(f"{marker}{key}:")
                        lines.extend(_dump(v, indent + 2))
                    elif isinstance(v, dict):
                        lines.append(f"{marker}{key}: {{}}")
                    elif isinstance(v, list):
                        lines.append(f"{marker}{key}: []")
                    else:
                        lines.append(f"{marker}{key}: {_scalar(v)}")
            elif isinstance(item, list):
                lines.append(f"{pad}- [\"" + "\", \"".join(str(x) for x in item) + "\"]")
            else:
                lines.append(f"{pad}- {_scalar(item)}")
    return lines


def dump_yaml(value) -> str:
    return "\n".join(_dump(value)) + "\n"


def main() -> None:
    app = create_app()
    spec = app.openapi()
    CONTRACTS.mkdir(parents=True, exist_ok=True)
    out = CONTRACTS / "openapi.yaml"
    out.write_text(dump_yaml(spec), encoding="utf-8")
    print(f"已导出 {out}")


if __name__ == "__main__":
    main()
