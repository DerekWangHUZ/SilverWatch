# ESP32 穿戴端

> 硬件：**ESP32 穿戴开发板（AI Thinker ESP32-CAM 主板，未装镜头模块）+ MPU 六轴模块**
> 固件入口：`main/wearable_firmware/wearable_firmware.ino`

本工程是跌倒检测系统的穿戴标签端，采用 **Zero-Camera 零视觉原生隐私** 架构：以 50 Hz 向固定基站推送 18 字节原始 IMU 帧，并通过 `http://192.168.4.2/status` 提供设备健康与推流统计信息，全程不采集任何视觉影像。

---

## 1. 目录结构

```text
wearable/
├── main/
│   └── wearable_firmware/
│       ├── wearable_firmware.ino   # Arduino 主草图（MPU 采样 / UDP 50Hz 推流 / 状态页）
│       ├── app_httpd.cpp           # 轻量 HTTP 状态服务（/status）
│       ├── board_config.h          # 板型引脚配置
│       ├── ci.yml                  # 编译矩阵
│       └── partitions.csv          # 分区表
├── tests/                          # 分阶段硬件自测草图
│   ├── i2c_scanner/                # 扫描 MPU 的 I2C 地址
│   ├── mpu_raw_test/               # 直接读取 MPU 寄存器
│   ├── mpu6050_test/               # Adafruit 库兼容性记录，不用于正式固件
│   └── fall_detection_test/        # 本地跌倒判定测试
└── tools/
    └── udp_receiver.py             # 电脑端 18 字节协议接收与校验工具
```

---

## 2. 网络参数

| 项目 | 值 |
|---|---|
| 热点提供方 | ESP32-S3 基站（SoftAP） |
| SSID | `CSI_FALL_AP` |
| 密码 | `12345678` |
| 固定信道 | 6（由基站固定，穿戴端跟随接入） |
| 基站 IP | `192.168.4.1` |
| 穿戴端静态 IP | `192.168.4.2` |
| 子网掩码 | `255.255.255.0` |
| 上行姿态数据 | 穿戴端 → `192.168.4.1:8888/UDP` |
| 状态诊断接口 | `http://192.168.4.2/status` |

穿戴端以**静态地址**接入：`setup()` 中依次执行 `WiFi.mode(WIFI_STA)` → `WiFi.config(192.168.4.2, 192.168.4.1, 255.255.255.0)` → `WiFi.begin()`，任一步失败即打印原因并停止后续初始化。

> 基站侧已将 DHCP 地址池设为 `192.168.4.10 ~ 192.168.4.100`，把 `192.168.4.2` 排除在地址池之外。

---

## 3. 上行姿态帧（18 字节，50 Hz）

发送频率 50 Hz（每 20 ms 一帧），所有多字节整数均为**小端序**。

| 偏移 | 内容 | 类型 |
|---|---|---|
| 0–1 | 固定帧头 `AA 55` | 2 字节 |
| 2–3 | 循环包序号 | `uint16_t` |
| 4–5 | AccX 原始值 | `int16_t` |
| 6–7 | AccY 原始值 | `int16_t` |
| 8–9 | AccZ 原始值 | `int16_t` |
| 10–11 | GyroX 原始值 | `int16_t` |
| 12–13 | GyroY 原始值 | `int16_t` |
| 14–15 | GyroZ 原始值 | `int16_t` |
| 16 | Byte 2–15 的 XOR | `uint8_t` |
| 17 | 固定帧尾 `0D` | 1 字节 |

电脑端自测：

```powershell
python tools/udp_receiver.py
```

出现约 `50.0 包/秒`，且晃动 MPU 时六轴原始值变化，即表示推流链路正常。

---

## 4. 烧录与运行姿态互斥

穿戴端插入 `ESP32-CAM-MB` 底板（烧录姿态）与连接 MPU6050 排线（运行姿态）互斥：
- **烧录姿态**：插在 MB 底板上，断开 MPU 排线，USB 连接电脑，用于烧录固件与查看启动日志。
- **运行姿态**：取下 MB 底板，接好 MPU6050（`SDA=GPIO14`、`SCL=GPIO15`、`VCC=3V3`）与外接 5V 供电，用于 50 Hz 采样推流。

运行状态检查统一通过 `http://192.168.4.2/status` 观测 `mpu_ready`、`wifi_ready`、`packet_sequence` 与 `udp_send_fail`。
