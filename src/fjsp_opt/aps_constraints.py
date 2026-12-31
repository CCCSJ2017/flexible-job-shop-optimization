"""APS constraints: shift calendars and material release dates."""

from __future__ import annotations

from dataclasses import replace

from .schemas import Job, Machine, Scenario


def with_shift_breaks(
    scenario: Scenario,
    breaks: tuple[tuple[float, float], ...] = ((120.0, 135.0), (360.0, 375.0)),
) -> Scenario:
    """Add scheduled break windows to every machine calendar."""

    machines: list[Machine] = []
    for machine in scenario.machines:
        windows = list(machine.maintenance_windows)
        for start, end in breaks:
            if start < machine.availability_end and end > machine.availability_start:
                windows.append((max(start, machine.availability_start), min(end, machine.availability_end)))
        windows = tuple(sorted(set(windows)))
        machines.append(replace(machine, maintenance_windows=windows))
    return replace(scenario, machines=tuple(machines), name=f"{scenario.name} with shift breaks")


def with_material_release(scenario: Scenario, release_by_job: dict[str, float]) -> Scenario:
    """Model material/kitting availability by delaying a job's effective release."""

    jobs: list[Job] = []
    for job in scenario.jobs:
        material_release = float(release_by_job.get(job.job_id, job.release_time))
        jobs.append(replace(job, release_time=max(job.release_time, material_release)))
    return replace(scenario, jobs=tuple(jobs), name=f"{scenario.name} with material release")


def material_release_from_orders(
    order_rows: list[dict[str, object]],
    kitting_lead_min: float = 30.0,
) -> dict[str, float]:
    """Build a job_id -> material ready time mapping from APS order records."""

    result: dict[str, float] = {}
    for row in order_rows:
        job_id = str(row["job_id"])
        release = float(row["release_time_min"])
        result[job_id] = release + kitting_lead_min
    return result
