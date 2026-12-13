"""养老照护业务价值（降本/提效）参数化测算模型。

用法（在 backend/ 目录下）：
  python -m eval.value_model --beds 120 --hourly-wage 45
"""
from __future__ import annotations

import argparse
import json


def compute_business_value(
    *,
    beds: int = 120,
    monthly_events_per_100_beds: float = 42.0,
    false_or_self_getup_ratio: float = 0.45,
    hourly_wage_cny: float = 45.0,
    manual_triage_min_before: float = 18.0,
    manual_triage_min_after: float = 4.5,
    monthly_unnecessary_dispatch_avoided: int = 14,
    dispatch_cost_cny: float = 85.0,
) -> dict:
    monthly_events = beds / 100.0 * monthly_events_per_100_beds
    saved_min_per_event = max(0.0, manual_triage_min_before - manual_triage_min_after)
    monthly_triage_hours_saved = round(monthly_events * saved_min_per_event / 60.0, 1)

    # 每周每床位传统人工巡检/周报文书约 12 分钟，AI 周报+交接班草稿压缩至 3 分钟
    monthly_doc_hours_saved = round(beds * 4.33 * (12.0 - 3.0) / 60.0, 1)
    total_hours_saved_month = round(monthly_triage_hours_saved + monthly_doc_hours_saved, 1)
    labor_savings_month_cny = round(total_hours_saved_month * hourly_wage_cny, 2)

    dispatch_savings_month_cny = round(
        max(monthly_unnecessary_dispatch_avoided, monthly_events * false_or_self_getup_ratio * 0.65)
        * dispatch_cost_cny,
        2,
    )
    annual_total_savings_cny = round((labor_savings_month_cny + dispatch_savings_month_cny) * 12.0, 2)

    return {
        "assumptions": {
            "beds": beds,
            "monthly_events": round(monthly_events, 1),
            "hourly_wage_cny": hourly_wage_cny,
            "manual_triage_min_before": manual_triage_min_before,
            "manual_triage_min_after": manual_triage_min_after,
            "dispatch_cost_cny": dispatch_cost_cny,
        },
        "monthly_efficiency": {
            "triage_hours_saved": monthly_triage_hours_saved,
            "documentation_hours_saved": monthly_doc_hours_saved,
            "total_caregiver_hours_saved": total_hours_saved_month,
            "labor_cost_saved_cny": labor_savings_month_cny,
            "unnecessary_dispatch_saved_cny": dispatch_savings_month_cny,
        },
        "annual_summary": {
            "total_hours_saved": round(total_hours_saved_month * 12.0, 1),
            "total_cost_saved_cny": annual_total_savings_cny,
            "equivalent_caregiver_fte_released": round(total_hours_saved_month / 160.0, 2),
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="SilverWatch 养老业务价值测算")
    parser.add_argument("--beds", type=int, default=120)
    parser.add_argument("--hourly-wage", type=float, default=45.0)
    args = parser.parse_args()
    print(json.dumps(compute_business_value(beds=args.beds, hourly_wage_cny=args.hourly_wage), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
