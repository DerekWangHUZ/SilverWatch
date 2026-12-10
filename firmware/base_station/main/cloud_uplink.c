/*
 * cloud_uplink.c -- 基站 -> 上云桥 的局域网段上行（UDP 8890）
 *
 * 线上格式见 docs/接口协议规范.md §1.6：
 *   EVT  JSON：统一信封 + body.event_id/evt_seq/type/replayed_after_outage/payload，
 *        payload 字段与 device-bridge events.py 的七类事件语义一致；
 *   TEL  二进制微批：12B 头 + N x 27B（raw_18b 原样透传），N=10，单包 282B；
 *   HELLO / ACK 由桥发往基站 8890，基站记录桥地址并累计确认 evt_seq。
 *
 * 非阻塞铁律（§1.6.1）：udp_pose_task / handle_state_change 只拷贝入队，
 * cloud_task（优先级 3，低于 udp_pose 的 5）负责组包与发送。
 */

#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include <math.h>
#include <time.h>
#include <sys/time.h>

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/semphr.h"
#include "esp_log.h"
#include "esp_err.h"
#include "esp_timer.h"
#include "esp_wifi.h"
#include "nvs.h"

#include "lwip/sockets.h"
#include <sys/poll.h>

#include "cloud_config.h"
#include "cloud_uplink.h"

#if SW_CLOUD_DIRECT
#include "esp_http_client.h"
#include "esp_crt_bundle.h"
#include "esp_system.h"
#endif

static const char *TAG = "CLOUD";

#define SW_NVS_NAMESPACE   "sw"
#define SW_NVS_KEY_BOOT    "boot_id"
#define EVT_JSON_MAX       1024
#define HELLO_MAX          256
#define STATUS_JSON_MAX    512

/* --- 模块状态（cloud_task / api 任务之外只通过接口访问） --- */

static uint32_t s_boot_id = 0;
static char     s_device_id[16];            /* "bs-xxxxxx" + NUL */

typedef struct {
    cloud_evt_type_t type;
    uint16_t evt_seq;           /* 入队时分配，重传期间保持不变 */
    uint16_t seq;               /* 穿戴端帧序号（tick 路径为 0） */
    int16_t  acc[3];
    uint32_t csi_var;
    uint32_t now_ms;            /* 事件发生时刻（esp_timer 单调毫秒） */
    uint32_t outage_ms;         /* 断链持续毫秒数 */
    uint32_t impact_time_ms;    /* 判定器记忆：冲击时刻 */
    uint32_t confirm_time_ms;   /* 判定器记忆：确认时刻 */
    bool     alarm_locked;      /* 断链/恢复时的告警锁存状态 */
    uint32_t last_mag2;         /* 判定器记忆：冲击/末帧合加速度平方 LSB^2 */
    uint16_t impact_mag_x100;   /* 撞击幅值 0.01g（suspected/confirmed 用） */
    uint8_t  attempts;          /* 直连模式发送失败次数 */
} cloud_evt_item_t;

typedef struct {
    uint32_t uptime_ms;
    uint8_t  state;
    bool     wearable_link;
    uint32_t frames_ok;
    uint32_t frames_bad;
    uint32_t sd_drop;
    bool     oled_ok;
    bool     sd_ok;
    char     sd_file[32];
    char     csi_mode[8];
} cloud_status_copy_t;

static cloud_evt_item_t s_evt_ring[CLOUD_EVT_RING_CAPACITY];
static int              s_evt_head = 0;     /* 下一条待发送 */
static int              s_evt_count = 0;
static SemaphoreHandle_t s_evt_mtx = NULL;

static cloud_tel_frame_t s_tel_ring[CLOUD_TEL_FRAMES_PER_BATCH];
static int               s_tel_count = 0;
static SemaphoreHandle_t s_tel_mtx = NULL;
static uint16_t          s_tel_batch_seq = 0;
static uint32_t          s_tel_dropped = 0;

/* 真机 clip：20s 原始帧环 + 冲击前 5s / 确认后 8s 切片。 */
#define CLIP_RING_CAP        1000
#define CLIP_PRE_MS          5000u
#define CLIP_POST_MS         8000u
#define CLIP_JSON_MAX        40960
#define CLIP_HTTP_TIMEOUT_MS 15000
#define CLIP_RETRY_MS        5000u
#define CLIP_TOTAL_TIMEOUT_MS 60000u
static cloud_tel_frame_t s_clip_ring[CLIP_RING_CAP];
static int               s_clip_head = 0;
static int               s_clip_count = 0;
static volatile bool     s_clip_pending = false;
static volatile uint16_t s_clip_evt_seq = 0;
static volatile uint32_t s_clip_impact_ms = 0;
static volatile uint32_t s_clip_confirm_ms = 0;
static volatile uint32_t s_clip_trigger_ms = 0;
static char              s_clip_event_id[64];
#if SW_CLOUD_DIRECT
static cloud_tel_frame_t *s_clip_frames = NULL;
static int               s_clip_frame_count = 0;
static int               s_clip_impact_idx = 0;
static int               s_clip_confirm_idx = 0;
static bool              s_clip_frozen = false;
static char             *s_clip_json = NULL;
static size_t            s_clip_json_len = 0;
static int               s_clip_attempts = 0;
static uint32_t          s_clip_last_try_ms = 0;
#endif
static cloud_status_snapshot_t s_status_snapshot = {
    .state = 0,
    .wearable_link = true,
    .oled_ok = false,
    .sd_ok = false,
    .sd_file = "-",
    .csi_mode = "stub",
};
static SemaphoreHandle_t s_status_mtx = NULL;

/* L1 链路状态（HELLO / ACK 维护） */
#if !SW_CLOUD_DIRECT
static struct sockaddr_in s_bridge_addr;
static uint32_t s_hello_last_ms = 0;
static int      s_cloud_sock = -1;
#endif
static bool     s_have_bridge = false;
static uint32_t s_ack_seq = 0;              /* 桥累计确认到的事件序号 */

static uint16_t s_evt_seq = 0;              /* 本 boot 事件序号 1.. */
static uint32_t s_confirm_start_ms = 0;     /* 告警开始时刻（alarm.cleared 用） */
static char     s_last_confirmed_event_id[64] = "";
static uint32_t s_evt_last_send_ms = 0;
static bool     s_impact_tracking = false;  /* PENDING 窗口峰值跟踪开关 */
static uint32_t s_impact_peak_mag2 = 0;     /* 冲击至确认/取消的峰值幅值 LSB^2 */
static uint32_t s_link_lost_ms = 0;         /* 最近一次穿戴端断链起始时刻 */

static volatile bool s_net_connected = false;
static volatile bool s_time_synced = false;
static volatile int  s_sta_rssi_dbm = -50;

#if SW_CLOUD_DIRECT
typedef struct {
    uint32_t ts_ms;
    float    acc_g[3];
    float    acc_peak_g;
    float    gyro_peak_dps;
    uint32_t csi_var;
    uint8_t  state;
} cloud_point_t;

#define CLOUD_POINT_MAX       10
#define CLOUD_TEL_GROUP       5
#define CLOUD_HTTP_RESP_MAX   512

static cloud_point_t s_points[CLOUD_POINT_MAX];
static int           s_point_count = 0;
static cloud_tel_frame_t s_group[CLOUD_TEL_GROUP];
static int           s_group_count = 0;
static uint32_t      s_telemetry_dropped = 0;
static esp_http_client_handle_t s_http = NULL;
#endif

/* ==========================================================================
 * 工具
 * ========================================================================== */

static uint32_t now_ms(void)
{
    return (uint32_t)(esp_timer_get_time() / 1000ULL);
}

