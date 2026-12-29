from __future__ import annotations

from time import perf_counter
from typing import Mapping

import pandas as pd

from .benchmarks import load_brandimarte_metadata, load_brandimarte_mk01, load_brandimarte_set
from .cp_sat import solve_exact_cp_sat
from .data import subset_scenario
from .metrics import DEFAULT_OBJECTIVE_WEIGHTS, calculate_metrics
from .optimizer import optimize_schedule
from .schemas import Scenario
from .scheduler import dispatch_schedule, validate_schedule


ROBUSTNESS_METRICS = (
    "total_tardiness",
    "makespan",
    "average_flow_time",
    "objective",
    "overtime",
    "capacity_overload",
    "total_setup_time",
)


def _confidence_interval(values: pd.Series) -> tuple[float, float]:
    if len(values) < 2:
        value = float(values.iloc[0])
        return value, value
    margin = 1.96 * float(values.std(ddof=1)) / (len(values) ** 0.5)
    mean = float(values.mean())
    return mean - margin, mean + margin


def run_robustness_experiment(
    scenario: Scenario,
    seeds: tuple[int, ...],
    iterations: int = 600,
    restarts: int = 1,
    weights: Mapping[str, float] | None = None,
    local_search_rounds: int = 3,
    use_gaps: bool = True,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Evaluate fixed data under a common optimizer budget across seeds."""

    if not seeds:
        raise ValueError("at least one robustness seed is required")
    edd = dispatch_schedule(scenario, rule="EDD", use_gaps=use_gaps)
    edd_metrics = calculate_metrics(scenario, edd, weights=weights)
    rows: list[dict[str, float | int | bool]] = []
    for seed in seeds:
        started = perf_counter()
        optimized = optimize_schedule(
            scenario,
            seed=seed,
            iterations=iterations,
            restarts=restarts,
            weights=weights,
            use_gaps=use_gaps,
            local_search_rounds=local_search_rounds,
        )
        elapsed = perf_counter() - started
        optimized_metrics = calculate_metrics(scenario, optimized, weights=weights)
        validation_errors = validate_schedule(scenario, optimized)
        row: dict[str, float | int | bool] = {
            "seed": seed,
            "runtime_sec": elapsed,
            "valid": not validation_errors,
        }
        for metric in ROBUSTNESS_METRICS:
            row[f"edd_{metric}"] = float(getattr(edd_metrics, metric))
            row[f"optimized_{metric}"] = float(getattr(optimized_metrics, metric))
            baseline = float(getattr(edd_metrics, metric))
            value = float(getattr(optimized_metrics, metric))
            row[f"{metric}_improvement_pct"] = (
                (baseline - value) / max(abs(baseline), 1.0) * 100.0
            )
        rows.append(row)
    results = pd.DataFrame(rows)

    summary_rows: list[dict[str, float | int | str]] = []
    for metric in ROBUSTNESS_METRICS:
        baseline = float(results[f"edd_{metric}"].iloc[0])
        values = results[f"optimized_{metric}"]
        ci_low, ci_high = _confidence_interval(values)
        summary_rows.append(
            {
                "metric": metric,
                "edd_value": baseline,
                "optimized_mean": float(values.mean()),
                "optimized_median": float(values.median()),
                "optimized_std": float(values.std(ddof=1)) if len(values) > 1 else 0.0,
                "optimized_min": float(values.min()),
                "optimized_max": float(values.max()),
                "ci95_low": ci_low,
                "ci95_high": ci_high,
                "mean_improvement_pct": float(results[f"{metric}_improvement_pct"].mean()),
                "optimized_better_rate": float(
                    (results[f"optimized_{metric}"] < results[f"edd_{metric}"]).mean()
                ),
            }
        )
    summary = pd.DataFrame(summary_rows)
    return results, summary


def run_ablation_experiment(
    scenario: Scenario,
    seed: int,
    iterations: int = 400,
    restarts: int = 1,
    weights: Mapping[str, float] | None = None,
) -> pd.DataFrame:
    """Compare decoder and local-search components under one fixed budget."""

    configurations = (
        ("EDD-gap-decoder", "edd", True, 0),
        ("SA-serial-no-local-search", "sa", False, 0),
        ("SA-gap-no-local-search", "sa", True, 0),
        ("SA-gap-with-local-search", "sa", True, 3),
    )
    rows: list[dict[str, float | str | bool]] = []
    for name, algorithm, use_gaps, local_search_rounds in configurations:
        started = perf_counter()
        if algorithm == "edd":
            schedule = dispatch_schedule(scenario, rule="EDD", use_gaps=use_gaps)
        else:
            schedule = optimize_schedule(
                scenario,
                seed=seed,
                iterations=iterations,
                restarts=restarts,
                weights=weights,
                use_gaps=use_gaps,
                local_search_rounds=local_search_rounds,
            )
        metrics = calculate_metrics(scenario, schedule, weights=weights)
        rows.append(
            {
                "configuration": name,
                "objective": metrics.objective,
                "total_tardiness": metrics.total_tardiness,
                "makespan": metrics.makespan,
                "average_flow_time": metrics.average_flow_time,
                "total_setup_time": metrics.total_setup_time,
                "overtime": metrics.overtime,
                "capacity_overload": metrics.capacity_overload,
                "runtime_sec": perf_counter() - started,
                "valid": not validate_schedule(scenario, schedule),
            }
        )
    return pd.DataFrame(rows)


def run_scale_experiment(
    source_scenario: Scenario,
    job_counts: tuple[int, ...],
    seeds: tuple[int, ...],
    iterations: int = 250,
    restarts: int = 1,
    weights: Mapping[str, float] | None = None,
) -> pd.DataFrame:
    """Measure quality and runtime as the number of jobs grows."""

    rows: list[dict[str, float | int | bool]] = []
    for job_count in job_counts:
        scenario = subset_scenario(source_scenario, job_count)
        baseline = calculate_metrics(scenario, dispatch_schedule(scenario, "EDD"), weights=weights)
        for seed in seeds:
            started = perf_counter()
            schedule = optimize_schedule(
                scenario,
                seed=seed,
                iterations=iterations,
                restarts=restarts,
                weights=weights,
                local_search_rounds=3,
                use_gaps=True,
            )
            elapsed = perf_counter() - started
            metrics = calculate_metrics(scenario, schedule, weights=weights)
            rows.append(
                {
                    "job_count": job_count,
                    "seed": seed,
                    "runtime_sec": elapsed,
                    "edd_objective": baseline.objective,
                    "optimized_objective": metrics.objective,
                    "objective_improvement_pct": (
                        (baseline.objective - metrics.objective) / max(abs(baseline.objective), 1.0) * 100.0
                    ),
                    "optimized_tardiness": metrics.total_tardiness,
                    "optimized_makespan": metrics.makespan,
                    "valid": not validate_schedule(scenario, schedule),
                }
            )
    return pd.DataFrame(rows)


def run_weight_sensitivity(
    scenario: Scenario,
    seed: int,
    iterations: int = 350,
    restarts: int = 1,
) -> pd.DataFrame:
    """Show how business objective weights change the chosen schedule."""

    profiles = {
        "default": dict(DEFAULT_OBJECTIVE_WEIGHTS),
        "delivery_priority": {**DEFAULT_OBJECTIVE_WEIGHTS, "total_tardiness": 20.0},
        "flow_priority": {
            **DEFAULT_OBJECTIVE_WEIGHTS,
            "total_tardiness": 5.0,
            "makespan": 1.0,
            "total_flow_time": 0.50,
        },
        "capacity_priority": {**DEFAULT_OBJECTIVE_WEIGHTS, "capacity_overload": 30.0},
    }
    rows: list[dict[str, float | str | bool]] = []
    for name, weights in profiles.items():
        started = perf_counter()
        schedule = optimize_schedule(
            scenario,
            seed=seed,
            iterations=iterations,
            restarts=restarts,
            weights=weights,
            local_search_rounds=3,
            use_gaps=True,
        )
        metrics = calculate_metrics(scenario, schedule, weights=weights)
        rows.append(
            {
                "profile": name,
                "objective": metrics.objective,
                "total_tardiness": metrics.total_tardiness,
                "tardy_jobs": metrics.tardy_jobs,
                "makespan": metrics.makespan,
                "average_flow_time": metrics.average_flow_time,
                "total_setup_time": metrics.total_setup_time,
                "overtime": metrics.overtime,
                "capacity_overload": metrics.capacity_overload,
                "runtime_sec": perf_counter() - started,
                "valid": not validate_schedule(scenario, schedule),
            }
        )
    return pd.DataFrame(rows)


def run_public_benchmark(
    path,
    seed: int | tuple[int, ...],
    heuristic_iterations: int = 1800,
    heuristic_restarts: int = 3,
    exact_time_limit_seconds: float = 10.0,
) -> pd.DataFrame:
    """Evaluate the heuristic against the bundled public MK01 instance."""

    scenario = load_brandimarte_mk01(path)
    makespan_weights = {key: 0.0 for key in DEFAULT_OBJECTIVE_WEIGHTS}
    makespan_weights["makespan"] = 1.0
    exact = solve_exact_cp_sat(
        scenario,
        weights=makespan_weights,
        time_limit_seconds=exact_time_limit_seconds,
    )
    rows: list[dict[str, float | str | bool]] = []
    exact_metrics = calculate_metrics(scenario, exact)
    rows.append(
        {
            "instance": "Brandimarte-MK01",
            "seed": "CP-SAT",
            "layout": exact.name,
            "makespan": exact_metrics.makespan,
            "known_makespan": 40.0,
            "gap_vs_known_pct": (exact_metrics.makespan - 40.0) / 40.0 * 100.0,
            "objective": exact_metrics.objective,
            "valid": not validate_schedule(scenario, exact),
        }
    )
    seeds = (seed,) if isinstance(seed, int) else seed
    for heuristic_seed in seeds:
        heuristic = optimize_schedule(
            scenario,
            seed=heuristic_seed,
            iterations=heuristic_iterations,
            restarts=heuristic_restarts,
            local_search_rounds=3,
            use_gaps=True,
        )
        metrics = calculate_metrics(scenario, heuristic)
        rows.append(
            {
                "instance": "Brandimarte-MK01",
                "seed": heuristic_seed,
                "layout": heuristic.name,
                "makespan": metrics.makespan,
                "known_makespan": 40.0,
                "gap_vs_known_pct": (metrics.makespan - 40.0) / 40.0 * 100.0,
                "objective": metrics.objective,
                "valid": not validate_schedule(scenario, heuristic),
            }
        )
    return pd.DataFrame(rows)


def run_public_benchmark_suite(
    directory,
    metadata_path,
    seed: tuple[int, ...],
    heuristic_iterations: int = 300,
    heuristic_restarts: int = 1,
    instance_names: tuple[str, ...] = tuple(f"mk{index:02d}" for index in range(1, 11)),
) -> pd.DataFrame:
    """Evaluate Hybrid-SA across Brandimarte MK01-MK10.

    The public metadata supplies an optimum where one is published and an
    upper/lower bound otherwise. This keeps the report honest for instances
    without a single known optimum.
    """

    metadata = load_brandimarte_metadata(metadata_path)
    scenarios = load_brandimarte_set(directory, instance_names)
    rows: list[dict[str, float | str | bool]] = []
    for name, scenario in scenarios.items():
        info = metadata.get(name, {})
        optimum = info.get("optimum")
        bounds = info.get("bounds") or {}
        reference = float(optimum) if optimum is not None else float(bounds.get("upper", 0.0))
        reference_type = "optimum" if optimum is not None else "published_upper_bound"
        for heuristic_seed in seed:
            heuristic = optimize_schedule(
                scenario,
                seed=heuristic_seed,
                iterations=heuristic_iterations,
                restarts=heuristic_restarts,
                local_search_rounds=2,
                use_gaps=True,
            )
            metrics = calculate_metrics(scenario, heuristic)
            rows.append(
                {
                    "instance": name.upper(),
                    "seed": heuristic_seed,
                    "layout": heuristic.name,
                    "makespan": metrics.makespan,
                    "known_makespan": reference,
                    "reference_type": reference_type,
                    "gap_vs_known_pct": (metrics.makespan - reference) / reference * 100.0
                    if reference
                    else float("nan"),
                    "objective": metrics.objective,
                    "valid": not validate_schedule(scenario, heuristic),
                }
            )
    return pd.DataFrame(rows)
