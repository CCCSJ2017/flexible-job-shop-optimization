from __future__ import annotations

import math
import random
from typing import Mapping

from .metrics import calculate_metrics
from .schemas import Operation, Scenario, Schedule
from .scheduler import dispatch_schedule, schedule_in_order


def _job_workload(scenario: Scenario, job_id: str) -> float:
    job = scenario.job_map[job_id]
    return sum(min(operation.processing_times.values()) for operation in job.operations)


def _fastest_machine_choices(scenario: Scenario) -> dict[str, str]:
    return {
        operation.operation_id: min(
            operation.eligible_machines,
            key=lambda machine_id: operation.processing_times[machine_id],
        )
        for operation in scenario.operation_map.values()
    }


def _balanced_machine_choices(scenario: Scenario, rng: random.Random) -> dict[str, str]:
    choices: dict[str, str] = {}
    estimated_load = {machine.machine_id: 0.0 for machine in scenario.machines}
    operations = sorted(
        scenario.operation_map.values(),
        key=lambda operation: min(operation.processing_times.values()),
        reverse=True,
    )
    for operation in operations:
        candidates = sorted(
            operation.eligible_machines,
            key=lambda machine_id: (
                estimated_load[machine_id] + operation.processing_times[machine_id],
                operation.processing_times[machine_id],
                rng.random(),
            ),
        )
        chosen = candidates[0]
        choices[operation.operation_id] = chosen
        estimated_load[chosen] += operation.processing_times[chosen]
    return choices


def _initial_states(scenario: Scenario, rng: random.Random) -> list[tuple[list[str], dict[str, str]]]:
    job_ids = list(scenario.job_map)
    fcfs = sorted(job_ids, key=lambda job_id: (scenario.job_map[job_id].release_time, job_id))
    edd = sorted(job_ids, key=lambda job_id: (scenario.job_map[job_id].due_date, job_id))
    spt = sorted(job_ids, key=lambda job_id: (_job_workload(scenario, job_id), job_id))
    fastest = _fastest_machine_choices(scenario)
    balanced = _balanced_machine_choices(scenario, rng)
    return [
        (fcfs, fastest.copy()),
        (edd, fastest.copy()),
        (edd, balanced.copy()),
        (spt, balanced.copy()),
    ]


def _mutate(
    scenario: Scenario,
    job_order: list[str],
    choices: dict[str, str],
    rng: random.Random,
) -> tuple[list[str], dict[str, str]]:
    new_order = job_order.copy()
    new_choices = choices.copy()
    operation_list = list(scenario.operation_map.values())
    move_type = rng.random()
    if move_type < 0.45:
        first, second = rng.sample(range(len(new_order)), 2)
        new_order[first], new_order[second] = new_order[second], new_order[first]
    elif move_type < 0.72:
        first, second = rng.sample(range(len(new_order)), 2)
        job = new_order.pop(first)
        new_order.insert(second, job)
    else:
        operation = rng.choice(operation_list)
        alternatives = [machine for machine in operation.eligible_machines if machine != new_choices[operation.operation_id]]
        if alternatives:
            new_choices[operation.operation_id] = rng.choice(alternatives)
        else:
            first, second = rng.sample(range(len(new_order)), 2)
            new_order[first], new_order[second] = new_order[second], new_order[first]
    return new_order, new_choices


def _evaluate(
    scenario: Scenario,
    job_order: list[str],
    choices: dict[str, str],
    name: str,
    weights: Mapping[str, float] | None = None,
    use_gaps: bool = True,
) -> Schedule:
    schedule = schedule_in_order(scenario, job_order, choices, name=name, use_gaps=use_gaps)
    calculate_metrics(scenario, schedule, weights=weights)
    return schedule


