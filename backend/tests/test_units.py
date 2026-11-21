"""单元测试：隐私扫描、clip 换算与访问日志脱敏。"""
from app.core.log_redact import QuerySecretRedactFilter, redact_query_secrets
from app.services.clip_convert import convert_clip
from app.services.privacy import scan_privacy


def test_redact_query_secrets_token_and_ticket():
    line = 'GET /api/v1/ws?ticket=abc123&x=1 HTTP/1.1 101'
    assert redact_query_secrets(line) == 'GET /api/v1/ws?ticket=[REDACTED]&x=1 HTTP/1.1 101'
    line = 'GET /api/v1/ws?token=eyJhbGciOi.J9.sig HTTP/1.1'
    assert redact_query_secrets(line) == 'GET /api/v1/ws?token=[REDACTED] HTTP/1.1'
    assert redact_query_secrets('no secrets here') == 'no secrets here'


def test_log_filter_redacts_formatted_message():
    import logging

    record = logging.LogRecord(
        "uvicorn.access", logging.INFO, __file__, 1,
        'GET /api/v1/ws?ticket=%s HTTP/1.1 101', ("secret-value",), None)
    assert QuerySecretRedactFilter().filter(record) is True
    assert record.getMessage() == 'GET /api/v1/ws?ticket=[REDACTED] HTTP/1.1 101'


def test_scan_privacy_key_blacklist():
    obj = {"body": {"payload": {"image_base64": "AAAA"}}}
    assert scan_privacy(obj) is not None


def test_scan_privacy_lan_address_value():
    obj = {"body": {"note": "预览地址 http://192.168.4.2/pic"}}
    assert scan_privacy(obj) is not None


def test_scan_privacy_clean_payload():
    obj = {
        "v": 1, "kind": "event", "device_id": "bs-a1b2c3",
        "body": {"event_id": "bs-a1b2c3:42:17", "type": "fall.confirmed",
                 "payload": {"peak_acc_g": 3.42, "local_snapshot": {
                     "triggered": True, "storage": "wearable_psram_only"}}},
    }
    assert scan_privacy(obj) is None


def test_scan_privacy_base64_image_run():
    obj = {"body": {"payload": {"x": "A" * 300}}}
    assert scan_privacy(obj) is not None


def test_convert_clip_known_lsb():
    from app.models.entities import Clip

    clip = Clip(
        clip_id="clip_test",
        event_id="bs-a1b2c3:42:17",
        incident_id="inc_test",
        device_id="bs-a1b2c3",
        rate_hz=50,
        scale={"acc_lsb_per_g": 2048.0, "gyro_lsb_per_dps": 16.384},
        impact_index=1,
        confirm_index=2,
        columns=["Timestamp_ms", "Seq", "AccX", "AccY", "AccZ",
                  "GyroX", "GyroY", "GyroZ", "CSI_Variance", "State"],
        rows=[
            [1000, 1, 102, -245, 2028, 12, -8, 5, 0, 1],
            [1020, 2, 3891, -2662, 5324, 4027, -2949, 1966, 0, 2],
            [1040, 3, 82, -163, 2048, 8, -5, 3, 0, 3],
        ],
    )
    out = convert_clip(clip, "inc_test")
    assert out.t_rel_ms == [-20.0, 0.0, 20.0]  # 冲击帧（index=1）为时间原点
    assert abs(out.acc_x_g[1] - 3891 / 2048) < 5e-5  # 输出保留 4 位小数
    assert abs(out.gyro_x_dps[1] - 4027 / 16.384) < 5e-4  # 输出保留 3 位小数
    assert out.state == [1, 2, 3]
    import math
    expected_mag = math.sqrt((3891 / 2048) ** 2 + (2662 / 2048) ** 2 + (5324 / 2048) ** 2)
    assert abs(out.acc_mag_g[1] - expected_mag) < 5e-5  # 输出保留 4 位小数