static void iso_from_mono(uint32_t mono_ms, char *buf, size_t cap)
{
    struct timeval tv;
    gettimeofday(&tv, NULL);
    uint32_t now = now_ms();
    uint32_t delta = now > mono_ms ? now - mono_ms : 0;
    time_t seconds = tv.tv_sec - (time_t)(delta / 1000u);
    int millis = (int)(delta % 1000u);
    struct tm tm_local;
    localtime_r(&seconds, &tm_local);
    snprintf(buf, cap, "%04d-%02d-%02dT%02d:%02d:%02d.%03d+08:00",
             tm_local.tm_year + 1900, tm_local.tm_mon + 1, tm_local.tm_mday,
             tm_local.tm_hour, tm_local.tm_min, tm_local.tm_sec, millis);
}

static void iso_now(char *buf, size_t cap)
{
    iso_from_mono(now_ms(), buf, cap);
}

#if SW_CLOUD_DIRECT
static char   s_http_resp[CLOUD_HTTP_RESP_MAX];
static size_t s_http_resp_len;

static esp_err_t http_event_handler(esp_http_client_event_t *evt)
{
    if (evt->event_id == HTTP_EVENT_ON_DATA && evt->data != NULL &&
        evt->data_len > 0) {
        size_t room = sizeof(s_http_resp) - 1 - s_http_resp_len;
        size_t n = (size_t)evt->data_len < room ? (size_t)evt->data_len : room;
        memcpy(s_http_resp + s_http_resp_len, evt->data, n);
        s_http_resp_len += n;
        s_http_resp[s_http_resp_len] = '\0';
    }
    return ESP_OK;
}

static esp_http_client_handle_t http_client_get(void)
{
    if (s_http != NULL) {
        return s_http;
    }
    esp_http_client_config_t cfg = {
        .url = SW_CLOUD_BASE_URL "/healthz",
        .method = HTTP_METHOD_GET,
        .timeout_ms = 6000,
        .buffer_size = 2048,
        .buffer_size_tx = 2048,
        .keep_alive_enable = true,
        .crt_bundle_attach = esp_crt_bundle_attach,
        .event_handler = http_event_handler,
    };
    s_http = esp_http_client_init(&cfg);
    return s_http;
}

static bool http_post_json_ex(const char *path, const char *json, size_t len,
                              char *resp, size_t resp_cap, int timeout_ms)
{
    if (resp != NULL && resp_cap > 0) {
        resp[0] = '\0';
    }
    esp_http_client_handle_t client = http_client_get();
    if (client == NULL) {
        return false;
    }
    char url[192];
    snprintf(url, sizeof(url), "%s%s", SW_CLOUD_BASE_URL, path);
    esp_http_client_set_url(client, url);
    esp_http_client_set_method(client, HTTP_METHOD_POST);
    esp_http_client_set_header(client, "Content-Type", "application/json");
    esp_http_client_set_header(client, "Authorization",
                               "Bearer " SW_DEVICE_TOKEN);
    esp_http_client_set_post_field(client, json, (int)len);
    if (timeout_ms > 0) {
        esp_http_client_set_timeout_ms(client, timeout_ms);
    }

    s_http_resp_len = 0;
    s_http_resp[0] = '\0';
    esp_err_t err = esp_http_client_perform(client);
    if (err != ESP_OK) {
        ESP_LOGW(TAG, "POST %s failed: %s", path, esp_err_to_name(err));
        esp_http_client_cleanup(s_http);
        s_http = NULL;
        return false;
    }
    int status = esp_http_client_get_status_code(client);
    if (resp != NULL && resp_cap > 1) {
        size_t n = s_http_resp_len < resp_cap - 1 ? s_http_resp_len : resp_cap - 1;
        memcpy(resp, s_http_resp, n);
        resp[n] = '\0';
    }
    if (status < 200 || status >= 300) {
        ESP_LOGW(TAG, "POST %s -> HTTP %d: %.240s", path, status,
                 (resp != NULL && resp[0] != '\0') ? resp : "(no body)");
        return false;
    }
    return true;
}

static bool http_post_json(const char *path, const char *json, size_t len,
                           char *resp, size_t resp_cap)
{
    return http_post_json_ex(path, json, len, resp, resp_cap, 6000);
}
#endif

static uint16_t mag_x100_from_mag2(uint32_t mag2)
{
    uint32_t lsb = fall_isqrt_u32(mag2);
    return (uint16_t)((lsb * 100u + 1024u) / (uint32_t)ACC_LSB_PER_G);
}

/* 有限字符集内找子串（JSON 帧很小，朴素扫描足够）。 */
static const char *find_substr(const char *hay, int hlen,
                               const char *needle, int nlen)
{
    for (int i = 0; i + nlen <= hlen; i++) {
        if (memcmp(hay + i, needle, (size_t)nlen) == 0) {
            return hay + i;
        }
    }
    return NULL;
}

static const char *evt_type_name(cloud_evt_type_t type)
{
    switch (type) {
        case CLOUD_EVT_FALL_SUSPECTED:  return "fall.suspected";
        case CLOUD_EVT_FALL_CONFIRMED:  return "fall.confirmed";
        case CLOUD_EVT_FALL_CANCELLED:  return "fall.cancelled";
        case CLOUD_EVT_ALARM_CLEARED:   return "alarm.cleared";
        case CLOUD_EVT_LINK_LOST:       return "wearable.link_lost";
        case CLOUD_EVT_LINK_RESTORED:   return "wearable.link_restored";
        case CLOUD_EVT_DEVICE_BOOT:     return "device.boot";
        default:                        return "unknown";
    }
}

static const char *cloud_state_name(uint8_t state)
{
    switch ((fall_state_t)state) {
        case FALL_STATE_IDLE:      return "idle";
        case FALL_STATE_WALK:      return "walk";
        case FALL_STATE_PENDING:   return "fall_pending";
        case FALL_STATE_CONFIRMED: return "fall_confirmed";
        default:                   return "idle";
    }
}

static void status_copy_locked(cloud_status_copy_t *out)
{
    xSemaphoreTake(s_status_mtx, portMAX_DELAY);
    out->uptime_ms = s_status_snapshot.uptime_ms;
    out->state = s_status_snapshot.state;
    out->wearable_link = s_status_snapshot.wearable_link;
    out->frames_ok = s_status_snapshot.frames_ok;
    out->frames_bad = s_status_snapshot.frames_bad;
    out->sd_drop = s_status_snapshot.sd_drop;
    out->oled_ok = s_status_snapshot.oled_ok;
    out->sd_ok = s_status_snapshot.sd_ok;
    snprintf(out->sd_file, sizeof(out->sd_file), "%s",
             s_status_snapshot.sd_file ? s_status_snapshot.sd_file : "-");
    snprintf(out->csi_mode, sizeof(out->csi_mode), "%s",
             s_status_snapshot.csi_mode ? s_status_snapshot.csi_mode : "stub");
    xSemaphoreGive(s_status_mtx);
}

static void nvs_boot_id_load(void)
{
    nvs_handle_t h;
    if (nvs_open(SW_NVS_NAMESPACE, NVS_READWRITE, &h) == ESP_OK) {
        uint32_t v = 0;
        if (nvs_get_u32(h, SW_NVS_KEY_BOOT, &v) != ESP_OK) {
            v = 0;
        }
        s_boot_id = v + 1;
        nvs_set_u32(h, SW_NVS_KEY_BOOT, s_boot_id);
        nvs_commit(h);
        nvs_close(h);
    } else {
        s_boot_id = 1;
        ESP_LOGW(TAG, "nvs open failed, boot_id starts at 1 (volatile)");
    }
}

