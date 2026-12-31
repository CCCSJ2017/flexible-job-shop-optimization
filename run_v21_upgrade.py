from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, replace
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from fjsp_opt.aps_constraints import with_material_release, with_shift_breaks
from fjsp_opt.cp_sat import solve_exact_cp_sat
from fjsp_opt.data import build_micro_scenario, build_scenario
from fjsp_opt.dynamic import (
    add_machine_breakdown,
    insert_jobs,
    replay_fixed_machine_sequences,
    schedule_stability,
)
from fjsp_opt.greedy_aps import greedy_aps_schedule, tune_greedy_aps
from fjsp_opt.metrics import calculate_metrics, operation_records
from fjsp_opt.optimizer import optimize_schedule
from fjsp_opt.order_adapter import orders_to_scenario
from fjsp_opt.scheduler import dispatch_schedule


def metric_row(scenario, schedule, scenario_name: str, strategy: str) -> dict:
    metrics = calculate_metrics(scenario, schedule)
    return {"scenario": scenario_name, "strategy": strategy, **asdict(metrics)}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--quick", action="store_true", help="small budget for CI smoke test")
    args = parser.parse_args()

    output = ROOT / "outputs_v2_1"
    output.mkdir(exist_ok=True)

    iterations = 300 if args.quick else 3000
    restarts = 1 if args.quick else 3
    local_rounds = 0 if args.quick else 1
    max_orders = 8 if args.quick else 12

    scenario = build_scenario(seed=2026, job_count=12)
    edd = dispatch_schedule(scenario, rule="EDD")
    greedy = greedy_aps_schedule(scenario)
    tuned, tuned_metrics, tuning_rows = tune_greedy_aps(scenario)
    hybrid = optimize_schedule(
        scenario,
        seed=2026,
        iterations=iterations,
        restarts=restarts,
        local_search_rounds=local_rounds,
    )

    rows = [
        metric_row(scenario, edd, "main", "EDD"),
        metric_row(scenario, greedy, "main", "Greedy-APS"),
        metric_row(scenario, tuned, "main", "Greedy-APS-Tuned"),
        metric_row(scenario, hybrid, "main", "Hybrid-SA-v2.1"),
    ]
    pd.DataFrame(rows).to_csv(output / "main_scenario_metrics.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame(tuning_rows).to_csv(output / "greedy_weight_search.csv", index=False, encoding="utf-8-sig")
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

    right_shift = replay_fixed_machine_sequences(breakdown_scenario, edd)
    right_shift_stability = schedule_stability(edd, right_shift)
    dynamic_rows.append(
        {
            "event": "machine_breakdown_M02_250_370",
            "strategy": "fixed_sequence_right_shift",
            **calculate_metrics(breakdown_scenario, right_shift).__dict__,
            **right_shift_stability,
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

    integrated_summary = {"enabled": False}
    integrated_path = ROOT / "data" / "integrated_production_orders.csv"
    if integrated_path.exists():
        orders = pd.read_csv(integrated_path)
        aps_scenario, mapping, material_map = orders_to_scenario(
            orders,
            max_orders=max_orders,
            quantity_time_scaling=True,
            standard_batch_size=50.0,
        )
        aps_edd = dispatch_schedule(aps_scenario, rule="EDD")
        aps_greedy = greedy_aps_schedule(aps_scenario, material_release=material_map)
        aps_tuned, _, _ = tune_greedy_aps(aps_scenario)
        integrated_rows = [
            metric_row(aps_scenario, aps_edd, "integrated_pmc_orders", "EDD"),
            metric_row(aps_scenario, aps_greedy, "integrated_pmc_orders", "Greedy-APS-Kitting"),
            metric_row(aps_scenario, aps_tuned, "integrated_pmc_orders", "Greedy-APS-Tuned"),
        ]

        delayed_jobs = list(material_map)[:3]
        delayed_release = dict(material_map)
        delayed_release.update({job_id: material_map[job_id] + 120.0 for job_id in delayed_jobs})
        delayed_scenario = with_material_release(aps_scenario, delayed_release)
        delayed_schedule = greedy_aps_schedule(delayed_scenario, material_release=delayed_release)
        integrated_rows.append(
            metric_row(
                delayed_scenario,
                delayed_schedule,
                "integrated_kitting_delay_120min",
                "Greedy-APS-Kitting",
            )
        )
        pd.DataFrame(integrated_rows).to_csv(
            output / "integrated_order_metrics.csv", index=False, encoding="utf-8-sig"
        )
        records = pd.DataFrame(operation_records(aps_scenario, aps_greedy))
        records["source_order_id"] = records["job_id"].map(mapping)
        records.to_csv(output / "integrated_aps_schedule.csv", index=False, encoding="utf-8-sig")
        integrated_summary = {
            "enabled": True,
            "orders": int(len(aps_scenario.jobs)),
            "quantity_time_scaling": True,
            "standard_batch_size": 50.0,
            "kitting_delay_jobs": delayed_jobs,
            "job_to_order": mapping,
        }

    exact_rows = []
    exact_status = "not_run"
    try:
        micro = build_micro_scenario(seed=2026)
        zero_setup = {key: 0.0 for key in micro.setup_times}
        clean_machines = tuple(
            replace(machine, maintenance_windows=()) for machine in micro.machines
        )
        exact_scenario = replace(micro, setup_times=zero_setup, machines=clean_machines)
        cp_schedule = solve_exact_cp_sat(
            exact_scenario,
            time_limit_seconds=2 if args.quick else 8,
        )
        cp_metrics = calculate_metrics(exact_scenario, cp_schedule)
        micro_edd = dispatch_schedule(exact_scenario, rule="EDD")
        micro_greedy = greedy_aps_schedule(exact_scenario)
        micro_hybrid = optimize_schedule(
            exact_scenario,
            seed=2026,
            iterations=iterations,
            restarts=restarts,
            local_search_rounds=local_rounds,
        )
        for strategy, schedule in (
            ("CP-SAT", cp_schedule),
            ("EDD", micro_edd),
            ("Greedy-APS", micro_greedy),
            ("Hybrid-SA-v2.1", micro_hybrid),
        ):
            metrics = calculate_metrics(exact_scenario, schedule)
            exact_rows.append(
                {
                    "strategy": strategy,
                    "makespan": metrics.makespan,
                    "total_tardiness": metrics.total_tardiness,
                    "objective": metrics.objective,
                    "objective_gap_vs_cpsat": (
                        metrics.objective - cp_metrics.objective
                    )
                    / max(abs(cp_metrics.objective), 1e-9),
                }
            )
        exact_status = "optimal_or_feasible"
    except Exception as exc:  # keep benchmark optional if OR-Tools solve fails
        exact_status = f"failed: {type(exc).__name__}: {exc}"
    pd.DataFrame(exact_rows).to_csv(output / "small_exact_gap.csv", index=False, encoding="utf-8-sig")

    summary = {
        "version": "2.1.0",
        "quick_mode": args.quick,
        "data_nature": "self-built FJSP scenario; Brandimarte public benchmark remains separate",
        "normal_budget": {
            "iterations": iterations,
            "restarts": restarts,
            "local_search_rounds": local_rounds,
        },
        "search_upgrade": "transparent operation-level Greedy-APS plus weight grid; SA remains permutation/machine encoding",
        "dynamic_strategies": ["full_regeneration_EDD", "fixed_sequence_right_shift"],
        "integrated_pmc_orders": integrated_summary,
        "exact_gap_status": exact_status,
        "public_benchmark_command": "python run_public_fjsp_benchmark.py --iterations 3000 --restarts 3",
    }
    (output / "v21_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("FJSP/APS v2.1 outputs written to", output)
    print(pd.DataFrame(rows)[["strategy", "makespan", "total_tardiness", "objective"]])
    if exact_rows:
        print(pd.DataFrame(exact_rows))


if __name__ == "__main__":
    main()
