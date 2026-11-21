# 成员 B · 端边开发实践留痕

> 模块：`firmware/`（端-边固件：穿戴端 ESP32-CAM + 基站 ESP32-S3）
> 本文档为码道 CodeArts 全流程留痕的成员 B 部分，记录迁移基线、关键决策与验证输出。
> SilverWatch 后续新增任务（`device-bridge/`、`datasets/`、`cloud_uplink` 上云扩展）随推进补充本章。

## 一、需求输入与方案确认

- 输入原文：《团队分工与协作方案》§二·成员 B（5 项核心任务 + DoD）、《接口协议规范》第一部分（边缘 ↔ 云端）。
- 本期范围：先把校内赛仓库中成员 B 负责的端-边源码迁入本仓库 `firmware/`，暂不实现 SilverWatch 新功能；同时本项目已移除 FPGA 板，相关内容（板间 UART 链路、板上声光告警、拨码开关与矩阵键盘输入、硬件接线文档）须一并妥当移除。

## 二、迁移基线与来源

- 来源仓库：`sice-huawei-cup-wireless-2026`（校内赛，已归档）。
- 迁移基线：归档 main 提交 **`32d4c5b`**（feat(base-station): harden CSI init...），即"角色翻转"实验提交 `a1b7613` 之前的最后稳定点。
- 不取归档顶端（`e87ec12`）的原因：顶端倒数第二提交 `a1b7613` 为 CAM=SoftAP / S3=STA 的拓扑实验，与本仓库《接口协议规范》冻结基线（S3=SoftAP `192.168.4.1`、CAM=STA `192.168.4.2`）矛盾。
- 迁移方式：`git cat-file` 按字节提取 blob（本地工作区文件与 blob 存在 CRLF 归一差异，禁止直接复制工作区文件）；全部 69 个文件经 git blob 哈希逐一比对一致。
- 迁移清单：
  - `firmware/wearable/`：ESP32-CAM 穿戴端全部（主固件 `wearable_firmware/`、tests/ 6 个分阶段自测草图、tools/udp_receiver.py）；
  - `firmware/base_station/`：ESP32-S3 基站全部（main/ 源码、sdkconfig、tools/offline_test 离线自测）；
  - 排除：`firmware/coprocessor/`（FPGA 协处理器，本项目无此板）与 `fpga_link/fpga_uplink/ui_proto` 三组板间链路模块。

## 三、FPGA 移除决策（关键记录）

| 模块 | 处置 |
|---|---|
| `fpga_link.c/h`、`fpga_uplink.c/h`、`ui_proto.c/h` | 删除（纯 FPGA 板间 UART 链路，无保留价值） |
| `base_station.c` | 删除告警/状态/遥测帧下发、`fpga_telemetry_tick`、上电首帧 SET_STATE、演示抑制（`g_ui_demo_owns_state`）、`base_station_fpga_ok/real_state/alarm_active` 访问器与 `g_manual_clear_req` 人工解除路径（键盘入口随 FPGA 移除）；保留 SoftAP、UDP 8888 收包、判定状态机、SD 记录、抓拍 8889、OLED 快照主链路 |
| `ui_app.c/h` | 改写为纯 OLED 展示任务（告警屏 > 自动轮播 > 默认 P0）；删除键盘导航、演示剧本任务、fpga_uplink 事件队列 |
| `settings.c/h` | 删除蜂鸣器使能/音调档/待确认提示音/数码管遥测周期项与 `settings_apply_audio`；保留对比度/轮播/周期/X-SHIFT 与 NVS 增量脏写（9 项 -> 5 项） |
| `oled_display.c/h` | 删除 `fpga_ok`/`ui_alive`/`mute_effective` 快照字段、P0 状态区"串口断开/键盘未连接"项、P2 的 FPGA/UI 行、`oled_show_demo()` |
| `board_pins.h` | 删除 GPIO17/18 UART 避让注释 |
| `fall_core.h` | 仅调整注释口径；判定逻辑零改动，`fall_detector_force_clear` API 保留（离线场景覆盖） |
| `main/CMakeLists.txt` | 源清单同步；`BS_CSI_IMPL`（stub/real）编译期选择保留 |
| `tools/offline_test/test_harness.c` | 删除 ui_proto 编入与上行帧解析场景；场景重编号为 1~21（默认构建 16 场景 + 姿态门构建 21 场景） |
| `tools/offline_test/send_stream.py` | 删除数码管/LED 期望现象段落，保留假包注入用途 |

云端配套清理：契约（`openapi.yaml`/`edge-cloud.schema.json`）删除 `fpga_ok` 字段与 `manual_key` 解除原因；backend 删除 `devices.fpga_ok` 列与相关 Schema/API/文案；web 设备详情改示 "OLED / SD"；AI 降级文案"现场声光告警"统一为"现场告警"。

## 四、验证结果（实测记录）

- 离线自测（MSVC cl，本机）：默认构建 + 姿态门双构建 **ALL 21 SCENARIOS PASSED**（场景 1~15 判定/CSV/换算回归 + 场景 16 force_clear + 场景 17~19 姿态门 + 场景 20~21 csi_stats）。
- 固件剥离改动未经 `idf.py` 编译验证（本机 ESP-IDF 环境待恢复），烧录前须先完整编译一次；穿戴端 Arduino 侧同口径。

## 五、已知限制与未完成事项

1. **Wi-Fi CSI 链路未打通（继承自校内赛遗留问题）**：S3=SoftAP 拓扑下 IDF v6.1 驱动对 SoftAP CSI 的 `esp_wifi_set_csi_config` 返回 ESP_FAIL（校内赛 GitHub issue #4 / ADO 工作项 #3 已实测坐实，随赛事终止未解决）。当前口径：默认 `BS_CSI_IMPL=stub` + fail-open，`CSI_Variance` 列恒 0，不影响 IMU 主判据；`csi_real.c`/`csi_stats.c` 源码完整保留，`BS_CSI_IMPL=real` 编译入口保留，后续候选路径（STA 侧采集 / 拓扑口径调整 / v5.5 工具链采集固件）待评估。
2. `cloud_uplink` 上云扩展（UDP 8890 / HELLO 发现 / RAM 环形缓冲续传 / TEL 二进制微批）：未实现。
3. `device-bridge/`（SQLite Outbox 断网补传）与 `datasets/`（脱敏数据集）：未迁移、未创建。
4. 端边固件与云端 Ingest 的真机联调：未开始。
