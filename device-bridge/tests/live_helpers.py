import json
import socket
import struct


class LinkSink:
    def __init__(self, fail_endpoints: tuple[str, ...] = ()) -> None:
        self.sent: list[tuple[str, dict]] = []
        self.fail_endpoints = fail_endpoints

    def send(self, endpoint, payload):
        if any(endpoint.endswith(suffix) for suffix in self.fail_endpoints):
            raise ConnectionError("cloud unavailable")
        self.sent.append((endpoint, payload))
        if endpoint.endswith("/events"):
            event_ids = [item["body"]["event_id"] for item in payload["items"]]
            return {"accepted": event_ids, "duplicates": [], "rejected": [], "server_time": ""}
        return {}

    @property
    def telemetry(self):
        return [payload for endpoint, payload in self.sent if endpoint.endswith("/telemetry")]


def raw18(seq, acc=(0, 0, 2048)):
    packet = bytearray(18)
    packet[0] = 0xAA
    packet[1] = 0x55
    struct.pack_into("<H", packet, 2, seq)
    struct.pack_into("<hhh", packet, 4, *acc)
    checksum = 0
    for byte in packet[2:16]:
        checksum ^= byte
    packet[16] = checksum
    packet[17] = 0x0D
    return bytes(packet)


def tel_packet(boot_id, batch_seq, frames):
    header = struct.pack("<2sBBIHBB", b"SW", 1, 0x10, boot_id, batch_seq, len(frames), 0)
    body = b"".join(
        struct.pack("<IBI18s", ts, state, csi, raw18(seq))
        for ts, seq, state, csi in frames
    )
    return header + body


def status_packet(device_id="bs-test", boot_id=42, ts=1000):
    return json.dumps({
        "v": 1,
        "t": "status",
        "device_id": device_id,
        "boot_id": boot_id,
        "device_ts_ms": ts,
        "body": {
            "uptime_ms": ts,
            "state": "idle",
            "wearable_link": True,
            "frames_ok": 50,
            "frames_bad": 0,
            "oled_ok": True,
            "sd_ok": True,
            "sd_drop": 0,
            "csi_mode": "stub",
        },
    }).encode()


def run_bridge(bridge, packets, duration=0.1):
    station = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    station.bind(("127.0.0.1", 0))
    bridge._station_address = station.getsockname()
    bridge._socket.settimeout(0.01)
    for packet in packets:
        station.sendto(packet, bridge.local_address)
    result = bridge.run(max_duration_s=duration)
    station.close()
    return result