static void device_id_from_mac(void)
{
    uint8_t mac[6] = { 0 };
    esp_wifi_get_mac(WIFI_IF_AP, mac);
    snprintf(s_device_id, sizeof(s_device_id), "bs-%02x%02x%02x",
             mac[3], mac[4], mac[5]);
}

#if !SW_CLOUD_DIRECT
static bool send_json(const char *json, size_t len)
{
    if (!s_have_bridge || s_cloud_sock < 0) {
        return false;
    }
    int sent = sendto(s_cloud_sock, json, len, 0,
                      (struct sockaddr *)&s_bridge_addr,
                      sizeof(s_bridge_addr));
    return sent == (int)len;
}
#endif

static bool build_status_json(char *buf, size_t cap, size_t *out_len)
{
    cloud_status_copy_t status;
    status_copy_locked(&status);

    char occurred[40];
    iso_now(occurred, sizeof(occurred));
    int n = snprintf(buf, cap,
        "{\"v\":1,\"kind\":\"status\",\"device_id\":\"%s\","
        "\"boot_id\":%u,\"source\":\"live\",\"device_ts_ms\":%u,"
        "\"occurred_at\":\"%s\",\"time_quality\":\"anchored\","
        "\"body\":{\"uptime_ms\":%u,\"state\":\"%s\","
        "\"wearable_link\":%s,\"frames_ok\":%u,\"frames_bad\":%u,"
        "\"oled_ok\":%s,\"sd_ok\":%s,\"sd_drop\":%u,\"csi_mode\":\"%s\"",
        s_device_id, (unsigned)s_boot_id, (unsigned)now_ms(), occurred,
        (unsigned)status.uptime_ms,
        cloud_state_name(status.state),
        status.wearable_link ? "true" : "false",
        (unsigned)status.frames_ok, (unsigned)status.frames_bad,
        status.oled_ok ? "true" : "false", status.sd_ok ? "true" : "false",
        (unsigned)status.sd_drop, status.csi_mode);
#if SW_CLOUD_DIRECT
    int rssi = s_sta_rssi_dbm;
    if (rssi > -1) rssi = -1;
    if (rssi < -120) rssi = -120;
    n += snprintf(buf + n, cap - (size_t)n,
        ",\"bridge\":{\"bridge_id\":\"edge-bs\",\"outbox_pending\":%u,"
        "\"rssi_dbm\":%d}}}",
        (unsigned)cloud_uplink_pending_events(), rssi);
#else
    n += snprintf(buf + n, cap - (size_t)n, "}}");
#endif
    if (n < 0 || (size_t)n >= cap) {
        return false;
    }
    *out_len = (size_t)n;
    return true;
}

/* ==========================================================================
 * EVT JSON 组包（payload 与 device-bridge events.py 语义对齐）
 * ========================================================================== */

static bool build_evt_json(const cloud_evt_item_t *e, char *buf, size_t cap,
                           size_t *out_len)
{
    uint16_t seq = e->evt_seq;
    char event_id[64];
    snprintf(event_id, sizeof(event_id), "%s:%u:%u",
             s_device_id, (unsigned)s_boot_id, (unsigned)seq);
    char occurred[40];
    iso_from_mono(e->now_ms, occurred, sizeof(occurred));

    int n = snprintf(buf, cap,
        "{\"v\":1,\"kind\":\"event\",\"device_id\":\"%s\",\"boot_id\":%u,"
        "\"source\":\"live\",\"device_ts_ms\":%u,\"occurred_at\":\"%s\","
        "\"time_quality\":\"anchored\","
        "\"body\":{\"event_id\":\"%s\",\"evt_seq\":%u,\"type\":\"%s\","
        "\"replayed_after_outage\":false,\"payload\":{",
        s_device_id, (unsigned)s_boot_id, (unsigned)e->now_ms, occurred,
        event_id, (unsigned)seq, evt_type_name(e->type));
    if (n < 0 || (size_t)n >= cap) {
        return false;
    }
    size_t used = (size_t)n;
    cloud_status_copy_t status;
    status_copy_locked(&status);

    switch (e->type) {
    case CLOUD_EVT_DEVICE_BOOT:
        n = snprintf(buf + used, cap - used,
            "\"fw_version\":\"sw-bs-1.0.0\",\"wifi_role\":\"softap\","
            "\"channel\":6,\"thresholds\":{\"impact_g\":3.0,\"still_ms\":1500,"
            "\"pending_max_ms\":4000,\"getup_dps\":100.0,\"getup_hold_ms\":400},"
            "\"peripherals\":{\"oled_ok\":%s,\"sd_ok\":%s,\"sd_file\":\"%s\"}}}",
            status.oled_ok ? "true" : "false",
            status.sd_ok ? "true" : "false",
            status.sd_file);
        break;
    case CLOUD_EVT_FALL_SUSPECTED: {
        n = snprintf(buf + used, cap - used,
            "\"from_state\":\"idle\",\"impact_ts_ms\":%u,"
            "\"impact_acc_g\":%u.%02u,\"pose_seq\":%u}}",
            (unsigned)e->now_ms,
            (unsigned)(e->impact_mag_x100 / 100u),
            (unsigned)(e->impact_mag_x100 % 100u),
            (unsigned)e->seq);
        break;
    }
    case CLOUD_EVT_FALL_CONFIRMED: {
        uint32_t latency = e->confirm_time_ms > e->impact_time_ms
                               ? e->confirm_time_ms - e->impact_time_ms
                               : 0u;
        n = snprintf(buf + used, cap - used,
            "\"from_state\":\"fall_pending\",\"impact_ts_ms\":%u,"
            "\"confirm_ts_ms\":%u,\"confirm_latency_ms\":%u,"
            "\"peak_acc_g\":%u.%02u,\"still_window_ms\":1500,"
            "\"still_duration_ms\":%u,"
            "\"posture_gate\":{\"status\":\"disabled\",\"angle_deg\":null},"
            "\"csi\":{\"mode\":\"stub\",\"judge_enabled\":false,"
            "\"variance\":%u},"
            "\"local_snapshot\":{\"triggered\":true,"
            "\"storage\":\"wearable_psram_only\"}}}",
            (unsigned)e->impact_time_ms, (unsigned)e->confirm_time_ms,
            (unsigned)latency,
            (unsigned)(e->impact_mag_x100 / 100u),
            (unsigned)(e->impact_mag_x100 % 100u),
            (unsigned)latency,
            (unsigned)e->csi_var);
        break;
    }
    case CLOUD_EVT_FALL_CANCELLED: {
        uint32_t duration = e->now_ms > e->impact_time_ms
                                ? e->now_ms - e->impact_time_ms
                                : 0u;
        bool timeout = duration >= 4000u;
        n = snprintf(buf + used, cap - used,
            "\"to_state\":\"idle\",\"impact_ts_ms\":%u,\"duration_ms\":%u,"
            "\"peak_acc_g\":%u.%02u,\"cancel_reason\":\"%s\"}}",
            (unsigned)e->impact_time_ms, (unsigned)duration,
            (unsigned)(e->impact_mag_x100 / 100u),
            (unsigned)(e->impact_mag_x100 % 100u),
            timeout ? "pending_timeout_4s" : "motion_resumed");
        break;
    }
    case CLOUD_EVT_ALARM_CLEARED:
        n = snprintf(buf + used, cap - used,
            "\"to_state\":\"idle\",\"alarm_duration_ms\":%u,"
            "\"clear_reason\":\"auto_getup\",\"related_confirmed_event_id\":\"%s\"}}",
            (unsigned)(e->now_ms > s_confirm_start_ms
                           ? e->now_ms - s_confirm_start_ms : 0u),
            s_last_confirmed_event_id);
        break;
    case CLOUD_EVT_LINK_LOST:
    case CLOUD_EVT_LINK_RESTORED: {
        n = snprintf(buf + used, cap - used,
            "\"last_seq\":%u,\"outage_ms\":%u,\"alarm_locked\":%s}}",
            (unsigned)e->seq,
            (unsigned)e->outage_ms,
            e->alarm_locked ? "true" : "false");
        break;
    }
    default:
        n = snprintf(buf + used, cap - used, "}}");
        break;
    }

    if (n < 0 || used + (size_t)n + 2 > cap) {
        return false;
    }
    /* 各分支只闭合 payload/body（device.boot 还多一层 peripherals），
     * 这里统一闭合最外层事件信封。 */
    size_t end = used + (size_t)n;
    buf[end] = '}';
    buf[end + 1] = '\0';
    *out_len = end + 1;
    return true;
}

