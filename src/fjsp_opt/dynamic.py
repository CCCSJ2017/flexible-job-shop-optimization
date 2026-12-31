"""Dynamic APS events and schedule-stability comparison."""

from __future__ import annotations

from dataclasses import replace

from .schemas import Job, Schedule, Scenario


def add_machine_breakdown(
    scenario: Scenario,
    machine_id: str,
    start_min: float,
    duration_min: float,
) -> Scenario:
    machine = scenario.machine_map[machine_id]
    window = (start_min, start_min + duration_min)
    windows = tuple(sorted(machine.maintenance_windows + (window,)))
    machines = tuple(
        replace(item, maintenance_windows=windows) if item.machine_id == machine_id else item
        for item in scenario.machines
    )
    return replace(scenario, machines=machines, name=f"{scenario.name} breakdown {machine_id}")


def insert_jobs(scenario: Scenario, jobs: list[Job]) -> Scenario:
    existing = {job.job_id for job in scenario.jobs}
    for job in jobs:
        if job.job_id in existing:
            raise ValueError(f"duplicate inserted job id: {job.job_id}")
    return replace(scenario, jobs=scenario.jobs + tuple(jobs), name=f"{scenario.name} rush insertion")


def schedule_stability(before: Schedule, after: Schedule) -> dict[str, float | int]:
    common = sorted(set(before.operations) & set(after.operations))
    if not common:
        return {
            "common_operations": 0,
            "machine_changed": 0,
            "start_time_changed": 0,
            "max_abs_start_shift_min": 0.0,
            "mean_abs_start_shift_min": 0.0,
        }
    machine_changed = 0
    start_changed = 0
    shifts: list[float] = []
    for operation_id in common:
        old = before.operations[operation_id]
        new = after.operations[operation_id]
        if old.machine_id != new.machine_id:
            machine_changed += 1
        shift = abs(new.start - old.start)
        shifts.append(shift)
        if shift > 1e-6:
            start_changed += 1
    return {
        "common_operations": len(common),
        "machine_changed": machine_changed,
        "start_time_changed": start_changed,
        "max_abs_start_shift_min": round(max(shifts), 4),
        "mean_abs_start_shift_min": round(sum(shifts) / len(shifts), 4),
    }
