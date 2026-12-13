/*
 * base_station.c -- ESP32-S3 固定基站主控
 *
 * ==========================================================================
 * 系统拓扑（本期主链路）
 * ==========================================================================
 *
 *   穿戴端 ESP32-CAM         基站 ESP32-S3
 *   +--------------+        +----------------------+
 *   | MPU6050      | UDP    | SoftAP CSI_FALL_AP   |
 *   | 18B 姿态帧   | =====> | UDP:8888 收包        |
 *   | 50Hz 推流    |  8888  | fall_core 解析+判定  |
 *   +--------------+        +--+--------------+----+
 *                     I2C0 --+         +---- SPI2
 *                 OLED 状态屏          microSD CSV 记录
 *                                    |
 *                                    | UDP:8889 抓拍指令 55 AA 01 FF
 *                                    v
 *                              穿戴端 ESP32-CAM
 *
 * 范围：
 *   [做]   SoftAP、UDP 收包、18B 帧解析、跌倒判定状态机
 *   [做]   microSD CSV 记录（sd_log，契约 §2.1）、OLED 状态显示（oled_display）
 *   [占位] CSI 提取（csi_stub，接口已留好；CSV 的 CSI_Variance 列恒 0）
 *   [不做] 真实 CSI 提取、穿戴端联调（需穿戴端在场）
 *
 * 协议：
 *   姿态帧 18B  见 docs/接口协议规范.md（校内契约 §1.2 冻结基线）
 * ==========================================================================
 */

#include <stdio.h>
#include <string.h>
#include <errno.h>
#include <stdlib.h>
#include <time.h>
#include <sys/time.h>

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/semphr.h"
#include "esp_log.h"
#include "esp_err.h"
#include "esp_timer.h"
#include "nvs_flash.h"

#include "esp_wifi.h"
#include "esp_netif.h"
#include "esp_event.h"
#include "esp_sntp.h"

#include "lwip/sockets.h"
#include "lwip/inet.h"
#include <sys/poll.h>          /* poll()：UDP 收包超时（SO_RCVTIMEO 本构建不生效） */
#include "dhcpserver/dhcpserver.h"   /* dhcps_lease_t（DHCP 地址池） */

#include "board_pins.h"
#include "cloud_config.h"
#include "fall_core.h"
#include "cloud_uplink.h"
#include "csi_stub.h"
#include "settings.h"
#include "ui_app.h"
#if ENABLE_OLED
#include "oled_display.h"
#endif
#if ENABLE_SD_LOG
#include "sd_log.h"
#endif

static const char *TAG = "BASE";

/* --- 网络参数（契约 §1.1 / README）；系统页显示经 k_ap_* 同源导出 --- */
#define AP_SSID          "CSI_FALL_AP"
#define AP_PASSWORD      "12345678"
#define AP_CHANNEL       6
#define AP_MAX_CONN      4

const char *const k_ap_ssid    = AP_SSID;
const int        k_ap_channel = AP_CHANNEL;

#define UDP_PORT_POSE    8888      /* 收穿戴端姿态推流 */
#define UDP_PORT_SNAP    8889      /* 发抓拍指令给穿戴端 */
#define WEARABLE_IP      "192.168.4.2"

/* 抓拍指令 4 字节（契约 §1.3） */
static const uint8_t SNAP_CMD[4] = { 0x55, 0xAA, 0x01, 0xFF };

/* 统计打印周期 */
#define STATS_PERIOD_MS  5000u

/* --- 全局统计（原始日志用） --- */
static uint32_t g_frames_ok   = 0;
static uint32_t g_frames_bad  = 0;
static uint32_t g_packets     = 0;
static uint16_t g_last_frame_seq = 0;
static uint32_t g_last_valid_frame_ms = 0;
static bool     g_wearable_link = true;

/* CSI 首帧延迟初始化：set_csi_config 须在 SoftAP 完全就绪且 STA 推流
 * 后调用（esp_wifi_start 返回后立即调用会被驱动以 ESP_FAIL 拒绝）。
 * 注意：即便满足此时序，IDF v6.1 驱动对 SoftAP CSI 仍存在 ESP_FAIL
 * 拒绝（见 csi_real.c 与仓库 issue），失败时降级为 IMU-only（fail-open）。 */
static void csi_late_init_if_needed(void)
{
    static bool s_done = false;
    if (s_done) {
        return;
    }
    s_done = true;
    esp_err_t err = csi_init();
    if (err != ESP_OK) {
        ESP_LOGW(TAG, "deferred csi_init failed: %s (IMU-only)",
                 esp_err_to_name(err));
    }
}