static bool evt_drop_acked(void)
{
    xSemaphoreTake(s_evt_mtx, portMAX_DELAY);
    bool dropped = false;
    while (s_evt_count > 0) {
        cloud_evt_item_t *head = &s_evt_ring[s_evt_head];
        if ((uint32_t)head->evt_seq > s_ack_seq) {
            break;
        }
        s_evt_head = (s_evt_head + 1) % CLOUD_EVT_RING_CAPACITY;
        s_evt_count--;
        dropped = true;
    }
    xSemaphoreGive(s_evt_mtx);
    return dropped;
}

static bool evt_try_send_head(void)
{
    cloud_evt_item_t e;

    xSemaphoreTake(s_evt_mtx, portMAX_DELAY);
    if (s_evt_count == 0) {
        xSemaphoreGive(s_evt_mtx);
        return false;
    }
    e = s_evt_ring[s_evt_head];     /* 只窥视不移除：未 ACK 即保留重传 */
    xSemaphoreGive(s_evt_mtx);

    char json[EVT_JSON_MAX];
    size_t len = 0;
    if (!build_evt_json(&e, json, sizeof(json), &len)) {
        ESP_LOGW(TAG, "evt json overflow, dropped");
        s_ack_seq = e.evt_seq;
        return true;
    }
#if SW_CLOUD_DIRECT
    char event_id[64];
    snprintf(event_id, sizeof(event_id), "%s:%u:%u",
             s_device_id, (unsigned)s_boot_id, (unsigned)e.evt_seq);
    char payload[EVT_JSON_MAX + 16];
    int plen = snprintf(payload, sizeof(payload), "{\"items\":[%s]}", json);
    if (plen < 0 || (size_t)plen >= sizeof(payload)) {
        ESP_LOGW(TAG, "evt batch overflow, dropped");
        s_ack_seq = e.evt_seq;
        return true;
    }
    char resp[CLOUD_HTTP_RESP_MAX];
    if (e.attempts == 0) {
        ESP_LOGI(TAG, "EVT #%u tx (%d B)", (unsigned)e.evt_seq, plen);
    }
    bool sent = http_post_json("/api/v1/ingest/events", payload, (size_t)plen,
                               resp, sizeof(resp));
    if (sent && strstr(resp, event_id) != NULL) {
        s_ack_seq = e.evt_seq;
        ESP_LOGI(TAG, "EVT #%u %s accepted",
                 (unsigned)e.evt_seq, evt_type_name(e.type));
        return true;
    }
    xSemaphoreTake(s_evt_mtx, portMAX_DELAY);
    if (s_evt_count > 0 && s_evt_ring[s_evt_head].evt_seq == e.evt_seq) {
        if (sent) {
            s_evt_ring[s_evt_head].attempts++;
            if (s_evt_ring[s_evt_head].attempts >= 3) {
                ESP_LOGW(TAG, "EVT #%u rejected by cloud, dropped: %.200s",
                         (unsigned)e.evt_seq, resp);
                s_ack_seq = e.evt_seq;
            }
        }
    }
    xSemaphoreGive(s_evt_mtx);
    if (!sent) {
        ESP_LOGD(TAG, "EVT #%u queued for retry", (unsigned)e.evt_seq);
    }
#else
    if (send_json(json, len)) {
        ESP_LOGI(TAG, "EVT #%u %s sent (%u B)",
                 (unsigned)e.evt_seq, evt_type_name(e.type), (unsigned)len);
    }
#endif
    return true;
}

/* ==========================================================================
 * TEL 二进制微批（§1.6.3，12B 头 + N x 27B）
 * ========================================================================== */

#if !SW_CLOUD_DIRECT
static void put_u16(uint8_t *p, uint16_t v)
{
    p[0] = (uint8_t)(v & 0xFF);
    p[1] = (uint8_t)(v >> 8);
}

static void put_u32(uint8_t *p, uint32_t v)
{
    p[0] = (uint8_t)(v & 0xFF);
    p[1] = (uint8_t)(v >> 8);
    p[2] = (uint8_t)(v >> 16);
    p[3] = (uint8_t)(v >> 24);
}

/* 还原 L0 的 18B 姿态帧（含帧头帧尾与 XOR 校验，协议 §1.2）。 */
static void put_raw18(uint8_t *p, const cloud_tel_frame_t *fr)
{
    p[0] = 0xAA;
    p[1] = 0x55;
    p[2] = (uint8_t)(fr->seq & 0xFF);
    p[3] = (uint8_t)(fr->seq >> 8);
    memcpy(&p[4], fr->acc, 6);
    memcpy(&p[10], fr->gyro, 6);
    uint8_t x = 0;
    for (int i = 2; i < 16; i++) {
        x ^= p[i];
    }
    p[16] = x;
    p[17] = 0x0D;
}

static void tel_batch_send(void)
{
    uint8_t pkt[CLOUD_TEL_BATCH_BYTES];

    xSemaphoreTake(s_tel_mtx, portMAX_DELAY);
    int n = s_tel_count;
    if (n == 0) {
        xSemaphoreGive(s_tel_mtx);
        return;
    }
    pkt[0] = 'S';
    pkt[1] = 'W';
    pkt[2] = 0x01;
    pkt[3] = 0x10;
    put_u32(&pkt[4], s_boot_id);
    put_u16(&pkt[8], s_tel_batch_seq);
    pkt[10] = (uint8_t)n;
    pkt[11] = 0x00;

    for (int i = 0; i < n; i++) {
        uint8_t *f = &pkt[12 + 27 * i];
        cloud_tel_frame_t *fr = &s_tel_ring[i];
        put_u32(&f[0], fr->ts_ms);
        f[4] = fr->state;
        put_u32(&f[5], fr->csi_var);
        put_raw18(&f[9], fr);
    }
    s_tel_count = 0;
    s_tel_batch_seq++;
    xSemaphoreGive(s_tel_mtx);

    if (s_have_bridge && s_cloud_sock >= 0) {
        sendto(s_cloud_sock, pkt, (size_t)(12 + 27 * n), 0,
               (struct sockaddr *)&s_bridge_addr, sizeof(s_bridge_addr));
    }
}
#endif

/* ==========================================================================
 * cloud_task：HELLO 接收 / ACK / EVT 重传 / TEL 打包
 * ========================================================================== */

