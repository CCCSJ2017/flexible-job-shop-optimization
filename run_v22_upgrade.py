from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import replace
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from fjsp_opt.aps_constraints import with_material_release
from fjsp_opt.data import build_micro_scenario, build_scenario
from fjsp_opt.dynamic import add_machine_breakdown, schedule_stability
from fjsp_opt.greedy_aps import greedy_aps_schedule, tune_greedy_aps
from fjsp_opt.metrics import calculate_metrics, operation_records
from fjsp_opt.optimizer import optimize_schedule
from fjsp_opt.order_adapter import orders_to_scenario
from fjsp_opt.scheduler import dispatch_schedule
from fjsp_opt.v2_2 import merge_kitting_into_orders, validate_kitting_orders


def row(scenario, schedule, experiment: str, strategy: str, **extra):
    metrics = calculate_metrics(scenario, schedule)
    return {
        "experiment": experiment,
        "strategy": strategy,
        "makespan": metrics.makespan,
        "total_tardiness": metrics.total_tardiness,
        "objective": metrics.objective,
        **extra,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--quick", action="store_true")
    args = parser.parse_args()
    out = ROOT / "outputs_v2_2"
    out.mkdir(exist_ok=True)

    iterations = 120 if args.quick else 1000
    restarts = 1 if args.quick else 2
    local_rounds = 0
    seeds = (2026,) if args.quick else (2026, 2027, 2028)

    seed_rows = []
    for seed in seeds:
        scenario = build_scenario(seed=seed, job_count=12)
        edd = dispatch_schedule(scenario, rule="EDD")
        greedy = greedy_aps_schedule(scenario)
        hybrid = optimize_schedule(
            scenario,
            seed=seed,
            iterations=iterations,
            restarts=restarts,
            local_search_rounds=local_rounds,
        )
        seed_rows.extend(
            [
                row(scenario, edd, "multi_seed_main", "EDD", seed=seed),
                row(scenario, greedy, "multi_seed_main", "Greedy-APS", seed=seed),
                row(scenario, hybrid, "multi_seed_main", "Hybrid-SA", seed=seed),
            ]
        )
    seed_frame = pd.DataFrame(seed_rows)
    seed_frame.to_csv(out / "multi_seed_metrics.csv", index=False, encoding="utf-8-sig")
    seed_summary = (
        seed_frame.groupby("strategy")
        .agg(
            makespan_mean=("makespan", "mean"),
            makespan_std=("makespan", "std"),
            tardiness_mean=("total_tardiness", "mean"),
            objective_mean=("objective", "mean"),
            objective_std=("objective", "std"),
        )
        .reset_index()
    )
    seed_summary.to_csv(out / "multi_seed_summary.csv", index=False, encoding="utf-8-sig")

    scale_rows = []
    for job_count in ((10, 20) if args.quick else (10, 20, 50, 100)):
        scenario = build_scenario(seed=2026, job_count=job_count)
        for strategy in ("EDD", "Greedy-APS"):
            start = time.perf_counter()
            if strategy == "EDD":
                schedule = dispatch_schedule(scenario, rule="EDD")
            else:
                schedule = greedy_aps_schedule(scenario)
            elapsed = time.perf_counter() - start
            scale_rows.append(
                row(
                    scenario,
                    schedule,
                    "scale_runtime",
                    strategy,
                    jobs=job_count,
                    operations=len(scenario.operation_map),
                    runtime_seconds=elapsed,
                )
            )
    pd.DataFrame(scale_rows).to_csv(out / "scale_runtime.csv", index=False, encoding="utf-8-sig")

    dynamic_rows = []
    base = build_scenario(seed=2026, job_count=12)
    breakdown = add_machine_breakdown(base, "M02", 250.0, 120.0)
    breakdown_edd = dispatch_schedule(breakdown, rule="EDD")
    rush_source = build_scenario(seed=99, job_count=4).jobs[0]
    rush_job = replace(
        rush_source,
        job_id="RUSH-BOTTLENECK",
        release_time=260.0,
        due_date=520.0,
        operations=tuple(
            replace(op, job_id="RUSH-BOTTLENECK", operation_id=f"RUSH-BOTTLENECK-O{op.sequence:02d}")
            for op in rush_source.operations
        ),
    )
    rush_scenario = replace(breakdown, jobs=breakdown.jobs + (rush_job,))
    rush_edd = dispatch_schedule(rush_scenario, rule="EDD")
    rush_hybrid = optimize_schedule(
        rush_scenario,
        seed=2026,
        iterations=iterations,
        restarts=restarts,
        local_search_rounds=local_rounds,
    )
    for strategy, schedule in (("EDD", rush_edd), ("Hybrid-SA", rush_hybrid)):
        dynamic_rows.append(
            row(
                rush_scenario,
                schedule,
                "bottleneck_rush_after_breakdown",
                strategy,
                **schedule_stability(breakdown_edd, schedule),
            )
        )
    pd.DataFrame(dynamic_rows).to_csv(out / "bottleneck_rush_metrics.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame(operation_records(rush_scenario, rush_hybrid)).to_csv(
        out / "bottleneck_rush_schedule.csv", index=False, encoding="utf-8-sig"
    )

    integrated_summary = {"enabled": False}
    orders_path = ROOT / "data" / "integrated_production_orders.csv"
    kitting_path = ROOT / "data" / "order_kitting.csv"
    if orders_path.exists():
        orders = pd.read_csv(orders_path)
        if kitting_path.exists():
            kitting = pd.read_csv(kitting_path)
            errors = validate_kitting_orders(kitting)
            if errors:
                raise ValueError("; ".join(errors))
            orders = merge_kitting_into_orders(orders, kitting)
        scenario, mapping, material = orders_to_scenario(
            orders,
            max_orders=8 if args.quick else 12,
            quantity_time_scaling=True,
            standard_batch_size=50.0,
        )
        edd = dispatch_schedule(scenario, rule="EDD")
        greedy = greedy_aps_schedule(scenario, material_release=material)
        tuned, _, _ = tune_greedy_aps(scenario, material_release=material)
        delayed_material = dict(material)
        delayed_jobs = list(material)[:3]
        delayed_material.update({job: delayed_material[job] + 120.0 for job in delayed_jobs})
        delayed_scenario = with_material_release(scenario, delayed_material)
        delayed = greedy_aps_schedule(delayed_scenario, material_release=delayed_material)
        integrated = pd.DataFrame(
            [
                row(scenario, edd, "pmc_kitting", "EDD"),
                row(scenario, greedy, "pmc_kitting", "Greedy-Kitting"),
                row(scenario, tuned, "pmc_kitting", "Greedy-Tuned-Kitting"),
                row(delayed_scenario, delayed, "pmc_kitting_delay", "Greedy-Kitting+120min"),
            ]
        )
        integrated.to_csv(out / "integrated_kitting_metrics.csv", index=False, encoding="utf-8-sig")
        records = pd.DataFrame(operation_records(scenario, greedy))
        records["source_order_id"] = records["job_id"].map(mapping)
        records.to_csv(out / "integrated_kitting_schedule.csv", index=False, encoding="utf-8-sig")
        integrated_summary = {
            "enabled": True,
            "orders": len(mapping),
            "material_aware_tuning": True,
            "delayed_jobs": delayed_jobs,
        }

    exact_scope = (
        "relaxed micro benchmark: setup times zeroed and maintenance windows removed "
        "before CP-SAT; not a gap for the full constrained scenario"
    )
    summary = {
        "version": "2.2.0",
        "quick_mode": args.quick,
        "seeds": list(seeds),
        "search_encoding": "job permutation + machine assignment with operation-level greedy decoder",
        "exact_gap_scope": exact_scope,
        "integrated": integrated_summary,
        "limitations": [
            "No full operation-sequence chromosome yet; results are heuristic decoder comparisons.",
            "Workers, tooling and fixtures are not modeled.",
            "PMC kitting is FIFO weekly allocation, not lot-level ERP pegging.",
        ],
    }
    (out / "v22_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("FJSP v2.2 outputs written to", out)
    print(seed_summary.to_string(index=False))


if __name__ == "__main__":
    main()
