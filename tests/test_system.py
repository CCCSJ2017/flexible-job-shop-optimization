from dataclasses import replace
from pathlib import Path

import pytest

from fjsp_opt.benchmarks import load_brandimarte_mk01, load_brandimarte_set
from fjsp_opt.cp_sat import solve_exact_cp_sat
from fjsp_opt.data import build_micro_scenario, build_scenario, subset_scenario
from fjsp_opt.exact import exact_schedule
from fjsp_opt.metrics import calculate_metrics, DEFAULT_OBJECTIVE_WEIGHTS
from fjsp_opt.optimizer import optimize_schedule
from fjsp_opt.scheduler import dispatch_schedule, validate_schedule


def test_scenario_has_flexible_operations() -> None:
    scenario = build_scenario(seed=2026, job_count=12)
    assert len(scenario.jobs) == 12
    assert len(scenario.machines) == 6
    assert any(len(operation.eligible_machines) > 1 for operation in scenario.operation_map.values())


def test_scenario_rejects_invalid_structure() -> None:
    scenario = build_scenario(seed=2026, job_count=4)
    with pytest.raises(ValueError, match="horizon"):
        replace(scenario, horizon=0)
    operation = scenario.jobs[0].operations[0]
    invalid_operation = replace(operation, processing_times={"UNKNOWN": 1.0})
    invalid_job = replace(
        scenario.jobs[0],
        operations=(invalid_operation, *scenario.jobs[0].operations[1:]),
    )
    with pytest.raises(ValueError, match="unknown machine"):
        replace(scenario, jobs=(invalid_job, *scenario.jobs[1:]))


def test_dispatch_schedule_is_feasible() -> None:
    scenario = build_scenario(seed=2026, job_count=12)
    schedule = dispatch_schedule(scenario, rule="EDD")
    assert validate_schedule(scenario, schedule) == []
    assert len(schedule.operations) == 84


def test_optimizer_is_feasible_and_beats_edd_objective() -> None:
    scenario = build_scenario(seed=2026, job_count=12)
    edd = dispatch_schedule(scenario, rule="EDD")
    optimized = optimize_schedule(scenario, seed=2026, iterations=180, restarts=1)
    edd_metrics = calculate_metrics(scenario, edd)
    optimized_metrics = calculate_metrics(scenario, optimized)
    assert validate_schedule(scenario, optimized) == []
    assert optimized_metrics.objective <= edd_metrics.objective


def test_validator_rejects_ineligible_machine_assignment() -> None:
    scenario = build_scenario(seed=2026, job_count=12)
    schedule = dispatch_schedule(scenario, rule="EDD")
    operation_id = "J01-O01"
    schedule.operations[operation_id] = replace(
        schedule.operations[operation_id],
        machine_id="M04",
    )
    messages = validate_schedule(scenario, schedule)
    assert any("ineligible machine" in message for message in messages)


def test_exact_micro_benchmark_is_an_oracle_for_the_heuristic() -> None:
    scenario = build_micro_scenario(seed=2026)
    exact, state_count = exact_schedule(scenario)
    cp_sat = solve_exact_cp_sat(scenario, time_limit_seconds=5.0)
    heuristic = optimize_schedule(scenario, seed=2026, iterations=120, restarts=1)
    assert state_count == 6_144
    assert validate_schedule(scenario, exact) == []
    assert validate_schedule(scenario, cp_sat) == []
    assert validate_schedule(scenario, heuristic) == []
    assert calculate_metrics(scenario, cp_sat).objective <= calculate_metrics(scenario, heuristic).objective


def test_gap_decoder_is_deterministic_and_feasible() -> None:
    scenario = build_scenario(seed=2026, job_count=8)
    first = dispatch_schedule(scenario, rule="EDD", use_gaps=True)
    second = dispatch_schedule(scenario, rule="EDD", use_gaps=True)
    assert validate_schedule(scenario, first) == []
    assert first.operations == second.operations


def test_public_brandimarte_instance_loads() -> None:
    path = Path(__file__).parents[1] / "src" / "fjsp_opt" / "benchmark_data" / "mk01.json"
    scenario = load_brandimarte_mk01(path)
    assert len(scenario.jobs) == 10
    assert len(scenario.machines) == 6
    assert sum(len(job.operations) for job in scenario.jobs) == 55


def test_public_brandimarte_suite_loads() -> None:
    directory = Path(__file__).parents[1] / "src" / "fjsp_opt" / "benchmark_data" / "brandimarte"
    scenarios = load_brandimarte_set(directory)
    assert len(scenarios) == 10
    assert len(scenarios["mk10"].jobs) == 20


def test_objective_weights_are_configurable() -> None:
    scenario = build_scenario(seed=2026, job_count=4)
    schedule = dispatch_schedule(scenario, rule="EDD")
    default = calculate_metrics(scenario, schedule).objective
    delivery = dict(DEFAULT_OBJECTIVE_WEIGHTS)
    delivery["makespan"] = 2.0
    weighted = calculate_metrics(scenario, schedule, weights=delivery).objective
    assert weighted > default


def test_subset_scenarios_keep_the_same_prefix_data() -> None:
    source = build_scenario(seed=2026, job_count=14)
    smaller = subset_scenario(source, job_count=8)
    assert [job.job_id for job in smaller.jobs] == [job.job_id for job in source.jobs[:8]]
    for smaller_job, source_job in zip(smaller.jobs, source.jobs[:8]):
        assert smaller_job.due_date == source_job.due_date
        assert smaller_job.operations == source_job.operations