#if !SW_CLOUD_DIRECT
static bool handle_hello(const char *buf, int len, uint32_t now)
{
    /* 格式校验只看前缀与 boot_id 字段，桥 id 与 resume 语义由桥维护。 */
    if (find_substr(buf, len, "\"t\":\"hello\"", 11) == NULL) {
        return false;
    }
    /* resume 进度只在本 boot 匹配时生效（跨 boot 的旧进度一律忽略） */
    const char *p = find_substr(buf, len, "\"boot_id\":", 10);
    bool boot_match = true;
    if (p != NULL) {
        uint32_t hb = (uint32_t)strtoul(p + 10, NULL, 10);
        if (hb != s_boot_id) {
            ESP_LOGW(TAG, "hello boot mismatch: bridge=%u local=%u",
                     (unsigned)hb, (unsigned)s_boot_id);
            boot_match = false;
        }
    }
    if (boot_match) {
        p = find_substr(buf, len, "\"last_evt_seq\":", 15);
        if (p != NULL) {
            uint32_t resumed = (uint32_t)strtoul(p + 15, NULL, 10);
            if (resumed > s_ack_seq) {
                s_ack_seq = resumed;
            }
        }
    }
    s_have_bridge   = true;
    s_hello_last_ms = now;
    return true;
}

static void handle_ack(const char *buf, int len)
{
    if (find_substr(buf, len, "\"t\":\"ack\"", 9) == NULL) {
        return;
    }
    const char *bp = find_substr(buf, len, "\"boot_id\":", 10);
    if (bp != NULL) {
        uint32_t hb = (uint32_t)strtoul(bp + 10, NULL, 10);
        if (hb != s_boot_id) {
            return;
        }
    }
    const char *p = find_substr(buf, len, "\"evt_seq\":", 10);
    if (p != NULL) {
        uint32_t ack = (uint32_t)strtoul(p + 10, NULL, 10);
        if (ack > s_ack_seq) {
            s_ack_seq = ack;
        }
    }
}

static void cloud_task(void *arg)
{
    (void)arg;

    s_cloud_sock = socket(AF_INET, SOCK_DGRAM, IPPROTO_IP);
    if (s_cloud_sock < 0) {
        ESP_LOGE(TAG, "cloud socket create failed");
        vTaskDelete(NULL);
        return;
    }
    struct sockaddr_in bind_addr;
    memset(&bind_addr, 0, sizeof(bind_addr));
    bind_addr.sin_family      = AF_INET;
    bind_addr.sin_port        = htons(CLOUD_UPLINK_PORT);
    bind_addr.sin_addr.s_addr = htonl(INADDR_ANY);
    if (bind(s_cloud_sock, (struct sockaddr *)&bind_addr,
             sizeof(bind_addr)) != 0) {
        ESP_LOGE(TAG, "bind :%d failed", CLOUD_UPLINK_PORT);
        close(s_cloud_sock);
        s_cloud_sock = -1;
        vTaskDelete(NULL);
        return;
    }
    ESP_LOGI(TAG, "cloud uplink listening on :%d (boot_id=%u dev=%s)",
             CLOUD_UPLINK_PORT, (unsigned)s_boot_id, s_device_id);

    uint8_t rxbuf[HELLO_MAX];
    uint32_t last_tel_attempt_ms = 0;
    uint32_t last_status_attempt_ms = 0;

    while (1) {
        uint32_t now = now_ms();

        struct pollfd pfd;
        pfd.fd      = s_cloud_sock;
        pfd.events  = POLLIN;
        pfd.revents = 0;
        int pr = poll(&pfd, 1, 50);
        if (pr > 0 && (pfd.revents & POLLIN) != 0) {
            struct sockaddr_in src;
            socklen_t srclen = sizeof(src);
            int len = (int)recvfrom(s_cloud_sock, rxbuf, sizeof(rxbuf) - 1,
                                    0, (struct sockaddr *)&src, &srclen);
            if (len > 0) {
                rxbuf[len] = '\0';
                if (handle_hello((const char *)rxbuf, len, now)) {
                    s_bridge_addr = src;
                }
                handle_ack((const char *)rxbuf, len);
            }
        }

        if (s_have_bridge && now - s_hello_last_ms > CLOUD_HELLO_TIMEOUT_MS) {
            s_have_bridge = false;
            ESP_LOGW(TAG, "bridge HELLO timeout, stop TEL (EVT keeps buffering)");
        }

        /* EVT：先按 ACK 清队头，未确认的头事件每 500ms 重发一次 */
        evt_drop_acked();
        if (s_have_bridge && s_evt_count > 0 &&
            (s_evt_last_send_ms == 0 ||
             now - s_evt_last_send_ms >= 500)) {
            s_evt_last_send_ms = now;
            evt_try_send_head();
        }

        /* TEL：每 200ms 凑一批（10 帧 x 50Hz = 200ms），桥不在线则丢弃 */
        if (now - last_tel_attempt_ms >= 200) {
            last_tel_attempt_ms = now;
            if (s_have_bridge) {
                tel_batch_send();
            } else {
                xSemaphoreTake(s_tel_mtx, portMAX_DELAY);
                s_tel_dropped += (uint32_t)s_tel_count;
                s_tel_count = 0;
                xSemaphoreGive(s_tel_mtx);
            }
        }

        /* STATUS：桥 HELLO 有效期内每 1s 发送一次 L1 心跳 */
        if (s_have_bridge &&
            (last_status_attempt_ms == 0 ||
             now - last_status_attempt_ms >= 1000)) {
            last_status_attempt_ms = now;
            char json[STATUS_JSON_MAX];
            size_t len = 0;
            if (build_status_json(json, sizeof(json), &len)) {
                send_json(json, len);
            } else {
                ESP_LOGW(TAG, "status json overflow, dropped");
            }
        }
    }
}
#endif /* !SW_CLOUD_DIRECT */

#if SW_CLOUD_DIRECT
static void direct_drop_telemetry_locked(void)
{
    s_telemetry_dropped += (uint32_t)s_point_count * CLOUD_TEL_GROUP;
    s_telemetry_dropped += (uint32_t)s_group_count;
    s_point_count = 0;
    s_group_count = 0;
}

/* 调用方需持有 s_tel_mtx。每 5 帧合成一个 100ms 保峰点。 */
static void direct_accumulate_locked(const cloud_tel_frame_t *fr)
{
    s_group[s_group_count++] = *fr;
    if (s_group_count < CLOUD_TEL_GROUP) {
        return;
    }

    cloud_point_t p = { 0 };
    float sx = 0.0f, sy = 0.0f, sz = 0.0f;
    float peak_acc2 = 0.0f, peak_gyro2 = 0.0f;
    for (int i = 0; i < CLOUD_TEL_GROUP; i++) {
        const cloud_tel_frame_t *f = &s_group[i];
        sx += (float)f->acc[0];
        sy += (float)f->acc[1];
        sz += (float)f->acc[2];
        float a2 = (float)fall_acc_magnitude2(f->acc);
        if (a2 > peak_acc2) peak_acc2 = a2;
        float g2 = (float)f->gyro[0] * f->gyro[0]
                 + (float)f->gyro[1] * f->gyro[1]
                 + (float)f->gyro[2] * f->gyro[2];
        if (g2 > peak_gyro2) peak_gyro2 = g2;
        if (f->csi_var > p.csi_var) p.csi_var = f->csi_var;
        if (f->state > p.state) p.state = f->state;
    }
    p.ts_ms = s_group[0].ts_ms;
    p.acc_g[0] = sx / CLOUD_TEL_GROUP / ACC_LSB_PER_G;
    p.acc_g[1] = sy / CLOUD_TEL_GROUP / ACC_LSB_PER_G;
    p.acc_g[2] = sz / CLOUD_TEL_GROUP / ACC_LSB_PER_G;
    p.acc_peak_g = sqrtf(peak_acc2) / ACC_LSB_PER_G;
    p.gyro_peak_dps = sqrtf(peak_gyro2) / 16.384f;
    if (p.acc_peak_g <= 0.0f) p.acc_peak_g = 0.001f;
    s_group_count = 0;

    if (s_point_count < CLOUD_POINT_MAX) {
        s_points[s_point_count++] = p;
    } else {
        memmove(&s_points[0], &s_points[1],
                sizeof(cloud_point_t) * (CLOUD_POINT_MAX - 1));
        s_points[CLOUD_POINT_MAX - 1] = p;
        s_telemetry_dropped += CLOUD_TEL_GROUP;
    }
}

