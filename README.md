# SilverWatch（银龄守望）

第十一届华为 ICT 大赛中国创新赛（赛题1：基于华为云产品打造 AI 创新应用）参赛作品仓库——**端边云协同的居家养老跌倒监护 AI 平台**。

## 仓库结构

```text
SilverWatch/
├── backend/         # [成员 A] 云后端 API + MaaS AI 服务 + 部署脚本
├── firmware/        # [成员 B] 端-边固件
│   ├── wearable/      #   ESP32-CAM 穿戴端（MPU6050 50Hz 推流 / 异步抓拍 / 网页）
│   └── base_station/  #   ESP32-S3 基站（SoftAP / UDP 收包 / 跌倒判定 / SD 记录 / OLED）
├── device-bridge/   # [成员 B] P0 CSV 重放器 / P1 真机上云桥与断网补传（未创建）
├── datasets/        # [成员 B] 校内实测脱敏数据集与场景样本（未创建）
├── web/             # [成员 C] 三端前端页面 + 演示大屏 + 3D 数字回放
├── deploy/          # 部署资产（全员共管）
└── docs/            # [全员共管] 接口契约、开发实践留痕、参赛材料
```

## 当前状态（工作未完成，持续更新）

- **端-边固件已迁入**：`firmware/` 来自校内赛仓库 `sice-huawei-cup-wireless-2026`（迁移基线 `32d4c5b`），穿戴端与基站固件完整可用；本项目已移除 FPGA 板，板间 UART 链路、声光告警输出、拨码开关与矩阵键盘输入等 FPGA 相关内容已随之移除（详见 `docs/开发实践/成员B-端边开发实践.md`）。
- **Wi-Fi CSI 链路未打通**（继承自校内赛遗留问题）：S3=SoftAP 拓扑下 real CSI 采集受 IDF v6.1 驱动限制（ESP_FAIL），当前默认 `BS_CSI_IMPL=stub` + fail-open，`CSI_Variance` 恒 0；不影响 IMU 主判据。后续处理候选路径待评估。
- **成员 B 主体工作未完成**：`device-bridge/` 上云桥与断网补传、`datasets/` 脱敏数据集、基站固件 `cloud_uplink` 上云扩展均未实现；端边与云端的真机联调未开始。
- 云后端与 Web 前端已交付 P0 主体（见成员 A/C 留痕文档），但全链路端到端联调依赖成员 B 的 `device-bridge` 交付。

> **注意**：本 README 为占位说明，后续将随项目推进**完全重写**为正式的复现指南与使用文档。
