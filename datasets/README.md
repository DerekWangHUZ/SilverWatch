# SilverWatch 数据集

## 当前数据来源与口径

当前全部数据为**校内赛离线自测合成数据**（`gen_frames.py` 生成），非真机实测采集。
真机 `/DATA_nnn.CSV` 到手后按下方规范入库 `real/`，并重新生成契约样例。

## 目录

```text
datasets/
├── synthetic/   # 合成 50 Hz IMU 场景（当前唯一数据源）
└── real/        # 真机 SD 卡 CSV（待板子到手后补充）
```

## 合成场景清单（synthetic/）

| 场景 | 用途 |
|---|---|
| `fall_lying` | 真实跌倒后躺平未起 → 触发告警锁存 |
| `fall_getup` | 跌倒后自行起身 → 告警自动解除 |
| `fall_recover` | 冲击后恢复运动 → PENDING 超时取消 |
| `fall_late_still` | 冲击后延迟静止 → 观察上限边界 |
| `fall_boundary_twitch` | 确认窗内抖动 → 持续静止计时被打断 |
| `bump_walk_sit` | 碰撞后继续走动再坐下 → 非跌倒退出 |
| `posture_fall_lying` | 姿态门构建下真实跌倒躺平 |
| `posture_fast_sit` | 姿态门构建下快速坐下 |
| `posture_uncalib_fall` | 姿态门未校准（fail-open）跌倒 |
| `idle` | 静止基线 |
| `walk` | 走动基线 |

## CSV 字段（合成格式，8 列）

```text
Timestamp_ms,Seq,AccX_g,AccY_g,AccZ_g,GyroX,GyroY,GyroZ
```

- `Timestamp_ms`：毫秒，20 ms 间隔（50 Hz）；
- `Seq`：uint16 姿态帧序号（0..65535 循环）；
- `AccX_g/AccY_g/AccZ_g`：加速度，单位 g；
- `GyroX/GyroY/GyroZ`：角速度，单位 °/s。

SD 卡真机 CSV 使用 10 列格式（见 `docs/接口协议规范.md` §2 冻结基线）：
`AccX~GyroZ` 为原始 int16 ADC 值，换算 `ACC_LSB_PER_G=2048`、
`GYRO_LSB_PER_DPS=16.384`。

## 真机数据入库规范（real/）

- 文件名保持 `/DATA_nnn.CSV` 原名（如 `DATA_001.CSV`）；
- 内容为 10 列 SD 卡原始格式，不做单位转换；
- 脱敏要求：不得包含姓名、门牌号、照片、SSID/密码、局域网 IP；
- `device_id` 统一匿名化为 `bs-xxxxxx`（MAC 后 6 位小写十六进制）；
- 每个文件附带场景说明（时间、动作类型、佩戴位置、安装方向）；
- 入库后运行 `sw-bridge fixtures` 重新生成契约样例并通知成员 A/C。