static bool direct_send_status(void)
{
    char json[STATUS_JSON_MAX + 160];
    size_t len = 0;
    if (!build_status_json(json, sizeof(json), &len)) {
        ESP_LOGW(TAG, "status json overflow");
        return false;
    }
    return http_post_json("/api/v1/ingest/heartbeats", json, len, NULL, 0);
}

static bool direct_send_telemetry(void)
{
    cloud_point_t pts[CLOUD_POINT_MAX];
    int n;
    xSemaphoreTake(s_tel_mtx, portMAX_DELAY);
    n = s_point_count;
    memcpy(pts, s_points, sizeof(cloud_point_t) * (size_t)n);
    s_point_count = 0;
    xSemaphoreGive(s_tel_mtx);
    if (n == 0) {
        return true;
    }

    char occurred[40];
    iso_from_mono(pts[0].ts_ms, occurred, sizeof(occurred));
    char json[2048];
    int used = snprintf(json, sizeof(json),
        "{\"v\":1,\"kind\":\"telemetry\",\"device_id\":\"%s\",\"boot_id\":%u,"
        "\"source\":\"live\",\"device_ts_ms\":%u,\"occurred_at\":\"%s\","
        "\"time_quality\":\"anchored\",\"body\":{\"dt_ms\":100,\"points\":[",
        s_device_id, (unsigned)s_boot_id, (unsigned)pts[0].ts_ms, occurred);
    if (used < 0 || used >= (int)sizeof(json)) {
        s_telemetry_dropped += (uint32_t)n * CLOUD_TEL_GROUP;
        return false;
    }
    for (int i = 0; i < n; i++) {
        uint32_t off = pts[i].ts_ms >= pts[0].ts_ms
                           ? pts[i].ts_ms - pts[0].ts_ms : 0u;
        int m = snprintf(json + used, sizeof(json) - (size_t)used,
            "%s{\"offset_ms\":%u,\"acc_g\":[%.4f,%.4f,%.4f],"
            "\"acc_peak_g\":%.4f,\"gyro_peak_dps\":%.3f,"
            "\"csi_var\":%u,\"state\":%u}",
            i == 0 ? "" : ",", (unsigned)off,
            pts[i].acc_g[0], pts[i].acc_g[1], pts[i].acc_g[2],
            pts[i].acc_peak_g, pts[i].gyro_peak_dps,
            (unsigned)pts[i].csi_var, (unsigned)pts[i].state);
        if (m < 0 || used + m >= (int)sizeof(json)) {
            s_telemetry_dropped += (uint32_t)(n - i) * CLOUD_TEL_GROUP;
            return false;
        }
        used += m;
    }
    int tail = snprintf(json + used, sizeof(json) - (size_t)used, "]}}");
    if (tail < 0 || used + tail >= (int)sizeof(json)) {
        s_telemetry_dropped += (uint32_t)n * CLOUD_TEL_GROUP;
        return false;
    }
    used += tail;
    bool ok = http_post_json("/api/v1/ingest/telemetry", json, (size_t)used,
                             NULL, 0);
    if (!ok) {
        s_telemetry_dropped += (uint32_t)n * CLOUD_TEL_GROUP;
    }
    return ok;
}

static int clip_nearest_index(const cloud_tel_frame_t *frames, int count,
                              uint32_t ts_ms)
{
    int best = 0;
    uint32_t best_delta = 0xFFFFFFFFu;
    for (int i = 0; i < count; i++) {
        uint32_t delta = frames[i].ts_ms > ts_ms
                             ? frames[i].ts_ms - ts_ms
                             : ts_ms - frames[i].ts_ms;
        if (delta < best_delta) {
            best_delta = delta;
            best = i;
        }
    }
    return best;
}

static void clip_clear(void)
{
    free(s_clip_json);
    s_clip_json = NULL;
    s_clip_json_len = 0;
    s_clip_attempts = 0;
    s_clip_last_try_ms = 0;
    free(s_clip_frames);
    s_clip_frames = NULL;
    s_clip_frame_count = 0;
    s_clip_impact_idx = 0;
    s_clip_confirm_idx = 0;
    s_clip_frozen = false;
    s_clip_pending = false;
}

static bool clip_freeze(void)
{
    if (s_clip_frozen) {
        return true;
    }
    cloud_tel_frame_t *all = malloc(sizeof(cloud_tel_frame_t) * CLIP_RING_CAP);
    if (all == NULL) {
        ESP_LOGW(TAG, "CLIP freeze: no memory");
        return false;
    }

    int count;
    xSemaphoreTake(s_tel_mtx, portMAX_DELAY);
    count = s_clip_count;
    int start = (s_clip_head - count + CLIP_RING_CAP) % CLIP_RING_CAP;
    for (int i = 0; i < count; i++) {
        all[i] = s_clip_ring[(start + i) % CLIP_RING_CAP];
    }
    xSemaphoreGive(s_tel_mtx);

    if (count < 10) {
        free(all);
        ESP_LOGW(TAG, "CLIP freeze: only %d frames", count);
        return false;
    }

    int impact = clip_nearest_index(all, count, s_clip_impact_ms);
    int confirm = clip_nearest_index(all, count, s_clip_confirm_ms);
    if (confirm < impact) {
        confirm = impact;
    }
    int pre = (int)(CLIP_PRE_MS * 50u / 1000u);
    int post = (int)(CLIP_POST_MS * 50u / 1000u);
    int lo = impact - pre;
    int hi = confirm + post;
    if (lo < 0) lo = 0;
    if (hi > count) hi = count;
    if (hi - lo < 10) {
        free(all);
        ESP_LOGW(TAG, "CLIP freeze: window too short");
        return false;
    }
    ESP_LOGI(TAG, "CLIP freeze count=%d impact=%d confirm=%d lo=%d hi=%d "
                  "ts0=%u tsN=%u impact_ms=%u confirm_ms=%u",
             count, impact, confirm, lo, hi, (unsigned)all[0].ts_ms,
             (unsigned)all[count - 1].ts_ms, (unsigned)s_clip_impact_ms,
             (unsigned)s_clip_confirm_ms);
    int rows = hi - lo;
    cloud_tel_frame_t *window = malloc(sizeof(cloud_tel_frame_t) * (size_t)rows);
    if (window == NULL) {
        free(all);
        ESP_LOGW(TAG, "CLIP freeze: no memory for window");
        return false;
    }
    memcpy(window, &all[lo], sizeof(cloud_tel_frame_t) * (size_t)rows);
    free(all);

    s_clip_frames = window;
    s_clip_frame_count = rows;
    s_clip_impact_idx = impact - lo;
    s_clip_confirm_idx = confirm - lo;
    s_clip_frozen = true;
    ESP_LOGI(TAG, "CLIP frozen %d rows", rows);
    return true;
}