/* 最近一次遥测（UI 快照显示用；写入者=udp_pose_task，读取者=快照发布） */
#if ENABLE_OLED
static uint16_t g_last_mag_x100 = 0;
static int16_t  g_last_acc[3]  = { 0, 0, 0 };
static int16_t  g_last_gyro[3] = { 0, 0, 0 };
static uint32_t g_last_frame_ms = 0;    /* 最近一帧到达时刻（UI 新鲜度判据） */
static uint32_t g_alarm_start_ms = 0;   /* 进入真实告警的时刻（0=不在告警） */
#endif

/* 告警冲击幅值（进入 CONFIRMED 时捕获，告警屏定格显示；解除即清） */
static uint16_t g_impact_mag = 0;
static bool     g_has_impact = false;

/* ==========================================================================
 * 状态快照（供 UI 任务读取）
 *
 * 单一写入者：udp_pose_task（唯一接触 fall_detector 的任务）。
 * 读取者：ui 任务（经 base_station_get_status 访问器）。用互斥量保护
 * 结构体整体拷贝，避免读到半更新状态。
 * 注意：快照只用于显示，判定逻辑始终只依赖 udp_pose_task 内的 det，
 *       因此即使 UI 任务异常也不会影响判定结果。
 * ========================================================================== */
#if ENABLE_OLED
static oled_status_t    g_status;
static SemaphoreHandle_t g_status_mtx = NULL;

static void status_publish(const fall_detector_t *det, uint16_t seq)
{
    if (g_status_mtx == NULL) {
        return;
    }
    xSemaphoreTake(g_status_mtx, portMAX_DELAY);
    g_status.state      = det->state;
    g_status.alarm      = fall_detector_alarm_active(det);
    g_status.last_seq   = seq;
    g_status.packets    = g_packets;
    g_status.frames_ok  = g_frames_ok;
    g_status.frames_bad = g_frames_bad;
    g_status.csi_var    = csi_get_variance();
    g_status.mag_x100   = g_last_mag_x100;
    g_status.acc[0]     = g_last_acc[0];
    g_status.acc[1]     = g_last_acc[1];
    g_status.acc[2]     = g_last_acc[2];
    g_status.gyro[0]    = g_last_gyro[0];
    g_status.gyro[1]    = g_last_gyro[1];
    g_status.gyro[2]    = g_last_gyro[2];
    g_status.has_impact = g_has_impact;
    g_status.impact_mag_x100 = g_impact_mag;
    g_status.last_frame_ms = g_last_frame_ms;
    g_status.alarm_start_ms = g_alarm_start_ms;
    xSemaphoreGive(g_status_mtx);
}

void base_station_get_status(oled_status_t *out)
{
    if (out == NULL) {
        return;
    }
    if (g_status_mtx == NULL) {
        memset(out, 0, sizeof(*out));
        return;
    }
    xSemaphoreTake(g_status_mtx, portMAX_DELAY);
    *out = g_status;
    xSemaphoreGive(g_status_mtx);
}
#endif /* ENABLE_OLED */

static void cloud_status_publish(const fall_detector_t *det, uint32_t now_ms)
{
    cloud_status_snapshot_t status = { 0 };
    status.uptime_ms      = now_ms;
    status.state         = (uint8_t)det->state;
    status.wearable_link = g_wearable_link;
    status.frames_ok     = g_frames_ok;
    status.frames_bad    = g_frames_bad;
    status.sd_drop      =
#if ENABLE_SD_LOG
        sd_log_dropped();
#else
        0u;
#endif
    status.oled_ok       =
#if ENABLE_OLED
        oled_ready();
#else
        false;
#endif
    status.sd_ok         =
#if ENABLE_SD_LOG
        sd_log_ready();
#else
        false;
#endif
    status.sd_file       =
#if ENABLE_SD_LOG
        sd_log_filename();
#else
        "-";
#endif
    status.csi_mode      = csi_ready() ? "real" : "stub";
    cloud_uplink_set_status(&status);
}

static void cloud_status_publish_boot(void)
{
    fall_detector_t det;
    fall_detector_init(&det);
    cloud_status_publish(&det, 0u);
}

static void handle_wearable_link(const fall_detector_t *det, uint32_t now_ms)
{
    if (!g_wearable_link) {
        cloud_uplink_push_event(CLOUD_EVT_LINK_LOST, det, now_ms,
                                g_last_frame_seq,
                                fall_detector_alarm_active(det));
        return;
    }

    g_wearable_link = true;
    cloud_uplink_push_event(CLOUD_EVT_LINK_RESTORED, det, now_ms,
                            g_last_frame_seq,
                            fall_detector_alarm_active(det));
}

