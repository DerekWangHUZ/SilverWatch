"""业务主键生成：ULID 字符串，前缀区分实体。"""
from ulid import ULID


def new_id(prefix: str) -> str:
    """生成如 inc_01JF5X9A2K... 的业务主键。"""
    return f"{prefix}_{ULID()}"