static bool clip_prepare(void)
{
    if (!s_clip_frozen || s_clip_frames == NULL || s_clip_frame_count < 10) {
        return false;
    }
    const cloud_tel_frame_t *frames = s_clip_frames;
    int count = s_clip_frame_count;
    int impact = s_clip_impact_idx;
    int confirm = s_clip_confirm_idx;

    ESP_LOGI(TAG, "CLIP prepare rows=%d free_heap=%u", count,
             (unsigned)esp_get_free_heap_size());
    char *json = malloc(CLIP_JSON_MAX);
    if (json == NULL) {
        ESP_LOGW(TAG, "CLIP prepare: no memory for json");
        return false;
    }

    char occurred[40];
    iso_from_mono(frames[0].ts_ms, occurred, sizeof(occurred));
    int used = snprintf(json, CLIP_JSON_MAX,
        "{\"v\":1,\"kind\":\"clip\",\"device_id\":\"%s\",\"boot_id\":%u,"
        "\"source\":\"live\",\"device_ts_ms\":%u,\"occurred_at\":\"%s\","
        "\"time_quality\":\"anchored\",\"body\":{\"event_id\":\"%s\","
        "\"rate_hz\":50,\"scale\":{\"acc_lsb_per_g\":%.1f,"
        "\"gyro_lsb_per_dps\":%.3f},\"impact_index\":%d,\"confirm_index\":%d,"
        "\"columns\":[\"Timestamp_ms\",\"Seq\",\"AccX\",\"AccY\",\"AccZ\","
        "\"GyroX\",\"GyroY\",\"GyroZ\",\"CSI_Variance\",\"State\"],\"rows\":[",
        s_device_id, (unsigned)s_boot_id, (unsigned)frames[0].ts_ms, occurred,
        s_clip_event_id, (double)ACC_LSB_PER_G, 16.384, impact, confirm);
    if (used < 0 || used >= CLIP_JSON_MAX) {
        free(json);
        return false;
    }

    for (int i = 0; i < count; i++) {
        const cloud_tel_frame_t *f = &frames[i];
        int n = snprintf(json + used, CLIP_JSON_MAX - (size_t)used,
            "%s[%u,%u,%d,%d,%d,%d,%d,%d,%u,%u]",
            i == 0 ? "" : ",", (unsigned)f->ts_ms, (unsigned)f->seq,
            (int)f->acc[0], (int)f->acc[1], (int)f->acc[2],
            (int)f->gyro[0], (int)f->gyro[1], (int)f->gyro[2],
            (unsigned)f->csi_var, (unsigned)f->state);
        if (n < 0 || used + n >= CLIP_JSON_MAX) {
            free(json);
            ESP_LOGW(TAG, "CLIP prepare: json overflow");
            return false;
        }
        used += n;
    }
    int tail = snprintf(json + used, CLIP_JSON_MAX - (size_t)used, "]}}");
    if (tail < 0 || used + tail >= CLIP_JSON_MAX) {
        free(json);
        return false;
    }
    used += tail;

    s_clip_json = json;
    s_clip_json_len = (size_t)used;
    s_clip_attempts = 0;
    s_clip_last_try_ms = 0;
    ESP_LOGI(TAG, "CLIP prepared %d rows, %u B", count, (unsigned)used);
    return true;
}

static void clip_try_send(void)
{
    if (s_clip_json == NULL && !clip_prepare()) {
        clip_clear();
        return;
    }
    s_clip_last_try_ms = now_ms();
    char resp[CLOUD_HTTP_RESP_MAX];
    bool ok = http_post_json_ex("/api/v1/ingest/clips", s_clip_json,
                                s_clip_json_len, resp, sizeof(resp),
                                CLIP_HTTP_TIMEOUT_MS);
    if (ok) {
        ESP_LOGI(TAG, "CLIP accepted %s", s_clip_event_id);
        clip_clear();
        return;
    }
    s_clip_attempts++;
    if (s_clip_attempts >= 3) {
        ESP_LOGW(TAG, "CLIP dropped after %d attempts", s_clip_attempts);
        clip_clear();
    }
}

static void cloud_task_direct(void *arg)
{
    (void)arg;
    ESP_LOGI(TAG, "direct cloud uplink: %s dev=%s", SW_CLOUD_BASE_URL,
             s_device_id);
    uint32_t last_status_ms = 0;
    uint32_t last_tel_ms = 0;
    uint32_t last_evt_ms = 0;
    bool was_ready = false;

    while (1) {
        uint32_t now = now_ms();
        bool ready = s_net_connected && s_time_synced;
        s_have_bridge = ready;

        if (ready != was_ready) {
            ESP_LOGI(TAG, "cloud link %s (wifi=%d ntp=%d rssi=%d)",
                     ready ? "UP" : "DOWN", (int)s_net_connected,
                     (int)s_time_synced, s_sta_rssi_dbm);
            was_ready = ready;
        }
        if (!ready) {
            xSemaphoreTake(s_tel_mtx, portMAX_DELAY);
            direct_drop_telemetry_locked();
            xSemaphoreGive(s_tel_mtx);
            if (s_clip_pending && !s_clip_frozen) {
                uint32_t clip_now = now_ms();
                if (clip_now > s_clip_trigger_ms &&
                    clip_now - s_clip_trigger_ms >= CLIP_POST_MS) {
                    clip_freeze();
                }
            }
            vTaskDelay(pdMS_TO_TICKS(200));
            continue;
        }
        evt_drop_acked();
        if (s_evt_count > 0 &&
            (last_evt_ms == 0 || now - last_evt_ms >= 500)) {
            last_evt_ms = now;
            evt_try_send_head();
        }

        if (last_status_ms == 0 || now - last_status_ms >= 1000) {
            last_status_ms = now;
            direct_send_status();
        }

        if (s_point_count > 0 &&
            (last_tel_ms == 0 || now - last_tel_ms >= 1000 ||
             s_point_count >= CLOUD_POINT_MAX)) {
            last_tel_ms = now;
            direct_send_telemetry();
        }

        if (s_clip_pending) {
            __sync_synchronize();
            uint32_t clip_now = now_ms();
            uint32_t age = clip_now > s_clip_trigger_ms
                               ? clip_now - s_clip_trigger_ms : 0;
            if (age > CLIP_TOTAL_TIMEOUT_MS) {
                ESP_LOGW(TAG, "CLIP timeout age=%u now=%u trigger=%u, dropped",
                         (unsigned)age, (unsigned)clip_now,
                         (unsigned)s_clip_trigger_ms);
                clip_clear();
            } else {
                if (!s_clip_frozen && age >= CLIP_POST_MS) {
                    clip_freeze();
                }
                if (s_clip_frozen &&
                    (int32_t)(s_ack_seq - s_clip_evt_seq) >= 0 &&
                    (s_clip_json == NULL || s_clip_last_try_ms == 0 ||
                     clip_now - s_clip_last_try_ms >= CLIP_RETRY_MS)) {
                    clip_try_send();
                }
            }
        }
        vTaskDelay(pdMS_TO_TICKS(50));
    }
}
#endif /* SW_CLOUD_DIRECT */

/* ==========================================================================
 * 公开接口
 * ========================================================================== */