static void set_wearable_link_lost(const fall_detector_t *det, uint32_t now_ms)
{
    if (!g_wearable_link) {
        return;
    }
    g_wearable_link = false;
    handle_wearable_link(det, now_ms);
}

static void set_wearable_link_restored(const fall_detector_t *det, uint32_t now_ms)
{
    if (g_wearable_link) {
        return;
    }
    g_last_valid_frame_ms = now_ms;
    g_wearable_link = true;
    handle_wearable_link(det, now_ms);
}
/* ==========================================================================
 * SoftAP 初始化
 * ========================================================================== */
static volatile bool s_sta_connected = false;
static bool s_sntp_started = false;
static uint8_t s_sta_slot = 0;
static volatile uint8_t s_sta_fail_count = 0;

static void apply_sta_credentials(uint8_t slot)
{
    const char *ssid = (slot == 1 && SW_WIFI_SSID_BACKUP[0] != '\0')
        ? SW_WIFI_SSID_BACKUP
        : SW_WIFI_SSID;
    const char *pass = (slot == 1 && SW_WIFI_SSID_BACKUP[0] != '\0')
        ? SW_WIFI_PASSWORD_BACKUP
        : SW_WIFI_PASSWORD;
    wifi_config_t sta_cfg = { 0 };
    strncpy((char *)sta_cfg.sta.ssid, ssid, sizeof(sta_cfg.sta.ssid) - 1);
    strncpy((char *)sta_cfg.sta.password, pass, sizeof(sta_cfg.sta.password) - 1);
    sta_cfg.sta.threshold.authmode = WIFI_AUTH_WPA2_PSK;
    sta_cfg.sta.sae_pwe_h2e = WPA3_SAE_PWE_BOTH;
    esp_err_t err = esp_wifi_set_config(WIFI_IF_STA, &sta_cfg);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "STA set_config failed (slot=%u): %s", slot, esp_err_to_name(err));
    }
}

static void sntp_sync_cb(struct timeval *tv)
{
    (void)tv;
    cloud_uplink_set_time_synced(true);
    ESP_LOGI(TAG, "SNTP time synchronized");
}

static void start_sntp(void)
{
    if (s_sntp_started) {
        return;
    }
    s_sntp_started = true;
    esp_sntp_setoperatingmode(ESP_SNTP_OPMODE_POLL);
    esp_sntp_setservername(0, SW_NTP_SERVER);
    esp_sntp_set_time_sync_notification_cb(sntp_sync_cb);
    esp_sntp_init();
    ESP_LOGI(TAG, "SNTP started: %s", SW_NTP_SERVER);
}

static void wifi_event_handler(void *arg, esp_event_base_t base,
                               int32_t event_id, void *event_data)
{
    (void)arg;
    if (base == WIFI_EVENT && event_id == WIFI_EVENT_STA_START) {
        esp_wifi_connect();
    } else if (base == WIFI_EVENT && event_id == WIFI_EVENT_STA_CONNECTED) {
        s_sta_connected = true;
        s_sta_fail_count = 0;
        ESP_LOGI(TAG, "STA connected (slot=%u)", s_sta_slot);
    } else if (base == WIFI_EVENT && event_id == WIFI_EVENT_STA_DISCONNECTED) {
        s_sta_connected = false;
        if (s_sta_fail_count < 255) {
            s_sta_fail_count++;
        }
        cloud_uplink_set_network(false, -127);
        cloud_uplink_set_time_synced(false);
        ESP_LOGW(TAG, "STA disconnected (fails=%u), retrying in 5s", s_sta_fail_count);
    } else if (base == IP_EVENT && event_id == IP_EVENT_STA_GOT_IP) {
        ip_event_got_ip_t *event = (ip_event_got_ip_t *)event_data;
        int rssi = -50;
        wifi_ap_record_t ap = { 0 };
        if (esp_wifi_sta_get_ap_info(&ap) == ESP_OK) {
            rssi = ap.rssi;
        }
        cloud_uplink_set_network(true, rssi);
        ESP_LOGI(TAG, "STA got IP " IPSTR ", rssi=%d", IP2STR(&event->ip_info.ip), rssi);
        start_sntp();
    }
}

