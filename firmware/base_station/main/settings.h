/*
 * settings.h -- 基站可视化设置的持久化与应用
 *
 * 设置项在 OLED 设置页（P3）上调节，每次改动立即保存 NVS 并即时生效；
 * 上电时从 NVS 恢复后由 apply_* 应用到本地面板。
 *
 * 判定语义类参数（冲击阈值/确认窗口/解除判据）刻意不进设置页——
 * 告警"锁存 + 起身解除"是安全设计，不开放现场调节。
 */

#ifndef SETTINGS_H
#define SETTINGS_H

#include <stdint.h>
#include <stddef.h>
#include "esp_err.h"

#define SETTINGS_ITEM_N 5u

typedef struct {
    uint8_t  contrast;   /* OLED 对比度（0x81 命令值） */
    uint8_t  page_auto;  /* 页面自动轮播 0/1 */
    uint16_t cycle_ms;   /* 轮播周期 */
    uint8_t  x_shift;    /* OLED 左右边缘补偿列数 0..4（实测屏左右各遮约 2 列） */
} ui_settings_t;

/* 从 NVS 载入到 RAM（不立即 apply；面板就绪后由 apply_* 应用） */
esp_err_t settings_init(void);

void settings_get(ui_settings_t *out);

/* 对比度/边缘补偿 → 本地面板生效 */
void settings_apply_visual(void);

/* 设置页：调值（dir=+1/-1，循环或钳位按项定义），保存 NVS 并即时生效 */
void settings_adjust(uint8_t item, int dir);

/* 设置页渲染辅助：取第 item 项的名称与当前值文本（ASCII） */
void settings_get_item_text(uint8_t item, char *name, size_t nlen,
                            char *val, size_t vlen);

/* 恢复出厂：全部项回默认值，保存并生效 */
void settings_factory_reset(void);

#endif /* SETTINGS_H */
