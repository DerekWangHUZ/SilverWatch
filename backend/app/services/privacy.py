"""隐私白名单硬约束（创新点②，§1.9.2）。

Pydantic extra="forbid" 已在 Schema 层拦截未知字段；本模块再做值级黑名单扫描，
双保险拦截：图像/Base64、局域网预览地址、热点 SSID/密码等强隐私内容。
"""
import re

# 键名黑名单（子串匹配，大小写不敏感）
FORBIDDEN_KEY_PATTERNS = [
    "image", "jpeg", "jpg", "png", "photo", "picture", "snapshot_url",
    "base64", "ssid", "wifi_password", "password", "id_card", "phone",
]

# 值内容黑名单
_LAN_ADDR = re.compile(r"https?://192\.168\.")
_DATA_IMAGE = re.compile(r"data:image")
_BASE64_RUN = re.compile(r"^[A-Za-z0-9+/]{256,}={0,2}$")
_CN_MOBILE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
_CN_ID_CARD = re.compile(
    r"(?<!\d)[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?!\d)"
)


def scan_privacy(obj: object, key_path: str = "") -> str | None:
    """递归扫描；发现违规返回原因描述，否则返回 None。"""
    if isinstance(obj, dict):
        for k, v in obj.items():
            kl = str(k).lower()
            for pat in FORBIDDEN_KEY_PATTERNS:
                if pat in kl:
                    return f"字段 {key_path}.{k} 命中隐私黑名单（{pat}）"
            reason = scan_privacy(v, f"{key_path}.{k}")
            if reason:
                return reason
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            reason = scan_privacy(v, f"{key_path}[{i}]")
            if reason:
                return reason
    elif isinstance(obj, str):
        if _LAN_ADDR.search(obj) or _DATA_IMAGE.search(obj):
            return f"{key_path or '值'} 包含局域网地址或内嵌图像数据"
        if _CN_MOBILE.search(obj):
            return f"{key_path or '值'} 包含疑似手机号，请脱敏后提交"
        if _CN_ID_CARD.search(obj):
            return f"{key_path or '值'} 包含疑似身份证号，请脱敏后提交"
        if len(obj) >= 256 and _BASE64_RUN.match(obj):
            return f"{key_path or '值'} 疑似 Base64 图像编码"
    return None
