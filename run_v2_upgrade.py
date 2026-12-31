from __future__ import annotations

import json
import sys
from dataclasses import asdict, replace
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from fjsp_opt.aps_constraints import with_material_release, with_shift_breaks
from fjsp_opt.data import build_scenario
from fjsp_opt.dynamic import add_machine_breakdown, insert_jobs, schedule_stability
from fjsp_opt.greedy_aps import greedy_aps_schedule
from fjsp_opt.metrics import calculate_metrics, operation_records
from fjsp_opt.optimizer import optimize_schedule
from fjsp_opt.order_adapter import orders_to_scenario
from fjsp_opt.scheduler import dispatch_schedule


def metric_row(scenario, schedule, scenario_name: str, strategy: str) -> dict:
    metrics = calculate_metrics(scenario, schedule)
    row = {"scenario": scenario_name, "strategy": strategy, **asdict(metrics)}
    return row


def main() -> None:
    output = ROOT / "outputs_v2"
    output.mkdir(exist_ok=True)

    scenario = build_scenario(seed=2026, job_count=12)
    edd = dispatch_schedule(scenario, rule="EDD")
    greedy = greedy_aps_schedule(scenario)
    hybrid = optimize_schedule(
        scenario,
        seed=2026,
        iterations=3000,
        restarts=3,
        local_search_rounds=1,
    )

    rows = [
        metric_row(scenario, edd, "main", "EDD"),
        metric_row(scenario, greedy, "main", "Greedy-APS"),
        metric_row(scenario, hybrid, "main", "Hybrid-SA-v2"),
    ]
    pd.DataFrame(rows).to_csv(output / "main_scenario_metrics.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame(operation_records(scenario, hybrid)).to_csv(
        output / "main_hybrid_schedule.csv", index=False, encoding="utf-8-sig"
    )

    constraint_rows = []
    shift_scenario = with_shift_breaks(scenario)
    shift_edd = dispatch_schedule(shift_scenario, rule="EDD")
    shift_greedy = greedy_aps_schedule(shift_scenario)
    constraint_rows.extend(
        [
            metric_row(shift_scenario, shift_edd, "shift_breaks", "EDD"),
            metric_row(shift_scenario, shift_greedy, "shift_breaks", "Greedy-APS"),
        ]
    )

    material_release = {"J01": 120.0, "J04": 180.0, "J07": 90.0, "J10": 150.0}
    material_scenario = with_material_release(scenario, material_release)
    material_greedy = greedy_aps_schedule(material_scenario, material_release=material_release)
    constraint_rows.append(
        metric_row(material_scenario, material_greedy, "material_release", "Greedy-APS")
    )
    pd.DataFrame(constraint_rows).to_csv(
        output / "aps_constraint_metrics.csv", index=False, encoding="utf-8-sig"
    )

    dynamic_rows = []
    breakdown_scenario = add_machine_breakdown(scenario, "M02", start_min=250.0, duration_min=120.0)
    breakdown_edd = dispatch_schedule(breakdown_scenario, rule="EDD")
    breakdown_stability = schedule_stability(edd, breakdown_edd)
    dynamic_rows.append(
        {
            "event": "machine_breakdown_M02_250_370",
            "strategy": "full_regeneration_EDD",
            **calculate_metrics(breakdown_scenario, breakdown_edd).__dict__,
            **breakdown_stability,
        }
    )

    rush_source = build_scenario(seed=99, job_count=4).jobs[0]
    rush_job = replace(
        rush_source,
        job_id="RUSH-01",
        release_time=300.0,
        due_date=720.0,
        operations=tuple(
            replace(
                op,
                job_id="RUSH-01",
                operation_id=f"RUSH-01-O{op.sequence:02d}",
            )
            for op in rush_source.operations
        ),
    )
    rush_scenario = insert_jobs(breakdown_scenario, [rush_job])
    rush_schedule = dispatch_schedule(rush_scenario, rule="EDD")
    rush_stability = schedule_stability(breakdown_edd, rush_schedule)
    dynamic_rows.append(
        {
            "event": "breakdown_plus_rush_order",
            "strategy": "full_regeneration_EDD",
            **calculate_metrics(rush_scenario, rush_schedule).__dict__,
            **rush_stability,
        }
    )
    pd.DataFrame(dynamic_rows).to_csv(
        output / "dynamic_reschedule_metrics.csv", index=False, encoding="utf-8-sig"
    )
    pd.DataFrame(operation_records(rush_scenario, rush_schedule)).to_csv(
        output / "dynamic_reschedule.csv", index=False, encoding="utf-8-sig"
    )

    integrated_path = ROOT / "data" / "integrated_production_orders.csv"
    integrated_summary: dict[str, object] = {"enabled": False}
    if integrated_path.exists():
        orders = pd.read_csv(integrated_path)
        aps_scenario, mapping, _ = orders_to_scenario(orders)
        aps_edd = dispatch_schedule(aps_scenario, rule="EDD")
        aps_greedy = greedy_aps_schedule(aps_scenario)
        integrated_rows = [
            metric_row(aps_scenario, aps_edd, "integrated_pmc_orders", "EDD"),
            metric_row(aps_scenario, aps_greedy, "integrated_pmc_orders", "Greedy-APS"),
        ]
        pd.DataFrame(integrated_rows).to_csv(
            output / "integrated_order_metrics.csv", index=False, encoding="utf-8-sig"
        )
        records = pd.DataFrame(operation_records(aps_scenario, aps_greedy))
        records["source_order_id"] = records["job_id"].map(mapping)
        records.to_csv(output / "integrated_aps_schedule.csv", index=False, encoding="utf-8-sig")
        integrated_summary = {
            "enabled": True,
            "orders": int(len(aps_scenario.jobs)),
            "job_to_order": mapping,
        }

    summary = {
        "version": "2.0.0",
        "data_nature": "self-built FJSP scenario; Brandimarte public benchmark is run separately",
        "normal_budget": {"iterations": 3000, "restarts": 3, "local_search_rounds": 1},
        "material_release_min": material_release,
        "shift_breaks_min": [[120, 135], [360, 375]],
        "dynamic_events": ["M02 breakdown 250-370", "rush order RUSH-01 at 300"],
        "integrated_pmc_orders": integrated_summary,
        "public_benchmark_command": "python run_public_fjsp_benchmark.py --iterations 3000 --restarts 3",
    }
    (output / "v2_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("FJSP/APS v2 outputs written to", output)
    print(pd.DataFrame(rows)[["strategy", "makespan", "total_tardiness", "objective"]])


if __name__ == "__main__":
    main()
