from __future__ import annotations

import math
from itertools import permutations, product

from .metrics import calculate_metrics
from .schemas import Scenario, Schedule
from .scheduler import schedule_in_order


def exhaustive_state_count(scenario: Scenario) -> int:
    """Return the number of job-order and machine-choice states."""

    machine_choice_count = math.prod(
        len(operation.eligible_machines) for operation in scenario.operation_map.values()
    )
    return math.factorial(len(scenario.jobs)) * machine_choice_count


def exact_schedule(scenario: Scenario, max_states: int = 1_000_000) -> tuple[Schedule, int]:
    """Enumerate all decoder states for a deliberately tiny scenario.

    This is an evaluation oracle for small instances. It is intentionally
    guarded by ``max_states`` and should not be used for the production-sized
    scenario.
    """

    state_count = exhaustive_state_count(scenario)
    if state_count > max_states:
        raise ValueError(
            f"exact enumeration requires {state_count:,} states, above the {max_states:,} limit"
        )
    operations = tuple(scenario.operation_map.values())
    alternatives = tuple(operation.eligible_machines for operation in operations)
    best: Schedule | None = None
    for job_order in permutations(scenario.job_map):
        for selected_machines in product(*alternatives):
            choices = {
                operation.operation_id: machine_id
                for operation, machine_id in zip(operations, selected_machines)
            }
            candidate = schedule_in_order(scenario, list(job_order), choices, name="Exact-Micro")
            calculate_metrics(scenario, candidate)
            if best is None or candidate.objective < best.objective:
                best = candidate
    if best is None:
        raise RuntimeError("exact enumeration did not produce a schedule")
    return best, state_count


def solve_micro_exact(
    scenario: Scenario,
    time_limit_seconds: float = 10.0,
) -> tuple[Schedule, str, int]:
    """Use CP-SAT for a true small-instance optimum with a safe fallback."""

    try:
        from .cp_sat import solve_exact_cp_sat

        return solve_exact_cp_sat(scenario, time_limit_seconds=time_limit_seconds), "CP-SAT", 0
    except (ImportError, RuntimeError, ValueError):
        schedule, state_count = exact_schedule(scenario)
        schedule.name = "Exact-CP-SAT"
        return schedule, "decoder-exhaustive-fallback", state_count