def _local_improve(
    scenario: Scenario,
    job_order: list[str],
    choices: dict[str, str],
    max_rounds: int = 3,
    weights: Mapping[str, float] | None = None,
    use_gaps: bool = True,
) -> tuple[Schedule, list[str], dict[str, str]]:
    """Apply deterministic best-improvement moves after annealing.

    The annealer explores broadly while this pass removes easy local defects
    and makes the result less sensitive to the final accepted move.
    """

    current_order = job_order.copy()
    current_choices = choices.copy()
    current = _evaluate(
        scenario,
        current_order,
        current_choices,
        "Hybrid-SA",
        weights=weights,
        use_gaps=use_gaps,
    )
    for _ in range(max_rounds):
        best = current
        best_order = current_order
        best_choices = current_choices

        for first in range(len(current_order)):
            for second in range(first + 1, len(current_order)):
                candidate_order = current_order.copy()
                candidate_order[first], candidate_order[second] = (
                    candidate_order[second],
                    candidate_order[first],
                )
                candidate = _evaluate(
                    scenario,
                    candidate_order,
                    current_choices,
                    "Hybrid-SA",
                    weights=weights,
                    use_gaps=use_gaps,
                )
                if candidate.objective < best.objective - 1e-9:
                    best = candidate
                    best_order = candidate_order
                    best_choices = current_choices

        for first in range(len(current_order)):
            for second in range(len(current_order)):
                if first == second:
                    continue
                candidate_order = current_order.copy()
                job = candidate_order.pop(first)
                candidate_order.insert(second, job)
                candidate = _evaluate(
                    scenario,
                    candidate_order,
                    current_choices,
                    "Hybrid-SA",
                    weights=weights,
                    use_gaps=use_gaps,
                )
                if candidate.objective < best.objective - 1e-9:
                    best = candidate
                    best_order = candidate_order
                    best_choices = current_choices

        for operation in scenario.operation_map.values():
            for machine_id in operation.eligible_machines:
                if machine_id == current_choices[operation.operation_id]:
                    continue
                candidate_choices = current_choices.copy()
                candidate_choices[operation.operation_id] = machine_id
                candidate = _evaluate(
                    scenario,
                    current_order,
                    candidate_choices,
                    "Hybrid-SA",
                    weights=weights,
                    use_gaps=use_gaps,
                )
                if candidate.objective < best.objective - 1e-9:
                    best = candidate
                    best_order = current_order
                    best_choices = candidate_choices

        if best is current:
            break
        current = best
        current_order = best_order.copy()
        current_choices = best_choices.copy()
    return current, current_order, current_choices


def optimize_schedule(
    scenario: Scenario,
    seed: int = 2026,
    iterations: int = 1800,
    restarts: int = 3,
    weights: Mapping[str, float] | None = None,
    use_gaps: bool = True,
    local_search_rounds: int = 3,
) -> Schedule:
    """Optimize priority and machine assignment with simulated annealing."""

    rng = random.Random(seed)
    initial_states = _initial_states(scenario, rng)
    global_best = dispatch_schedule(scenario, rule="EDD", use_gaps=use_gaps)
    calculate_metrics(scenario, global_best, weights=weights)
    global_trace: list[dict[str, float]] = []
    for restart in range(max(1, restarts)):
        if restart < len(initial_states):
            job_order, choices = initial_states[restart]
        else:
            job_order = list(scenario.job_map)
            rng.shuffle(job_order)
            choices = _balanced_machine_choices(scenario, rng)
        current = _evaluate(
            scenario,
            job_order,
            choices,
            "Hybrid-SA",
            weights=weights,
            use_gaps=use_gaps,
        )
        best_local = current
        best_local_order = job_order.copy()
        best_local_choices = choices.copy()
        initial_objective = current.objective
        temperature = max(5.0, initial_objective * 0.04)
        for iteration in range(iterations):
            candidate_order, candidate_choices = _mutate(scenario, job_order, choices, rng)
            candidate = _evaluate(
                scenario,
                candidate_order,
                candidate_choices,
                "Hybrid-SA",
                weights=weights,
                use_gaps=use_gaps,
            )
            delta = candidate.objective - current.objective
            cooling = 1.0 - iteration / max(iterations, 1)
            current_temperature = max(0.05, temperature * (0.02 + 0.98 * cooling))
            accept = delta <= 0 or rng.random() < math.exp(-delta / current_temperature)
            if accept:
                job_order, choices, current = candidate_order, candidate_choices, candidate
            if current.objective < best_local.objective:
                best_local = current
                best_local_order = job_order.copy()
                best_local_choices = choices.copy()
            if iteration % max(1, iterations // 60) == 0:
                global_trace.append({
                    "restart": float(restart + 1),
                    "iteration": float(iteration),
                    "current_objective": current.objective,
                    "best_local_objective": best_local.objective,
                    "initial_objective": initial_objective,
                })
        if local_search_rounds > 0:
            best_local, best_local_order, best_local_choices = _local_improve(
                scenario,
                best_local_order,
                best_local_choices,
                max_rounds=local_search_rounds,
                weights=weights,
                use_gaps=use_gaps,
            )
        if global_best is None or best_local.objective < global_best.objective:
            global_best = best_local
    if global_best is None:
        raise RuntimeError("Optimizer did not produce a schedule")
    global_best.name = "Hybrid-SA"
    global_best.trace = global_trace
    calculate_metrics(scenario, global_best, weights=weights)
    return global_best