esp_err_t cloud_uplink_start(void)
{
    if (s_evt_mtx != NULL) {
        return ESP_ERR_INVALID_STATE;
    }
    nvs_boot_id_load();
    device_id_from_mac();

    s_evt_mtx = xSemaphoreCreateMutex();
    s_tel_mtx = xSemaphoreCreateMutex();
    s_status_mtx = xSemaphoreCreateMutex();
    if (s_evt_mtx == NULL || s_tel_mtx == NULL || s_status_mtx == NULL) {
        if (s_evt_mtx != NULL) vSemaphoreDelete(s_evt_mtx);
        if (s_tel_mtx != NULL) vSemaphoreDelete(s_tel_mtx);
        if (s_status_mtx != NULL) vSemaphoreDelete(s_status_mtx);
        s_evt_mtx = NULL;
        s_tel_mtx = NULL;
        s_status_mtx = NULL;
        return ESP_ERR_NO_MEM;
    }

    cloud_evt_item_t boot = { 0 };
    boot.type   = CLOUD_EVT_DEVICE_BOOT;
    boot.now_ms = now_ms();
    boot.evt_seq = ++s_evt_seq;
    xSemaphoreTake(s_evt_mtx, portMAX_DELAY);
    s_evt_ring[0] = boot;
    s_evt_head  = 0;
    s_evt_count = 1;
    xSemaphoreGive(s_evt_mtx);

#if SW_CLOUD_DIRECT
    if (xTaskCreate(cloud_task_direct, "cloud_up", 8192, NULL, 3, NULL) != pdPASS) {
#else
    if (xTaskCreate(cloud_task, "cloud_up", 6144, NULL, 3, NULL) != pdPASS) {
#endif
        return ESP_ERR_NO_MEM;
    }
    return ESP_OK;
}

void cloud_uplink_push_event(cloud_evt_type_t type, const fall_detector_t *det,
                             uint32_t event_ms, uint16_t seq, bool alarm_locked)
{
    cloud_evt_item_t e;
    if (s_evt_mtx == NULL) {
        return;       /* cloud_uplink_start 未成功：上云禁用，主链路照常 */
    }
    memset(&e, 0, sizeof(e));
    e.type            = type;
    e.evt_seq         = ++s_evt_seq;
    e.seq             = seq;
    e.now_ms          = event_ms;
    e.impact_time_ms  = det ? det->impact_time_ms : 0;
    e.confirm_time_ms = det ? det->confirm_time_ms : 0;
    e.alarm_locked    = alarm_locked;
    e.last_mag2       = det ? det->last_mag2 : 0;
    e.impact_mag_x100 = mag_x100_from_mag2(det ? det->last_mag2 : 0);
    e.csi_var         = 0;

    if (type == CLOUD_EVT_FALL_SUSPECTED) {
        s_impact_tracking  = true;
        s_impact_peak_mag2 = det ? det->last_mag2 : 0;
        e.impact_mag_x100 = mag_x100_from_mag2(s_impact_peak_mag2);
    } else if (type == CLOUD_EVT_FALL_CONFIRMED ||
               type == CLOUD_EVT_FALL_CANCELLED) {
        /* peak 取 PENDING 窗口峰值（与 device-bridge events.py 口径一致） */
        e.impact_mag_x100 = mag_x100_from_mag2(s_impact_peak_mag2);
        s_impact_tracking = false;
    }
    if (type == CLOUD_EVT_FALL_CONFIRMED) {
        s_confirm_start_ms = event_ms;
        snprintf(s_last_confirmed_event_id, sizeof(s_last_confirmed_event_id),
                 "%s:%u:%u", s_device_id, (unsigned)s_boot_id, (unsigned)e.evt_seq);
        if (!s_clip_pending) {
            s_clip_evt_seq    = e.evt_seq;
            s_clip_impact_ms  = e.impact_time_ms;
            s_clip_confirm_ms = e.confirm_time_ms ? e.confirm_time_ms : event_ms;
            s_clip_trigger_ms = event_ms;
            snprintf(s_clip_event_id, sizeof(s_clip_event_id), "%s",
                     s_last_confirmed_event_id);
            ESP_LOGI(TAG, "CLIP armed evt=%u impact=%u confirm=%u trigger=%u",
                     (unsigned)s_clip_evt_seq, (unsigned)s_clip_impact_ms,
                     (unsigned)s_clip_confirm_ms, (unsigned)s_clip_trigger_ms);
            __sync_synchronize();
            s_clip_pending = true;
        } else {
            ESP_LOGW(TAG, "clip busy, skip event #%u", (unsigned)e.evt_seq);
        }
    }
    if (type == CLOUD_EVT_LINK_LOST) {
        s_link_lost_ms = event_ms;
        e.outage_ms = 3000u;
    } else if (type == CLOUD_EVT_LINK_RESTORED) {
        e.outage_ms = (s_link_lost_ms != 0 && event_ms > s_link_lost_ms)
                          ? event_ms - s_link_lost_ms
                          : 3000u;
        s_link_lost_ms = 0;
    }

    xSemaphoreTake(s_evt_mtx, portMAX_DELAY);
    if (s_evt_count < CLOUD_EVT_RING_CAPACITY) {
        int slot = (s_evt_head + s_evt_count) % CLOUD_EVT_RING_CAPACITY;
        s_evt_ring[slot] = e;
        s_evt_count++;
    } else {
        /* 覆盖最旧未确认事件（32 条环形缓冲，契约 §3.2 行为） */
        s_evt_head = (s_evt_head + 1) % CLOUD_EVT_RING_CAPACITY;
        int slot = (s_evt_head + CLOUD_EVT_RING_CAPACITY - 1) %
                   CLOUD_EVT_RING_CAPACITY;
        s_evt_ring[slot] = e;
        ESP_LOGW(TAG, "evt ring full, oldest overwritten");
    }
    xSemaphoreGive(s_evt_mtx);
}

void cloud_uplink_set_status(const cloud_status_snapshot_t *status)
{
    if (status == NULL || s_status_mtx == NULL) {
        return;
    }
    xSemaphoreTake(s_status_mtx, portMAX_DELAY);
    s_status_snapshot = *status;
    xSemaphoreGive(s_status_mtx);
}

void cloud_uplink_push_tel(const cloud_tel_frame_t *frame)
{
    if (frame == NULL || s_tel_mtx == NULL) {
        return;
    }
    if (s_impact_tracking) {
        uint32_t m2 = fall_acc_magnitude2(frame->acc);
        if (m2 > s_impact_peak_mag2) {
            s_impact_peak_mag2 = m2;
        }
    }
    xSemaphoreTake(s_tel_mtx, portMAX_DELAY);
#if SW_CLOUD_DIRECT
    s_clip_ring[s_clip_head] = *frame;
    s_clip_head = (s_clip_head + 1) % CLIP_RING_CAP;
    if (s_clip_count < CLIP_RING_CAP) {
        s_clip_count++;
    }
    direct_accumulate_locked(frame);
#else
    if (s_tel_count < CLOUD_TEL_FRAMES_PER_BATCH) {
        s_tel_ring[s_tel_count++] = *frame;
    } else {
        /* 200ms 批已满而下一帧又到（理论不应发生）：丢最旧，保最新 */
        memmove(&s_tel_ring[0], &s_tel_ring[1],
                sizeof(cloud_tel_frame_t) * (CLOUD_TEL_FRAMES_PER_BATCH - 1));
        s_tel_ring[CLOUD_TEL_FRAMES_PER_BATCH - 1] = *frame;
        s_tel_dropped++;
    }
#endif
    xSemaphoreGive(s_tel_mtx);
}

bool cloud_uplink_bridge_online(void)
{
    return s_have_bridge;
}

void cloud_uplink_set_network(bool connected, int rssi_dbm)
{
    s_net_connected = connected;
    s_sta_rssi_dbm = rssi_dbm;
    if (!connected) {
        s_have_bridge = false;
    }
}

void cloud_uplink_set_time_synced(bool synced)
{
    s_time_synced = synced;
}

uint32_t cloud_uplink_pending_events(void)
{
    xSemaphoreTake(s_evt_mtx, portMAX_DELAY);
    uint32_t n = (uint32_t)s_evt_count;
    xSemaphoreGive(s_evt_mtx);
    return n;
}

uint32_t cloud_uplink_tel_dropped(void)
{
    xSemaphoreTake(s_tel_mtx, portMAX_DELAY);
    uint32_t n = s_tel_dropped;
#if SW_CLOUD_DIRECT
    n += s_telemetry_dropped;
#endif
    xSemaphoreGive(s_tel_mtx);
    return n;
}
