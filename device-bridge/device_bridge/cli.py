"""sw-bridge 命令行入口。"""

from __future__ import annotations

import argparse
import json
import sys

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

    args = parser.parse_args(argv)

    if args.command == "scenarios":
        for name in ReplayEngine.list_scenarios(args.dir):
            print(name)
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
