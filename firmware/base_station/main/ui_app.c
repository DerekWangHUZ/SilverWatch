/*
 * ui_app.c -- OLED 多页面 UI 实现
 *
 * 任务划分（延续既有实时性纪律：I2C 刷屏不能进收包任务）：
 *   ui 任务（本文件，优先级 2）：250ms 页面解析渲染
 *
 * 真实判定主链路（udp_pose_task）不感知 UI：UI 只读取共享状态快照，
 * 判定逻辑即使 UI 任务异常也不受影响。
 */

#include "ui_app.h"

#include <stdio.h>
#include <string.h>

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "esp_timer.h"
#include "esp_log.h"

#include "board_pins.h"
#include "fall_core.h"
#include "oled_display.h"
#include "settings.h"
#if ENABLE_SD_LOG
#include "sd_log.h"
#endif

#if ENABLE_OLED

static const char *TAG = "UI";

/* ------------------------------------------------------------------
 * 状态
 * ------------------------------------------------------------------ */

typedef enum {
    PAGE_STATUS = 0,   /* P0 状态页（默认） */
    PAGE_TELEM  = 1,   /* P1 遥测页 */
    PAGE_SYSTEM = 2,   /* P2 系统页 */
    PAGE_SET    = 3    /* P3 设置页 */
} ui_page_t;

static volatile bool    s_settings_mode = false;
static volatile uint8_t s_cursor = 0;

/* 遥测条形图历史（P1 渲染用，ui 任务私有） */
#define HIST_N 16u
static uint8_t s_hist[HIST_N];

/* ------------------------------------------------------------------
 * 页面解析
 * ------------------------------------------------------------------ */

static ui_page_t resolve_page(const oled_status_t *snap)
{
    static uint8_t  rot_idx = 0;
    static int64_t  rot_ms  = 0;
    ui_settings_t   cfg;

    settings_get(&cfg);

    /* 设置页优先级最高：这是操作者主动进入的交互态，任何后台状态
     * （告警快照、轮播）都不得把它顶掉。 */
    if (s_settings_mode) {
        return PAGE_SET;
    }

    if (snap->alarm) {
        return PAGE_STATUS;               /* 真实告警强制状态屏 */
    }
    if (cfg.page_auto) {
        int64_t now = esp_timer_get_time() / 1000LL;
        if (rot_ms == 0 || now - rot_ms >= (int64_t)cfg.cycle_ms) {
            rot_ms = now;
            rot_idx = (uint8_t)((rot_idx + 1u) % 3u);   /* P0->P1->P2 */
        }
        return (ui_page_t)rot_idx;
    }
    rot_ms = 0;
    return PAGE_STATUS;
}

/* ------------------------------------------------------------------
 * 渲染
 * ------------------------------------------------------------------ */

static void render(ui_page_t page, const oled_status_t *snap)
{
    switch (page) {
        case PAGE_TELEM:  oled_show_telemetry(snap, s_hist, HIST_N); break;
        case PAGE_SYSTEM: oled_show_system(snap, k_ap_ssid, k_ap_channel); break;
        case PAGE_SET:    oled_show_settings(s_cursor); break;
        default:          oled_show_status(snap); break;
    }
}

/* ------------------------------------------------------------------
 * ui 任务：快照 + 页面渲染（250ms）
 * ------------------------------------------------------------------ */

static void ui_task(void *arg)
{
    oled_status_t snap;
    uint32_t prev_packets = 0;
    bool     visual_done  = false;
    bool     have_prev    = false;
    bool     prev_alarm   = false;
    int64_t  clear_ms     = 0;

    (void)arg;
    memset(s_hist, 0, sizeof(s_hist));

    for (;;) {
        /* OLED 对比度与边缘补偿需面板就绪后下发一次 */
        if (!visual_done && oled_ready()) {
            settings_apply_visual();
            visual_done = true;
        }

        /* 快照：判定状态取自共享结构（互斥保护），外设状态直取 */
        base_station_get_status(&snap);

#if ENABLE_SD_LOG
        /* SD 在位探活（约 2s 一次）：直接读卡引导扇区判断，真实硬件访问，
         * 不依赖 fflush 之类的间接推断。拔卡 -> 显示"存储卡未插入"；
         * 插回 -> 自动重新挂载并恢复显示。 */
        {
            static int64_t probe_ms = 0;
            int64_t now_ms = esp_timer_get_time() / 1000LL;
            if (probe_ms == 0 || now_ms - probe_ms >= 2000LL) {
                probe_ms = now_ms;
                (void)sd_log_probe();
            }
        }
        snap.sd_ok      = sd_log_ready();
        snap.sd_dropped = sd_log_dropped();
        snprintf(snap.sd_file, sizeof(snap.sd_file), "%s", sd_log_filename());
#else
        snap.sd_ok      = false;
        snap.sd_dropped = 0;
        snprintf(snap.sd_file, sizeof(snap.sd_file), "%s", "-");
#endif

        /* 数据新鲜度（DATA_TIMEOUT_MS 无帧即停摆，显示 --） */
        {
            int64_t now_ms = esp_timer_get_time() / 1000LL;
            snap.data_fresh =
                (snap.last_frame_ms != 0u &&
                 (now_ms - (int64_t)snap.last_frame_ms) < (int64_t)3000u);
        }

        /* 告警解除提示（P0 大字区显示「解除」2s；重新告警立即清除） */
        {
            int64_t now_ms = esp_timer_get_time() / 1000LL;
            if (snap.alarm) {
                prev_alarm = true;
                if (clear_ms != 0) {
                    oled_set_hint(NULL);
                    clear_ms = 0;
                }
            } else if (prev_alarm) {
                prev_alarm = false;
                clear_ms = now_ms;
                oled_set_hint("解除");
            } else if (clear_ms != 0 && now_ms - clear_ms > 2000) {
                oled_set_hint(NULL);
                clear_ms = 0;
            }
        }

        /* 实测帧率：包数差分（250ms 周期 -> fps_x10 = delta * 40） */
        if (have_prev && snap.packets >= prev_packets) {
            uint32_t d = snap.packets - prev_packets;
            snap.fps_x10 = (uint8_t)((d > 25u) ? 250u : d * 40u);
        } else {
            snap.fps_x10 = 0;
        }
        prev_packets = snap.packets;
        have_prev = true;

        /* 幅值历史（0..15，供 P1 条形图；线性移位，末元素最新；
         * 数据流停摆期清零，条形图随之熄灭） */
        {
            uint8_t lvl = (uint8_t)(snap.data_fresh
                                        ? ((snap.mag_x100 > 3000u)
                                               ? 15u
                                               : (snap.mag_x100 / 200u))
                                        : 0u);
            memmove(s_hist, s_hist + 1, HIST_N - 1u);
            s_hist[HIST_N - 1u] = lvl;
        }

        render(resolve_page(&snap), &snap);

        vTaskDelay(pdMS_TO_TICKS(OLED_REFRESH_PERIOD_MS));
    }
}

/* ------------------------------------------------------------------
 * 启动
 * ------------------------------------------------------------------ */

void ui_app_start(void)
{
    if (!oled_ready()) {
        ESP_LOGW(TAG, "OLED not ready, ui task not started");
        return;
    }
    xTaskCreate(ui_task, "ui", 4096, NULL, 2, NULL);
    ESP_LOGI(TAG, "ui task started");
}

#else /* !ENABLE_OLED */

void ui_app_start(void)
{
    /* OLED 关闭：UI 任务不启动 */
}

#endif /* ENABLE_OLED */
