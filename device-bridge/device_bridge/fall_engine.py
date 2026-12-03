"""Python 等价实现的三段式跌倒判定状态机（对齐 fall_core.c）。"""

from __future__ import annotations

import math
from dataclasses import dataclass

from device_bridge.constants import (
    ACC_LSB_PER_G,
    CALM_HOLD_MS,
    DATA_TIMEOUT_MS,
    GETUP_GYRO_DPS,
    GETUP_HOLD_MS,
    GYRO_LSB_PER_DPS,
    IMPACT_THRESH_G,
    MOTION_HOLD_MS,
    PENDING_MAX_MS,
    STILL_G_TOL,
    STILL_GYRO_DPS,
    STILL_WINDOW_MS,
    WALK_GYRO_DPS,
    WALK_THRESH_G,
)


class FallState:
    IDLE = 0
    WALK = 1
    PENDING = 2
    CONFIRMED = 3


@dataclass
class EngineFrame:
    state: int
    mag_g: float
    gyro_dps: float
    impact: bool
    still_now: bool
    moving: bool


class FallEngine:
    def __init__(self) -> None:
        self.state = FallState.IDLE
        self.impact_time_ms = 0
        self.motion_start_ms = 0
        self.calm_start_ms = 0
        self.confirm_time_ms = 0
        self.last_frame_ms = 0
        self.last_mag_g = 0.0
        self.last_gyro_dps = 0.0
        self.have_time = False

    def feed(self, acc, gyro, now_ms: int) -> EngineFrame:
        mag_g = math.sqrt(sum(float(v) ** 2 for v in acc)) / ACC_LSB_PER_G
        gyro_dps = math.sqrt(sum(float(v) ** 2 for v in gyro)) / GYRO_LSB_PER_DPS
        impact = mag_g > IMPACT_THRESH_G
        gyro_quiet = gyro_dps < STILL_GYRO_DPS
        acc_near_g = abs(mag_g - 1.0) <= STILL_G_TOL
        moving = (
            mag_g < 1.0 - WALK_THRESH_G
            or mag_g > 1.0 + WALK_THRESH_G
            or gyro_dps > WALK_GYRO_DPS
        )
        self.last_mag_g = mag_g
        self.last_gyro_dps = gyro_dps

        if not self.have_time:
            self.have_time = True
            self.last_frame_ms = now_ms
            self.calm_start_ms = now_ms
            return self._frame(mag_g, gyro_dps, False, False, False)

        if self.state != FallState.CONFIRMED and now_ms - self.last_frame_ms > DATA_TIMEOUT_MS:
            self.state = FallState.IDLE
            self.motion_start_ms = 0
            self.calm_start_ms = now_ms
            self.last_frame_ms = now_ms
            return self._frame(mag_g, gyro_dps, False, False, False)
        self.last_frame_ms = now_ms

        if impact and self.state != FallState.CONFIRMED:
            self.state = FallState.PENDING
            self.impact_time_ms = now_ms
            self.motion_start_ms = 0
            self.calm_start_ms = 0
            return self._frame(mag_g, gyro_dps, True, False, False)

        if self.state == FallState.CONFIRMED:
            if gyro_dps > GETUP_GYRO_DPS:
                if self.motion_start_ms == 0:
                    self.motion_start_ms = now_ms
                if now_ms - self.motion_start_ms >= GETUP_HOLD_MS:
                    self.state = FallState.IDLE
                    self.calm_start_ms = now_ms
                    self.motion_start_ms = 0
            else:
                self.motion_start_ms = 0
            return self._frame(mag_g, gyro_dps, False, False, False)

        still_now = gyro_quiet and acc_near_g
        if self.state == FallState.PENDING:
            if still_now:
                if self.calm_start_ms == 0:
                    self.calm_start_ms = now_ms
                if now_ms - self.calm_start_ms >= STILL_WINDOW_MS:
                    self.state = FallState.CONFIRMED
                    self.confirm_time_ms = now_ms
                    self.calm_start_ms = 0
                elif now_ms - self.impact_time_ms >= PENDING_MAX_MS:
                    self.state = FallState.IDLE
                    self.motion_start_ms = 0
                    self.calm_start_ms = now_ms
            else:
                self.calm_start_ms = 0
                pending_expired = now_ms - self.impact_time_ms >= PENDING_MAX_MS
                if pending_expired:
                    self.state = FallState.WALK if moving else FallState.IDLE
                    self.motion_start_ms = now_ms if moving else 0
                    self.calm_start_ms = 0 if moving else now_ms
            return self._frame(mag_g, gyro_dps, False, still_now, moving)

        if moving:
            if self.motion_start_ms == 0:
                self.motion_start_ms = now_ms
            self.calm_start_ms = 0
            if self.state == FallState.IDLE and now_ms - self.motion_start_ms >= MOTION_HOLD_MS:
                self.state = FallState.WALK
        else:
            if self.calm_start_ms == 0:
                self.calm_start_ms = now_ms
            self.motion_start_ms = 0
            if self.state == FallState.WALK and now_ms - self.calm_start_ms >= CALM_HOLD_MS:
                self.state = FallState.IDLE
        return self._frame(mag_g, gyro_dps, False, False, False)

    def tick(self, now_ms: int) -> int:
        if not self.have_time:
            return self.state
        if (
            self.state not in (FallState.IDLE, FallState.CONFIRMED)
            and now_ms - self.last_frame_ms > DATA_TIMEOUT_MS
        ):
            self.state = FallState.IDLE
            self.motion_start_ms = 0
            self.calm_start_ms = now_ms
        return self.state

    def _frame(self, mag_g: float, gyro_dps: float, impact: bool, still_now: bool, moving: bool) -> EngineFrame:
        return EngineFrame(self.state, mag_g, gyro_dps, impact, still_now, moving)