static void wifi_reconnect_task(void *arg)
{
    (void)arg;
    while (1) {
        vTaskDelay(pdMS_TO_TICKS(5000));
        if (!s_sta_connected) {
            if (SW_WIFI_SSID_BACKUP[0] != '\0' && s_sta_fail_count >= 2) {
                s_sta_slot ^= 1;
                s_sta_fail_count = 0;
                apply_sta_credentials(s_sta_slot);
                ESP_LOGI(TAG, "STA failover to slot=%u", s_sta_slot);
            }
            esp_wifi_connect();
        }
    }
}

static void wifi_init_softap(void)
{
    esp_err_t err;

    setenv("TZ", "CST-8", 1);
    tzset();

    err = esp_netif_init();
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "esp_netif_init failed: %s", esp_err_to_name(err));
        return;
    }
    err = esp_event_loop_create_default();
    if (err != ESP_OK && err != ESP_ERR_INVALID_STATE) {
        ESP_LOGE(TAG, "esp_event_loop_create_default failed: %s",
                 esp_err_to_name(err));
        return;
    }

    esp_netif_t *ap_netif = esp_netif_create_default_wifi_ap();
    if (ap_netif == NULL) {
        ESP_LOGE(TAG, "create_default_wifi_ap failed");
        return;
    }
    esp_netif_t *sta_netif = esp_netif_create_default_wifi_sta();
    if (sta_netif == NULL) {
        ESP_LOGE(TAG, "create_default_wifi_sta failed");
        return;
    }

    wifi_init_config_t init_cfg = WIFI_INIT_CONFIG_DEFAULT();
    err = esp_wifi_init(&init_cfg);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "esp_wifi_init failed: %s", esp_err_to_name(err));
        return;
    }

    err = esp_event_handler_instance_register(WIFI_EVENT, ESP_EVENT_ANY_ID,
                                              wifi_event_handler, NULL, NULL);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "wifi event register failed: %s", esp_err_to_name(err));
    }
    err = esp_event_handler_instance_register(IP_EVENT, IP_EVENT_STA_GOT_IP,
                                              wifi_event_handler, NULL, NULL);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "ip event register failed: %s", esp_err_to_name(err));
    }

    err = esp_wifi_set_mode(WIFI_MODE_APSTA);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "set_mode failed: %s", esp_err_to_name(err));
        return;
    }

    wifi_config_t cfg = { 0 };
    strncpy((char *)cfg.ap.ssid, AP_SSID, sizeof(cfg.ap.ssid) - 1);
    strncpy((char *)cfg.ap.password, AP_PASSWORD, sizeof(cfg.ap.password) - 1);
    cfg.ap.ssid_len       = (uint8_t)strlen(AP_SSID);
    cfg.ap.channel        = AP_CHANNEL;        /* 固定信道，禁止自动切频 */
    cfg.ap.authmode       = WIFI_AUTH_WPA_WPA2_PSK;
    cfg.ap.max_connection = AP_MAX_CONN;
    cfg.ap.beacon_interval = 100;

    err = esp_wifi_set_config(WIFI_IF_AP, &cfg);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "set_config failed: %s", esp_err_to_name(err));
        return;
    }

    apply_sta_credentials(0);

    err = esp_wifi_start();
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "wifi_start failed: %s", esp_err_to_name(err));
        return;
    }

    /*
     * CSI 采集初始化已改为【首帧延迟初始化】（见 csi_late_init_if_needed
     * 与 udp_pose_task 收包路径）：esp_wifi_start 返回后立即调用
     * set_csi_config 会被驱动以 ESP_FAIL 拒绝（AP 接口尚未完全就绪），
     * 推迟到首帧数据到达时初始化。失败仍只降级不阻断（fail-open）。
     */

    /*
     * DHCP 地址池避开 192.168.4.2（契约 §1.1 归穿戴端静态地址）。
     * 否则后接入的电脑会先拿到 .2，导致：
     *   - 抓拍指令发错设备
     *   - 电脑访问 http://192.168.4.2/ 时实际访问自己（网页打不开）
     *
     * 时序要点：esp_wifi_start() 内部已经拉起 dhcps，所以必须先
     * dhcps_stop -> 写地址池 -> dhcps_start 才会被真正读取。
     * 只在 wifi_start 之前写是不生效的（wifi_start 会重新初始化 dhcps）。
     */
    {
        dhcps_lease_t lease;
        esp_err_t derr;

        memset(&lease, 0, sizeof(lease));
        lease.enable = true;
        /* IP4_ADDR 宏按网络序填 addr，替代旧写法 htonl(0xC0A8040A) 魔法数 */
        IP4_ADDR(&lease.start_ip, 192, 168, 4, 10);
        IP4_ADDR(&lease.end_ip,   192, 168, 4, 100);

        derr = esp_netif_dhcps_stop(ap_netif);
        if (derr != ESP_OK) {
            ESP_LOGW(TAG, "dhcps stop: %s", esp_err_to_name(derr));
        }
        derr = esp_netif_dhcps_option(ap_netif, ESP_NETIF_OP_SET,
                                      ESP_NETIF_REQUESTED_IP_ADDRESS,
                                      &lease, sizeof(lease));
        if (derr != ESP_OK) {
            ESP_LOGW(TAG, "dhcps lease option failed: %s (keep default pool)",
                     esp_err_to_name(derr));
        }
        derr = esp_netif_dhcps_start(ap_netif);
        if (derr != ESP_OK) {
            ESP_LOGW(TAG, "dhcps restart: %s", esp_err_to_name(derr));
        } else {
            ESP_LOGI(TAG, "dhcp pool: 192.168.4.10 - 192.168.4.100 (.2 reserved)");
        }
    }

    esp_wifi_set_ps(WIFI_PS_NONE);
    xTaskCreate(wifi_reconnect_task, "wifi_reconnect", 3072, NULL, 2, NULL);

    ESP_LOGI(TAG, "SoftAP started: ssid=%s channel=%d ip=192.168.4.1; STA=%s",
             AP_SSID, AP_CHANNEL, SW_WIFI_SSID);
}

