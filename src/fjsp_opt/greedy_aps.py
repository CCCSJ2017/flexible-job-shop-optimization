"""Setup- and due-aware greedy APS decoder.

The original optimizer searched a global job permutation. In a flexible job
shop, operations from different jobs can interleave. This decoder makes an
operation-machine decision at every event point and is used as a transparent
v2 baseline/local-search seed.
"""

from __future__ import annotations

from .scheduler import _calendar_fit, _setup_time
from .schemas import Schedule, ScheduledOperation, Scenario


def greedy_aps_schedule(
    scenario: Scenario,
    name: str = "Greedy-APS",
    material_release: dict[str, float] | None = None,
    setup_weight: float = 0.25,
    tardiness_weight: float = 2.0,
) -> Schedule:
    material_release = material_release or {}
    remaining = set(scenario.operation_map)
    scheduled: dict[str, ScheduledOperation] = {}
    machine_end = {machine.machine_id: machine.availability_start for machine in scenario.machines}
    machine_last_family: dict[str, str | None] = {
        machine.machine_id: None for machine in scenario.machines
    }

    while remaining:
        ready: list[str] = []
        for operation_id in remaining:
            operation = scenario.operation_map[operation_id]
            if operation.sequence == 1:
                ready.append(operation_id)
                continue
            predecessor_id = f"{operation.job_id}-O{operation.sequence - 1:02d}"
            if predecessor_id in scheduled:
                ready.append(operation_id)

        if not ready:
            raise ValueError("No ready operation; route precedence graph may contain a cycle")

        best: tuple[float, str, str, float, float, float, float] | None = None
        for operation_id in ready:
            operation = scenario.operation_map[operation_id]
            job = scenario.job_map[operation.job_id]
            predecessor_end = 0.0
            if operation.sequence > 1:
                predecessor_id = f"{job.job_id}-O{operation.sequence - 1:02d}"
                predecessor_end = scheduled[predecessor_id].end
            release = max(job.release_time, material_release.get(job.job_id, job.release_time))
            earliest_job_time = max(predecessor_end, release)

            future_work = 0.0
            for later in job.operations[operation.sequence :]:
                future_work += min(later.processing_times.values())

            for machine_id in operation.eligible_machines:
                process_time = operation.processing_times[machine_id]
                setup_time = _setup_time(
                    scenario, machine_last_family[machine_id], operation.family
                )
                earliest = max(earliest_job_time, machine_end[machine_id])
                setup_start = _calendar_fit(
                    scenario.machine_map[machine_id],
                    earliest,
                    setup_time + process_time,
                )
                start = setup_start + setup_time
                end = start + process_time
                completion_proxy = end + future_work
                tardiness_proxy = max(0.0, completion_proxy - job.due_date)
                score = (
                    end
                    + setup_weight * setup_time
                    + tardiness_weight * tardiness_proxy
                )
                candidate = (
                    score,
                    operation_id,
                    machine_id,
                    setup_start,
                    start,
                    end,
                    setup_time,
                )
                if best is None or candidate[:3] < (best[0], best[1], best[2]):
                    best = candidate

        assert best is not None
        _, operation_id, machine_id, setup_start, start, end, setup_time = best
        operation = scenario.operation_map[operation_id]
        job = scenario.job_map[operation.job_id]
        placed = ScheduledOperation(
            operation_id=operation_id,
            job_id=job.job_id,
            sequence=operation.sequence,
            operation_name=operation.operation_name,
            product_family=job.product_family,
            machine_id=machine_id,
            setup_start=setup_start,
            start=start,
            end=end,
            setup_time=setup_time,
            processing_time=operation.processing_times[machine_id],
        )
        scheduled[operation_id] = placed
        remaining.remove(operation_id)
        machine_end[machine_id] = end
        machine_last_family[machine_id] = operation.family

    return Schedule(name=name, operations=scheduled)


def tune_greedy_aps(
    scenario: Scenario,
    setup_weights: tuple[float, ...] = (0.05, 0.25, 0.6),
    tardiness_weights: tuple[float, ...] = (1.0, 2.0, 5.0),
    material_release: dict[str, float] | None = None,
) -> tuple[Schedule, dict[str, float], list[dict[str, float]]]:
    """Small deterministic grid search over transparent APS scoring weights."""

    from .metrics import calculate_metrics

    rows: list[dict[str, float]] = []
    best_schedule: Schedule | None = None
    best_metrics = None
    best_key = float("inf")
    for setup_weight in setup_weights:
        for tardiness_weight in tardiness_weights:
            schedule = greedy_aps_schedule(
                scenario,
                name="Greedy-APS-Tuned",
                material_release=material_release,
                setup_weight=setup_weight,
                tardiness_weight=tardiness_weight,
            )
            metrics = calculate_metrics(scenario, schedule)
            row = {
                "material_constrained": material_release is not None,
                "setup_weight": setup_weight,
                "tardiness_weight": tardiness_weight,
                "makespan": metrics.makespan,
                "total_tardiness": metrics.total_tardiness,
                "objective": metrics.objective,
            }
            rows.append(row)
            if metrics.objective < best_key:
                best_key = metrics.objective
                best_schedule = schedule
                best_metrics = metrics
    assert best_schedule is not None and best_metrics is not None
    return best_schedule, best_metrics.__dict__, rows
