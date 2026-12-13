/*
 * cloud_config.h -- 基站直连云端的编译期配置。
 *
 * 真实 WiFi/设备凭据放在 cloud_config.local.h（已 gitignore），
 * 仓库内只保留空默认值，避免密钥入库。
 */

#ifndef CLOUD_CONFIG_H
#define CLOUD_CONFIG_H

#if defined(__has_include)
#  if __has_include("cloud_config.local.h")
#    include "cloud_config.local.h"
#  endif
#endif

/* 1: 基站 APSTA 直连云端 Ingest；0: 保留原 UDP 8890 桥接调试模式。 */
#ifndef SW_CLOUD_DIRECT
#define SW_CLOUD_DIRECT 1
#endif

#ifndef SW_WIFI_SSID
#define SW_WIFI_SSID ""
#endif

#ifndef SW_WIFI_PASSWORD
#define SW_WIFI_PASSWORD ""
#endif

#ifndef SW_WIFI_SSID_BACKUP
#define SW_WIFI_SSID_BACKUP ""
#endif

#ifndef SW_WIFI_PASSWORD_BACKUP
#define SW_WIFI_PASSWORD_BACKUP ""
#endif

#ifndef SW_CLOUD_BASE_URL
#define SW_CLOUD_BASE_URL "https://sw.113527.xyz"
#endif

#ifndef SW_DEVICE_TOKEN
#define SW_DEVICE_TOKEN ""
#endif

#ifndef SW_NTP_SERVER
#define SW_NTP_SERVER "ntp.aliyun.com"
#endif

#endif /* CLOUD_CONFIG_H */