/* ==========================================================================
 * 抓拍指令下发（契约 §1.3）
 * ========================================================================== */
static void send_snapshot_cmd(int sock)
{
    struct sockaddr_in dest;
    memset(&dest, 0, sizeof(dest));
    dest.sin_family      = AF_INET;
    dest.sin_port        = htons(UDP_PORT_SNAP);
    dest.sin_addr.s_addr = inet_addr(WEARABLE_IP);

    int sent = sendto(sock, SNAP_CMD, sizeof(SNAP_CMD), 0,
                      (struct sockaddr *)&dest, sizeof(dest));
    if (sent < 0) {
        ESP_LOGW(TAG, "snap cmd send failed (errno=%d)", errno);
    } else {
        ESP_LOGI(TAG, "snap cmd sent to %s:%d", WEARABLE_IP, UDP_PORT_SNAP);
    }
}

/* ==========================================================================
 * 状态变化沿处理。feed 与 tick 共用。
 *   seq：feed 路径传帧序号；tick 路径无帧传 0。
 * ========================================================================== */
static void handle_state_change(int sock,
                                fall_detector_t *det,
                                fall_state_t *last_state,
                                fall_state_t st,
                                uint16_t seq,
                                uint16_t mag_x100,
                                uint32_t now_ms)
{
    if (st == *last_state) {
        return;
    }

    ESP_LOGI(TAG, "STATE %s -> %s | seq=%u mag2=%u gyro2=%u t=%ums",
             fall_state_name(*last_state),
             fall_state_name(st),
             (unsigned)seq,
             (unsigned)det->last_mag2,
             (unsigned)det->last_gyro2,
             (unsigned)now_ms);

    if (st == FALL_STATE_CONFIRMED) {
        /* 确认跌倒：捕获冲击幅值并下发抓拍指令 */
        g_impact_mag = mag_x100;          /* 冲击幅值定格（告警屏显示） */
        g_has_impact = true;
#if ENABLE_OLED
        g_alarm_start_ms = now_ms;        /* 告警计时起点（OLED T+NNs） */
#endif
        send_snapshot_cmd(sock);
    } else if (*last_state == FALL_STATE_CONFIRMED) {
        /* 离开告警态：解除 */
        g_has_impact = false;
#if ENABLE_OLED
        g_alarm_start_ms = 0;
#endif
    }
    /* 状态沿 -> 上云事件（非阻塞入队；§1.6.1 非阻塞铁律） */
    cloud_evt_type_t evt;
    if (st == FALL_STATE_PENDING) {
        evt = CLOUD_EVT_FALL_SUSPECTED;
    } else if (st == FALL_STATE_CONFIRMED) {
        evt = CLOUD_EVT_FALL_CONFIRMED;
    } else if (*last_state == FALL_STATE_PENDING &&
               (st == FALL_STATE_IDLE || st == FALL_STATE_WALK)) {
        evt = CLOUD_EVT_FALL_CANCELLED;
    } else if (*last_state == FALL_STATE_CONFIRMED &&
               (st == FALL_STATE_IDLE || st == FALL_STATE_WALK)) {
        evt = CLOUD_EVT_ALARM_CLEARED;
    } else {
        evt = (cloud_evt_type_t)-1;
    }
    if ((int)evt >= 0) {
        cloud_uplink_push_event(evt, det, now_ms, seq,
                                fall_detector_alarm_active(det));
        cloud_status_publish(det, now_ms);
    }
    *last_state = st;
}

