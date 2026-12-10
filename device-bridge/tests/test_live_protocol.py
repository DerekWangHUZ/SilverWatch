import struct

import pytest

from device_bridge.live_protocol import (
    LiveProtocolError,
    ack_packet,
    decode_json_packet,
    decode_tel,
    hello_packet,
)


def _raw18(seq: int, acc=(0, 0, 2048)) -> bytes:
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


def _tel_packet(frames, boot_id=42, batch_seq=7):
    header = struct.pack("<2sBBIHBB", b"SW", 1, 0x10, boot_id, batch_seq, len(frames), 0)
    body = b"".join(struct.pack("<IBI18s", ts, state, csi, _raw18(seq)) for ts, seq, state, csi in frames)
    return header + body


def test_decode_tel_batch():
    packet = _tel_packet([(1000, 10, 1, 0), (1020, 11, 1, 2)])
    batch = decode_tel(packet)
    assert batch.boot_id == 42
    assert batch.batch_seq == 7
    assert [frame.seq for frame in batch.frames] == [10, 11]
    assert batch.frames[0].acc == (0, 0, 2048)
    assert batch.frames[1].csi_var == 2


def test_decode_tel_rejects_invalid_packet():
    with pytest.raises(LiveProtocolError):
        decode_tel(b"SW\x01\x10")


def test_decode_json_status_adds_envelope_fields():
    packet = decode_json_packet(b'{"v":1,"t":"status","device_id":"bs-test","boot_id":42}')
    assert packet["kind"] == "status"
    assert packet["source"] == "live"


def test_decode_json_evt_adds_event_kind():
    packet = decode_json_packet(
        b'{"v":1,"t":"evt","device_id":"bs-test","boot_id":42,"kind":"event"}'
    )
    assert packet["kind"] == "event"


def test_hello_and_ack_packets():
    assert hello_packet("gw", 42, 16) == b'{"v":1,"t":"hello","bridge_id":"gw","resume":{"boot_id":42,"last_evt_seq":16}}'
    assert ack_packet(42, 17) == b'{"v":1,"t":"ack","boot_id":42,"evt_seq":17}'
