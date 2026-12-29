from __future__ import annotations

from collections import defaultdict
from typing import Mapping

from .schemas import Schedule, ScheduleMetrics, Scenario


DEFAULT_OBJECTIVE_WEIGHTS: dict[str, float] = {
    "total_tardiness": 10.0,
    "makespan": 0.50,
    "total_flow_time": 0.15,
    "total_setup_time": 0.10,
    "overtime": 8.00,
    "capacity_overload": 12.00,
}
OBJECTIVE_WEIGHTS = DEFAULT_OBJECTIVE_WEIGHTS


def resolve_weights(weights: Mapping[str, float] | None = None) -> dict[str, float]:
    resolved = dict(DEFAULT_OBJECTIVE_WEIGHTS if weights is None else weights)
    missing = set(DEFAULT_OBJECTIVE_WEIGHTS) - set(resolved)
    extra = set(resolved) - set(DEFAULT_OBJECTIVE_WEIGHTS)
    if missing or extra:
        raise ValueError(f"objective weights must have keys {sorted(DEFAULT_OBJECTIVE_WEIGHTS)}")
    if any(value < 0 for value in resolved.values()):
        raise ValueError("objective weights must be non-negative")
    return resolved


def objective_components(
    scenario: Scenario,
    schedule: Schedule,
    weights: Mapping[str, float] | None = None,
) -> dict[str, float]:
    """Return the weighted objective components for transparent reporting."""

    resolved = resolve_weights(weights)
    metrics = calculate_metrics(scenario, schedule, set_objective=False, weights=resolved)
    return {
        "total_tardiness": resolved["total_tardiness"] * metrics.total_tardiness,
        "makespan": resolved["makespan"] * metrics.makespan,
        "total_flow_time": resolved["total_flow_time"] * metrics.total_flow_time,
        "total_setup_time": resolved["total_setup_time"] * metrics.total_setup_time,
        "overtime": resolved["overtime"] * metrics.overtime,
        "capacity_overload": resolved["capacity_overload"] * metrics.capacity_overload,
    }


def objective_value(
    scenario: Scenario,
    schedule: Schedule,
    weights: Mapping[str, float] | None = None,
) -> float:
    return sum(objective_components(scenario, schedule, weights=weights).values())


def calculate_metrics(
    scenario: Scenario,
    schedule: Schedule,
    set_objective: bool = True,
    weights: Mapping[str, float] | None = None,
) -> ScheduleMetrics:
    resolved = resolve_weights(weights)
    completion_by_job = {
        job.job_id: max(schedule.operations[operation.operation_id].end for operation in job.operations)
        for job in scenario.jobs
    }
    tardiness_by_job = {
        job.job_id: max(0.0, completion_by_job[job.job_id] - job.due_date)
        for job in scenario.jobs
    }
    flow_times = {
        job.job_id: completion_by_job[job.job_id] - job.release_time
        for job in scenario.jobs
    }
    machine_load = defaultdict(float)
    machine_process_load = defaultdict(float)
    setup_total = 0.0
    process_total = 0.0
    for operation in schedule.operations.values():
        machine_load[operation.machine_id] += operation.setup_time + operation.processing_time
        machine_process_load[operation.machine_id] += operation.processing_time
        setup_total += operation.setup_time
        process_total += operation.processing_time
    machine_utilization: dict[str, float] = {}
    overtime_by_machine: dict[str, float] = {}
    capacity_overload_by_machine: dict[str, float] = {}
    for machine in scenario.machines:
        maintenance = sum(end - start for start, end in machine.maintenance_windows)
        capacity = machine.availability_end - machine.availability_start - maintenance
        machine_utilization[machine.machine_id] = machine_load[machine.machine_id] / capacity
        capacity_overload_by_machine[machine.machine_id] = max(0.0, machine_load[machine.machine_id] - capacity)
        last_end = max(
            (operation.end for operation in schedule.operations.values() if operation.machine_id == machine.machine_id),
            default=machine.availability_start,
        )
        overtime_by_machine[machine.machine_id] = max(0.0, last_end - machine.availability_end)
    bottleneck_machine = max(machine_utilization, key=machine_utilization.get)
    makespan = max(completion_by_job.values()) if completion_by_job else 0.0
    objective = (
        resolved["total_tardiness"] * sum(tardiness_by_job.values())
        + resolved["makespan"] * makespan
        + resolved["total_flow_time"] * sum(flow_times.values())
        + resolved["total_setup_time"] * setup_total
        + resolved["overtime"] * sum(overtime_by_machine.values())
        + resolved["capacity_overload"] * sum(capacity_overload_by_machine.values())
    )
    if set_objective:
        schedule.objective = objective
    return ScheduleMetrics(
        layout=schedule.name,
        makespan=makespan,
        total_tardiness=sum(tardiness_by_job.values()),
        tardy_jobs=sum(value > 1e-8 for value in tardiness_by_job.values()),
        max_tardiness=max(tardiness_by_job.values(), default=0.0),
        average_flow_time=sum(flow_times.values()) / len(flow_times) if flow_times else 0.0,
        total_flow_time=sum(flow_times.values()),
        total_setup_time=setup_total,
        total_processing_time=process_total,
        overtime=sum(overtime_by_machine.values()),
        capacity_overload=sum(capacity_overload_by_machine.values()),
        average_machine_utilization=sum(machine_utilization.values()) / len(machine_utilization),
        bottleneck_machine=bottleneck_machine,
        bottleneck_utilization=machine_utilization[bottleneck_machine],
        objective=objective,
    )


def operation_records(scenario: Scenario, schedule: Schedule) -> list[dict[str, object]]:
    records: list[dict[str, object]] = []
    for operation in sorted(
        schedule.operations.values(),
        key=lambda item: (item.machine_id, item.setup_start, item.operation_id),
    ):
        job = scenario.job_map[operation.job_id]
        records.append({
            "layout": schedule.name,
            "operation_id": operation.operation_id,
            "job_id": operation.job_id,
            "sequence": operation.sequence,
            "operation_name": operation.operation_name,
            "product_family": operation.product_family,
            "machine_id": operation.machine_id,
            "setup_start": operation.setup_start,
            "start": operation.start,
            "end": operation.end,
            "setup_time": operation.setup_time,
            "processing_time": operation.processing_time,
            "job_release": job.release_time,
            "job_due": job.due_date,
            "job_completion": max(schedule.operations[item.operation_id].end for item in job.operations),
        })
    return records


def machine_load_records(scenario: Scenario, schedules: list[Schedule]) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for schedule in schedules:
        for machine in scenario.machines:
            operations = [
                operation
                for operation in schedule.operations.values()
                if operation.machine_id == machine.machine_id
            ]
            maintenance = sum(end - start for start, end in machine.maintenance_windows)
            capacity = machine.availability_end - machine.availability_start - maintenance
            rows.append({
                "layout": schedule.name,
                "machine_id": machine.machine_id,
                "machine_name": machine.name,
                "processing_load_min": sum(operation.processing_time for operation in operations),
                "setup_load_min": sum(operation.setup_time for operation in operations),
                "total_load_min": sum(operation.processing_time + operation.setup_time for operation in operations),
                "available_capacity_min": capacity,
                "utilization": sum(operation.processing_time + operation.setup_time for operation in operations) / capacity,
            })
    return rows