/* ==========================================================================
 * UDP 收包 + 判定主任务
 * ========================================================================== */
static void udp_pose_task(void *arg)
{
    (void)arg;

    int sock = socket(AF_INET, SOCK_DGRAM, IPPROTO_IP);
    if (sock < 0) {
        ESP_LOGE(TAG, "socket create failed");
        vTaskDelete(NULL);
        return;
    }

    struct sockaddr_in bind_addr;
    memset(&bind_addr, 0, sizeof(bind_addr));
    bind_addr.sin_family      = AF_INET;
    bind_addr.sin_port        = htons(UDP_PORT_POSE);
    bind_addr.sin_addr.s_addr = htonl(INADDR_ANY);

    if (bind(sock, (struct sockaddr *)&bind_addr, sizeof(bind_addr)) != 0) {
        ESP_LOGE(TAG, "bind :%d failed", UDP_PORT_POSE);
        close(sock);
        vTaskDelete(NULL);
        return;
    }
    ESP_LOGI(TAG, "UDP listening on :%d", UDP_PORT_POSE);

    /*
     * 收包超时：数据流停摆时任务也要周期醒来跑 fall_detector_tick，
     * 保证告警超时解除、掉线保护、状态发布不依赖"下一帧到达"。
     *
     * 不用 SO_RCVTIMEO：本 IDF 构建下实测该选项对 recvfrom 不生效，
     * 无数据时任务会永久阻塞，导致 fall_detector_tick / status_publish
     * 全部停摆（OLED 冻结、告警超时失效）。
     *
     * 改用 poll() 显式等待：每 100ms 返回一次，无数据走空闲路径。
     * 这是阻塞式 recvfrom 唯一可靠的超时手段。
     */
    const int RX_POLL_TIMEOUT_MS = 100;

    fall_detector_t det;
    fall_detector_init(&det);
    posture_parser_reset();

    fall_state_t last_state   = det.state;
    uint32_t     last_stats_ms = 0;
    uint16_t     last_mag_x100 = 0;      /* 最近一次合加速度幅值（0.01g） */
    uint16_t     peak_mag_x100 = 0;      /* 本统计窗口内峰值幅值（冲击观测用） */
    int16_t      last_raw_acc[3] = { 0, 0, 0 };
    uint32_t     last_status_ms = 0;
#if ENABLE_OLED
    /* 仅 OLED 状态快照需要记住最近序号；模块关闭时不声明，避免未使用告警 */
    uint16_t     last_seq      = 0;
#endif

    uint8_t rxbuf[128];

    while (1) {
        /*
         * 先 poll 再收：poll 超时返回 0 时走"无数据"分支，
         * 保证 tick/遥测/状态发布按 100ms 节拍推进。
         * POLLIN 就绪后再 recvfrom 必然立即返回，不会阻塞。
         */
        struct pollfd pfd;
        pfd.fd      = sock;
        pfd.events  = POLLIN;
        pfd.revents = 0;

        int pr = poll(&pfd, 1, RX_POLL_TIMEOUT_MS);
        int len = 0;
        if (pr > 0 && (pfd.revents & POLLIN) != 0) {
            len = (int)recvfrom(sock, rxbuf, sizeof(rxbuf), 0, NULL, NULL);
            if (len < 0) {
                len = 0;      /* 读出错按无数据处理，避免 errno 分支打断节拍 */
            }
        }
        uint32_t now_ms = (uint32_t)(esp_timer_get_time() / 1000ULL);

        if (len <= 0) {
            /*
             * 超时/无数据：也要推进告警超时与掉线保护（每 100ms 一次）。
             * 状态机解除 -> 照常走状态变化沿。
             */
            fall_state_t st = fall_detector_tick(&det, now_ms);
            handle_state_change(sock, &det, &last_state, st, 0,
                                0u, now_ms);
#if ENABLE_OLED
            status_publish(&det, last_seq);
#endif
            if (g_wearable_link &&
                g_last_valid_frame_ms != 0 &&
                now_ms - g_last_valid_frame_ms > 3000u) {
                set_wearable_link_lost(&det, now_ms);
            }
            /*
             * 空闲时也要走统计打印：若在此直接 continue，
             * 「穿戴端断线」时 STATS 一行都不输出，无法从日志判断
             * 收包任务是否还在跑。因此跳转到统计段再回循环头。
             */
            goto stats_tick;
        }
        g_packets++;

        /* 逐字节喂给流式解析器（天然兼容粘包/半包/错位） */
        int i;
        for (i = 0; i < len; i++) {
            posture_frame_t frame;
            posture_result_t r = posture_parser_feed(rxbuf[i], &frame);

            if (r == POSTURE_BAD) {
                g_frames_bad++;
                continue;
            }
            if (r != POSTURE_OK) {
                continue;   /* POSTURE_WAIT */
            }

            g_frames_ok++;
            g_last_frame_seq = frame.seq;
            g_last_valid_frame_ms = now_ms;
#if ENABLE_OLED
            g_last_frame_ms = now_ms;    /* 数据流存活判据（UI P1/P2 LINK） */
#endif

            /* 合加速度幅值（0.01g）——快照与统计用，纯整数换算，无浮点 */
            last_mag_x100 = fall_acc_mag_centi_g(frame.acc);
            last_raw_acc[0] = frame.acc[0];
            last_raw_acc[1] = frame.acc[1];
            last_raw_acc[2] = frame.acc[2];
            if (last_mag_x100 > peak_mag_x100) {
                peak_mag_x100 = last_mag_x100;
            }
#if ENABLE_OLED
            g_last_mag_x100 = last_mag_x100;
            g_last_acc[0] = frame.acc[0];
            g_last_acc[1] = frame.acc[1];
            g_last_acc[2] = frame.acc[2];
            g_last_gyro[0] = frame.gyro[0];
            g_last_gyro[1] = frame.gyro[1];
            g_last_gyro[2] = frame.gyro[2];
#endif

            /* CSI：首帧到达时延迟初始化（见 csi_late_init_if_needed），
             * 之后每个姿态包结算一次统计量，并把最新窗口方差喂给
             * 判定器（CSI_JUDGE_ENABLE=1 时作为确认辅助判据，
             * 默认 0 时 fall_detector_set_csi 为空操作）。 */
            csi_late_init_if_needed();
            csi_feed_packet();
            fall_detector_set_csi(&det, csi_get_variance(), csi_ready());

            /* 跌倒判定 */
            fall_state_t st = fall_detector_feed(&det,
                                                 frame.acc,
                                                 frame.gyro,
                                                 now_ms);

            /* 状态变化沿处理 */
            handle_state_change(sock, &det, &last_state, st, frame.seq,
                                last_mag_x100, now_ms);

#if ENABLE_OLED
            last_seq = frame.seq;
#endif
            if (!g_wearable_link) {
                set_wearable_link_restored(&det, now_ms);
            }

            /*
             * SD 记录：非阻塞入队，绝不在此写卡。
             * 时序约束见 sd_log.h（写卡耗时可打断 100ms 收包节拍）。
             */
#if ENABLE_SD_LOG
            {
                sd_log_item_t rec;
                rec.ts_ms   = now_ms;
                rec.seq     = frame.seq;
                rec.acc[0]  = frame.acc[0];
                rec.acc[1]  = frame.acc[1];
                rec.acc[2]  = frame.acc[2];
                rec.gyro[0] = frame.gyro[0];
                rec.gyro[1] = frame.gyro[1];
                rec.gyro[2] = frame.gyro[2];
                rec.csi_var = csi_get_variance();
                rec.state   = (uint8_t)st;
                sd_log_push(&rec);
            }
#endif

            /* 50 Hz 遥测 -> 上云（TEL 微批入队，200ms 一批） */
            {
                cloud_tel_frame_t tel;
                tel.ts_ms   = now_ms;
                tel.seq     = frame.seq;
                tel.acc[0]  = frame.acc[0];
                tel.acc[1]  = frame.acc[1];
                tel.acc[2]  = frame.acc[2];
                tel.gyro[0] = frame.gyro[0];
                tel.gyro[1] = frame.gyro[1];
                tel.gyro[2] = frame.gyro[2];
                tel.csi_var = csi_get_variance();
                tel.state   = (uint8_t)st;
                cloud_uplink_push_tel(&tel);
            }

#if ENABLE_OLED
            status_publish(&det, last_seq);
#endif
        }

stats_tick:
        if (last_status_ms == 0 || now_ms - last_status_ms >= 1000u) {
            last_status_ms = now_ms;
            cloud_status_publish(&det, now_ms);
        }

        /* 周期统计（原始日志，供验收查） */
        if (last_stats_ms == 0) {
            last_stats_ms = now_ms;
        } else if (now_ms - last_stats_ms >= STATS_PERIOD_MS) {
            last_stats_ms = now_ms;
#if ENABLE_SD_LOG
            ESP_LOGI(TAG, "STATS packets=%u frames_ok=%u frames_bad=%u "
                          "state=%s mag=%u.%02ug peak=%u.%02ug sd_drop=%u "
                          "acc=%d,%d,%d",
                     (unsigned)g_packets,
                     (unsigned)g_frames_ok,
                     (unsigned)g_frames_bad,
                     fall_state_name(det.state),
                     (unsigned)(last_mag_x100 / 100u),
                     (unsigned)(last_mag_x100 % 100u),
                     (unsigned)(peak_mag_x100 / 100u),
                     (unsigned)(peak_mag_x100 % 100u),
                     (unsigned)sd_log_dropped(),
                     (int)last_raw_acc[0], (int)last_raw_acc[1],
                     (int)last_raw_acc[2]);
            peak_mag_x100 = 0;
#else
            ESP_LOGI(TAG, "STATS packets=%u frames_ok=%u frames_bad=%u "
                          "state=%s mag=%u.%02ug peak=%u.%02ug "
                          "acc=%d,%d,%d",
                     (unsigned)g_packets,
                     (unsigned)g_frames_ok,
                     (unsigned)g_frames_bad,
                     fall_state_name(det.state),
                     (unsigned)(last_mag_x100 / 100u),
                     (unsigned)(last_mag_x100 % 100u),
                     (unsigned)(peak_mag_x100 / 100u),
                     (unsigned)(peak_mag_x100 % 100u),
                     (int)last_raw_acc[0], (int)last_raw_acc[1],
                     (int)last_raw_acc[2]);
            peak_mag_x100 = 0;
#endif
        }
    }
}

