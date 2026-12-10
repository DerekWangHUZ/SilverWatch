/*
 * cloud_uplink.h -- 基站 -> 上云桥 的局域网段上行（UDP 8890）
 *
 * 设计约束（与 sd_log 同策略，见 docs/接口协议规范.md §1.6）：
 *   生产者（udp_pose_task）只做非阻塞入队，绝不在此路径收发网络；
 *   低优先级 cloud_task 负责组包与发送，上云失败不阻塞 50 Hz 判定。
 */

#ifndef CLOUD_UPLINK_H
#define CLOUD_UPLINK_H

#include <stdint.h>
#include <stdbool.h>

#include "esp_err.h"

#include "fall_core.h"

#define CLOUD_UPLINK_PORT          8890
#define CLOUD_EVT_RING_CAPACITY    32
#define CLOUD_TEL_FRAMES_PER_BATCH 10
#define CLOUD_TEL_BATCH_BYTES      (12 + 27 * CLOUD_TEL_FRAMES_PER_BATCH)
#define CLOUD_HELLO_TIMEOUT_MS     6000

typedef enum {
    CLOUD_EVT_FALL_SUSPECTED = 0,
    CLOUD_EVT_FALL_CONFIRMED,
    CLOUD_EVT_FALL_CANCELLED,
    CLOUD_EVT_ALARM_CLEARED,
    CLOUD_EVT_LINK_LOST,
    CLOUD_EVT_LINK_RESTORED,
    CLOUD_EVT_DEVICE_BOOT,
} cloud_evt_type_t;

typedef struct {
    uint32_t ts_ms;
    uint16_t seq;
    int16_t  acc[3];
    int16_t  gyro[3];
    uint32_t csi_var;
    uint8_t  state;
} cloud_tel_frame_t;

typedef struct {
    uint32_t uptime_ms;
    uint8_t  state;
    bool     wearable_link;
    uint32_t frames_ok;
    uint32_t frames_bad;
    uint32_t sd_drop;
    bool     oled_ok;
    bool     sd_ok;
    const char *sd_file;
    const char *csi_mode;
} cloud_status_snapshot_t;

/* 启动：读取 NVS boot_id、创建事件环形缓冲与 cloud_task、绑定 UDP 8890。 */
esp_err_t cloud_uplink_start(void);

/* 生产者接口：只拷贝入环形缓冲，不做任何网络或阻塞操作。 */
void cloud_uplink_push_event(cloud_evt_type_t type, const fall_detector_t *det,
                             uint32_t now_ms, uint16_t seq, bool alarm_locked);
void cloud_uplink_push_tel(const cloud_tel_frame_t *frame);
void cloud_uplink_set_status(const cloud_status_snapshot_t *status);

/* 直连模式：由 WiFi/SNTP 事件维护云端可达状态。 */
void cloud_uplink_set_network(bool connected, int rssi_dbm);
void cloud_uplink_set_time_synced(bool synced);

/* 最近一次 HELLO 的桥地址是否仍在有效期内（统计与调试用）。 */
bool cloud_uplink_bridge_online(void);

/* 当前待确认事件数与 TEL 丢包数。 */
uint32_t cloud_uplink_pending_events(void);
uint32_t cloud_uplink_tel_dropped(void);

#endif /* CLOUD_UPLINK_H */
