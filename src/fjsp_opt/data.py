from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

import numpy as np

from .schemas import Job, Machine, Operation, Scenario


PLANNING_HORIZON = 720.0
DUE_DATE_START = 550.0


def _machines(horizon: float = PLANNING_HORIZON) -> tuple[Machine, ...]:
    return (
        Machine("M01", "CNC Mill A", "milling", 0.0, horizon, ((170.0, 190.0),)),
        Machine("M02", "CNC Mill B", "milling", 0.0, horizon, ((250.0, 270.0),)),
        Machine("M03", "Turning Center", "turning", 0.0, horizon, ((140.0, 160.0),)),
        Machine("M04", "Surface Grinder", "grinding", 0.0, horizon, ((300.0, 320.0),)),
        Machine("M05", "Assembly Cell", "assembly", 0.0, horizon, ((210.0, 230.0),)),
        Machine("M06", "Inspection Cell", "inspection", 0.0, horizon, ((360.0, 380.0),)),
    )


def _route_template(family: str, variation: float) -> tuple[tuple[str, dict[str, float]], ...]:
    family_factor = {"A": 1.00, "B": 1.12, "C": 1.06}[family]
    base = family_factor * (1 + variation)
    return (
        ("Cut blank", {"M03": 21.0 * base, "M01": 29.0 * base}),
        ("Rough mill", {"M01": 34.0 * base, "M02": 30.0 * base}),
        ("Finish mill", {"M01": 27.0 * base, "M02": 24.0 * base}),
        ("Drill and tap", {"M01": 20.0 * base, "M02": 22.0 * base}),
        ("Grind surface", {"M04": 27.0 * base}),
        ("Assemble", {"M05": 31.0 * base, "M06": 44.0 * base}),
        ("Final inspect", {"M06": 16.0 * base}),
    )


def build_scenario(
    seed: int = 2026,
    job_count: int = 12,
    horizon: float = PLANNING_HORIZON,
    due_date_start: float = DUE_DATE_START,
) -> Scenario:
    if job_count < 4:
        raise ValueError("job_count must be at least 4")
    rng = np.random.default_rng(seed)
    families = ("A", "B", "C")
    jobs: list[Job] = []
    for index in range(job_count):
        family = families[index % len(families)]
        variation = float(rng.uniform(-0.05, 0.05))
        route = _route_template(family, variation)
        release_time = float((index % 3) * 8)
        due_date = float(due_date_start + index * 15 + (5 if family == "B" else 0))
        operations = tuple(
            Operation(
                operation_id=f"J{index + 1:02d}-O{sequence:02d}",
                job_id=f"J{index + 1:02d}",
                sequence=sequence,
                operation_name=name,
                family=family,
                processing_times={machine: round(duration, 2) for machine, duration in times.items()},
            )
            for sequence, (name, times) in enumerate(route, start=1)
        )
        jobs.append(
            Job(
                job_id=f"J{index + 1:02d}",
                product_family=family,
                release_time=release_time,
                due_date=due_date,
                operations=operations,
            )
        )
    families = ("A", "B", "C")
    setup_times = {
        (previous, current): (2.0 if previous == current else 8.0 + 2.0 * ((ord(current) - ord(previous)) % 3))
        for previous in families
        for current in families
    }
    return Scenario(
        name="VMC flexible job-shop actuator cell",
        horizon=horizon,
        jobs=tuple(jobs),
        machines=_machines(horizon),
        setup_times=setup_times,
        seed=seed,
    )


def subset_scenario(scenario: Scenario, job_count: int) -> Scenario:
    """Return a nested demand scenario using the first ``job_count`` jobs.

    Keeping the source scenario and seed fixed makes demand sensitivity isolate
    the effect of job count instead of changing the processing-time sample.
    """

    if job_count < 1 or job_count > len(scenario.jobs):
        raise ValueError("job_count must be between 1 and the source scenario size")
    return Scenario(
        name=f"{scenario.name} ({job_count} jobs)",
        horizon=scenario.horizon,
        jobs=scenario.jobs[:job_count],
        machines=scenario.machines,
        setup_times=scenario.setup_times,
        seed=scenario.seed,
    )


def build_micro_scenario(seed: int = 2026) -> Scenario:
    """Build a tiny instance suitable for exhaustive optimality checks."""

    machines = (
        Machine("M01", "Micro Mill A", "milling", 0.0, 120.0, ()),
        Machine("M02", "Micro Mill B", "milling", 0.0, 120.0, ()),
        Machine("M03", "Micro Inspection", "inspection", 0.0, 120.0, ()),
    )
    jobs: list[Job] = []
    for index in range(4):
        family = ("A", "B")[index % 2]
        base = float(index)
        operations = (
            Operation(
                operation_id=f"MICRO-{index + 1:02d}-O01",
                job_id=f"MICRO-{index + 1:02d}",
                sequence=1,
                operation_name="Rough mill",
                family=family,
                processing_times={"M01": 8.0 + base, "M02": 10.0 + base},
            ),
            Operation(
                operation_id=f"MICRO-{index + 1:02d}-O02",
                job_id=f"MICRO-{index + 1:02d}",
                sequence=2,
                operation_name="Finish mill",
                family=family,
                processing_times={"M01": 7.0 + base, "M02": 6.0 + base},
            ),
            Operation(
                operation_id=f"MICRO-{index + 1:02d}-O03",
                job_id=f"MICRO-{index + 1:02d}",
                sequence=3,
                operation_name="Inspect",
                family=family,
                processing_times={"M03": 5.0},
            ),
        )
        jobs.append(
            Job(
                job_id=f"MICRO-{index + 1:02d}",
                product_family=family,
                release_time=float(index % 2),
                due_date=35.0 + index * 4.0,
                operations=operations,
            )
        )
    families = ("A", "B")
    setup_times = {(previous, current): 0.0 for previous in families for current in families}
    return Scenario(
        name="Micro FJSP exact benchmark",
        horizon=120.0,
        jobs=tuple(jobs),
        machines=machines,
        setup_times=setup_times,
        seed=seed,
    )


def scenario_dict(scenario: Scenario) -> dict:
    return {
        "name": scenario.name,
        "horizon": scenario.horizon,
        "seed": scenario.seed,
        "jobs": [asdict(job) for job in scenario.jobs],
        "machines": [asdict(machine) for machine in scenario.machines],
        "setup_times": {f"{key[0]}->{key[1]}": value for key, value in scenario.setup_times.items()},
    }


def write_scenario(path: Path, scenario: Scenario) -> None:
    path.write_text(
        json.dumps(scenario_dict(scenario), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