/* OLED 单页状态渲染任务已由 ui_app.c 的 ui 任务取代（多页面 UI）；
 * 快照填充逻辑同样移至 ui 任务。 */

/* ==========================================================================
 * 入口
 * ========================================================================== */
void app_main(void)
{
    ESP_LOGI(TAG, "base_station (ESP32-S3) starting");

    /* NVS */
    esp_err_t err = nvs_flash_init();
    if (err == ESP_ERR_NVS_NO_FREE_PAGES ||
        err == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        ESP_LOGW(TAG, "nvs erase & retry");
        nvs_flash_erase();
        err = nvs_flash_init();
    }
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "nvs_flash_init failed: %s", esp_err_to_name(err));
    }

    /* 状态快照互斥量（先于任何使用它的任务创建） */
#if ENABLE_OLED
    g_status_mtx = xSemaphoreCreateMutex();
    if (g_status_mtx == NULL) {
        ESP_LOGE(TAG, "status mutex create failed, OLED disabled");
    }
    memset(&g_status, 0, sizeof(g_status));
    snprintf(g_status.sd_file, sizeof(g_status.sd_file), "%s", "-");
#endif

    /*
     * 扩展模块初始化顺序：SD -> OLED -> Wi-Fi。
     * 两者失败都只是"该功能不可用"，绝不阻断主链路。
     * SD 放在 Wi-Fi 之前：卡初始化/挂载较慢，避免与射频启动互相干扰。
     */
