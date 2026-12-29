from __future__ import annotations

from collections import defaultdict
from typing import Mapping

from .metrics import DEFAULT_OBJECTIVE_WEIGHTS
from .schemas import Scenario, Schedule, ScheduledOperation


TIME_SCALE = 100


def solve_exact_cp_sat(
    scenario: Scenario,
    weights: Mapping[str, float] | None = None,
    time_limit_seconds: float = 10.0,
) -> Schedule:
    """Solve a small zero-setup FJSP instance with OR-Tools CP-SAT.

    The exact benchmark intentionally uses zero setup and no maintenance
    windows so the disjunctive machine model remains explicit and auditable.
    Larger scenarios should use the heuristic optimizer instead.
    """

    try:
        from ortools.sat.python import cp_model
    except ImportError as exc:  # pragma: no cover - exercised only without optional dependency
        raise RuntimeError("OR-Tools is required for the CP-SAT exact benchmark") from exc

    if any(machine.maintenance_windows for machine in scenario.machines):
        raise ValueError("CP-SAT exact benchmark requires empty maintenance windows")
    if any(value != 0.0 for value in scenario.setup_times.values()):
        raise ValueError("CP-SAT exact benchmark requires zero setup times")
    if any(machine.availability_start != 0.0 for machine in scenario.machines):
        raise ValueError("CP-SAT exact benchmark currently requires availability_start=0")

    objective_weights = dict(DEFAULT_OBJECTIVE_WEIGHTS if weights is None else weights)
    model = cp_model.CpModel()
    operation_map = scenario.operation_map
    horizon = int(
        round(
            max(
                scenario.horizon,
                max((job.due_date for job in scenario.jobs), default=0.0),
            )
            * TIME_SCALE
        )
    )
    starts = {}
    ends = {}
    assignment = {}
    durations = {}

    for operation in operation_map.values():
        start = model.NewIntVar(0, horizon, f"start_{operation.operation_id}")
        end = model.NewIntVar(0, horizon, f"end_{operation.operation_id}")
        starts[operation.operation_id] = start
        ends[operation.operation_id] = end
        job = scenario.job_map[operation.job_id]
        model.Add(start >= int(round(job.release_time * TIME_SCALE)))
        machine_bools = []
        duration_terms = []
        for machine_id, duration in operation.processing_times.items():
            assigned = model.NewBoolVar(f"assign_{operation.operation_id}_{machine_id}")
            assignment[operation.operation_id, machine_id] = assigned
            machine_bools.append(assigned)
            duration_terms.append(int(round(duration * TIME_SCALE)) * assigned)
        model.AddExactlyOne(machine_bools)
        durations[operation.operation_id] = sum(duration_terms)
        model.Add(end == start + durations[operation.operation_id])

    for job in scenario.jobs:
        for previous, current in zip(job.operations, job.operations[1:]):
            model.Add(starts[current.operation_id] >= ends[previous.operation_id])

    by_machine: dict[str, list[str]] = defaultdict(list)
    for operation in operation_map.values():
        for machine_id in operation.eligible_machines:
            by_machine[machine_id].append(operation.operation_id)
    for machine_id, operation_ids in by_machine.items():
        for index, first_id in enumerate(operation_ids):
            for second_id in operation_ids[index + 1 :]:
                first_assigned = assignment[first_id, machine_id]
                second_assigned = assignment[second_id, machine_id]
                first_before = model.NewBoolVar(f"before_{first_id}_{second_id}_{machine_id}")
                second_before = model.NewBoolVar(f"before_{second_id}_{first_id}_{machine_id}")
                model.AddBoolOr(
                    [first_assigned.Not(), second_assigned.Not(), first_before, second_before]
                )
                model.AddBoolOr(
                    [first_assigned.Not(), second_assigned.Not(), first_before.Not(), second_before.Not()]
                )
                model.Add(ends[first_id] <= starts[second_id]).OnlyEnforceIf(
                    [first_assigned, second_assigned, first_before]
                )
                model.Add(ends[second_id] <= starts[first_id]).OnlyEnforceIf(
                    [first_assigned, second_assigned, second_before]
                )

    completion = {}
    tardiness = {}
    for job in scenario.jobs:
        completion_var = model.NewIntVar(0, horizon, f"completion_{job.job_id}")
        completion[job.job_id] = completion_var
        for operation in job.operations:
            model.Add(completion_var >= ends[operation.operation_id])
        tardy_var = model.NewIntVar(0, horizon, f"tardiness_{job.job_id}")
        tardiness[job.job_id] = tardy_var
        model.Add(tardy_var >= completion_var - int(round(job.due_date * TIME_SCALE)))

    makespan = model.NewIntVar(0, horizon, "makespan")
    for value in completion.values():
        model.Add(makespan >= value)

    weight_scale = 100
    objective = (
        int(round(objective_weights["total_tardiness"] * weight_scale)) * sum(tardiness.values())
        + int(round(objective_weights["makespan"] * weight_scale)) * makespan
        + int(round(objective_weights["total_flow_time"] * weight_scale))
        * sum(completion[job.job_id] - int(round(job.release_time * TIME_SCALE)) for job in scenario.jobs)
    )
    model.Minimize(objective)

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = time_limit_seconds
    solver.parameters.num_search_workers = 1
    status = solver.Solve(model)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise RuntimeError(f"CP-SAT failed with status {solver.StatusName(status)}")

    scheduled: dict[str, ScheduledOperation] = {}
    for operation in operation_map.values():
        machine_id = next(
            candidate
            for candidate in operation.eligible_machines
            if solver.Value(assignment[operation.operation_id, candidate])
        )
        start = solver.Value(starts[operation.operation_id]) / TIME_SCALE
        end = solver.Value(ends[operation.operation_id]) / TIME_SCALE
        job = scenario.job_map[operation.job_id]
        scheduled[operation.operation_id] = ScheduledOperation(
            operation_id=operation.operation_id,
            job_id=operation.job_id,
            sequence=operation.sequence,
            operation_name=operation.operation_name,
            product_family=job.product_family,
            machine_id=machine_id,
            setup_start=start,
            start=start,
            end=end,
            setup_time=0.0,
            processing_time=operation.processing_times[machine_id],
        )
    return Schedule(name="Exact-CP-SAT", operations=scheduled)
