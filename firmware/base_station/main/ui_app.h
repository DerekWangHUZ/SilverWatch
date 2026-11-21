/*
 * ui_app.h -- OLED 多页面 UI 的任务层
 *
 * 页面（250ms 解析一次）：
 *   真实告警强制 P0 告警屏 > 设置模式 P3 > 自动轮播(可选) > 默认 P0 状态页
 *   另有 P1 遥测、P2 系统页（轮播覆盖 P0/P1/P2）。
 */

#ifndef UI_APP_H
#define UI_APP_H

#include <stdint.h>
#include <stdbool.h>
#include "oled_display.h"

#ifdef __cplusplus
extern "C" {
#endif

/* 网络参数（base_station.c 的 SoftAP 配置同一来源，供系统页显示） */
extern const char *const k_ap_ssid;
extern const int        k_ap_channel;

/* ---- 由 base_station.c 提供的访问器 ---- */

/* 判定状态快照（互斥保护拷贝；含 mag/impact 字段） */
void base_station_get_status(oled_status_t *out);

/* 创建并启动 ui 任务（OLED 就绪后调用一次）。
 * OLED 未就绪时直接返回。 */
void ui_app_start(void);

#ifdef __cplusplus
}
#endif

#endif /* UI_APP_H */