#if ENABLE_SD_LOG
    if (sd_log_init() != ESP_OK) {
        ESP_LOGE(TAG, "sd log init failed, data recording disabled");
    }
#else
    ESP_LOGW(TAG, "sd log disabled by board_pins.h");
#endif

#if ENABLE_OLED
    if (oled_init() != ESP_OK) {
        ESP_LOGE(TAG, "oled init failed, status display disabled");
    }
#else
    ESP_LOGW(TAG, "oled disabled by board_pins.h");
#endif

    /* 可视化设置：NVS 恢复（OLED 对比度/边缘补偿在 UI 任务等面板就绪后应用） */
    (void)settings_init();

    cloud_status_publish_boot();

    /* Wi-Fi SoftAP */
    wifi_init_softap();

    /* UDP 收包 + 判定任务 */
    xTaskCreate(udp_pose_task, "udp_pose", 4096, NULL, 5, NULL);

    /* 上云桥局域网上行（UDP 8890；HELLO 发现、EVT/TEL 组包） */
    if (cloud_uplink_start() != ESP_OK) {
        ESP_LOGE(TAG, "cloud uplink start failed, cloud disabled");
    }

    /* 多页面 UI（OLED 就绪时启动） */
#if ENABLE_OLED
    ui_app_start();
#endif

    ESP_LOGI(TAG, "main init done");
}
