from device_bridge.csv_loader import Frame
from device_bridge.fall_engine import FallEngine, FallState


def test_impact_then_still_confirms():
    engine = FallEngine()
    acc_idle = (0, 0, 2048)
    gyro_idle = (0, 0, 0)
    engine.feed(acc_idle, gyro_idle, 0)
    impact_frame = (7000, 0, 0)
    result = engine.feed(impact_frame, gyro_idle, 20)
    assert result.state == FallState.PENDING
    state = None
    for offset in range(40, 2000, 20):
        result = engine.feed(acc_idle, gyro_idle, offset)
        state = result.state
    assert state == FallState.CONFIRMED


def test_pending_timeout_without_still():
    engine = FallEngine()
    engine.feed((0, 0, 2048), (0, 0, 0), 0)
    engine.feed((7000, 0, 0), (0, 0, 0), 20)
    state = None
    for offset in range(40, 4100, 20):
        result = engine.feed((0, 0, 2048), (2000, 0, 0), offset)
        state = result.state
    assert state in (FallState.WALK, FallState.IDLE)


def test_confirmed_requires_full_window():
    engine = FallEngine()
    engine.feed((0, 0, 2048), (0, 0, 0), 0)
    engine.feed((7000, 0, 0), (0, 0, 0), 20)
    state = None
    for offset in range(40, 1500, 20):
        result = engine.feed((0, 0, 2048), (0, 0, 0), offset)
        state = result.state
    assert state == FallState.PENDING
