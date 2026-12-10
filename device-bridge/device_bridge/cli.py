"""sw-bridge 命令行入口。"""

from __future__ import annotations

import argparse
import json
import sys
import time

from device_bridge.replay_engine import ReplayEngine


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="sw-bridge", description="SilverWatch device bridge")
    subparsers = parser.add_subparsers(dest="command", required=True)

    replay_parser = subparsers.add_parser("replay", help="把 CSV 重放进云端 Ingest")
    replay_parser.add_argument("csv", help="输入 CSV 文件")
    replay_parser.add_argument("--url", required=True, help="云端 base URL，例如 http://localhost:8000")
    replay_parser.add_argument("--token", required=True, help="设备 Bearer Token")
    replay_parser.add_argument("--device-id", default="bs-replay01")
    replay_parser.add_argument("--boot-id", type=int, default=None)
    replay_parser.add_argument("--speed", type=float, default=1.0)
    replay_parser.add_argument("--source", choices=["replay", "sd_recovery"], default="replay")
    replay_parser.add_argument("--simulate-outage", action="store_true")
    replay_parser.add_argument("--outbox-db", default="bridge_outbox.db")

    scenarios_parser = subparsers.add_parser("scenarios", help="列出本地可重放场景")
    scenarios_parser.add_argument("--dir", default="../firmware/base_station/tools/offline_test/data")

    live_parser = subparsers.add_parser("live", help="接收基站实时上行并转发云端 Ingest")
    live_parser.add_argument("--url", required=True, help="云端 base URL，例如 http://localhost:8000")
    live_parser.add_argument("--token", required=True, help="设备 Bearer Token")
    live_parser.add_argument("--station-ip", default="192.168.4.1")
    live_parser.add_argument("--station-port", type=int, default=8890)
    live_parser.add_argument("--bridge-id", default="gw-local")
    live_parser.add_argument("--outbox-db", default="bridge_outbox.db")

    args = parser.parse_args(argv)

    if args.command == "scenarios":
        for name in ReplayEngine.list_scenarios(args.dir):
            print(name)
        return 0

    if args.command == "live":
        from device_bridge.ingest_client import HttpSink
        from device_bridge.live_engine import LiveBridge

        sink = HttpSink(args.url, args.token)
        bridge = LiveBridge(
            sink,
            station_address=(args.station_ip, args.station_port),
            bridge_id=args.bridge_id,
            outbox_path=args.outbox_db,
        )
        try:
            while True:
                try:
                    bridge.run(stop=lambda: False, max_duration_s=1.0)
                    if bridge.device_id is not None:
                        print(json.dumps({
                            "device_id": bridge.device_id,
                            "boot_id": bridge.boot_id,
                            "outbox_pending": bridge.stats.outbox_pending,
                        }, ensure_ascii=False), flush=True)
                except Exception as exc:  # noqa: BLE001 —— 单轮异常不终止常驻桥
                    print(json.dumps(
                        {"error": str(exc), "outbox_pending": bridge.outbox.pending_count()},
                        ensure_ascii=False,
                    ), flush=True)
                    time.sleep(1)
        except KeyboardInterrupt:
            print(json.dumps({
                "device_id": bridge.device_id,
                "boot_id": bridge.boot_id,
                "events_acked": bridge.stats.events_acked,
                "outbox_pending": bridge.outbox.pending_count(),
            }, ensure_ascii=False))
        finally:
            bridge.close()
            sink.close()
        return 0

    engine = ReplayEngine(args.csv, device_id=args.device_id, boot_id=args.boot_id)
    if args.simulate_outage:
        from device_bridge.outbox import Outbox
        outbox = Outbox(args.outbox_db)
        result = engine.run(None, speed=args.speed, simulate_outage=True,
                            source=args.source, outbox=outbox)
        print(json.dumps({
            "scenario": result.scenario_id,
            "outbox_pending": result.outbox_pending,
            "events": result.event_count,
            "clip": result.clip_count,
        }, ensure_ascii=False))
        outbox.close()
        return 0

    from device_bridge.ingest_client import HttpSink
    sink = HttpSink(args.url, args.token)
    result = engine.run(sink, speed=args.speed, simulate_outage=False, source=args.source)
    print(json.dumps({
        "scenario": result.scenario_id,
        "events": result.event_count,
        "telemetry_batches": result.telemetry_batches,
        "clip": result.clip_count,
    }, ensure_ascii=False))
    sink.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
