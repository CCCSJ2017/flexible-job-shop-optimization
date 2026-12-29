from __future__ import annotations

import json
from pathlib import Path

from .schemas import Job, Machine, Operation, Scenario


def load_brandimarte_instance(path: Path, name: str | None = None) -> Scenario:
    """Load a public SchedulingLab Brandimarte JSON instance."""

    payload = json.loads(path.read_text(encoding="utf-8"))
    machine_count = int(payload["machines"])
    machines = tuple(
        Machine(
            machine_id=f"M{index + 1:02d}",
            name=f"Brandimarte M{index + 1}",
            machine_type="benchmark",
            availability_start=0.0,
            availability_end=1000.0,
            maintenance_windows=(),
        )
        for index in range(machine_count)
    )
    jobs: list[Job] = []
    for job_index, raw_operations in enumerate(payload["jobs"], start=1):
        operations: list[Operation] = []
        for sequence, alternatives in enumerate(raw_operations, start=1):
            processing_times = {
                f"M{int(item['machine']) + 1:02d}": float(item["processing"])
                for item in alternatives
            }
            operations.append(
                Operation(
                    operation_id=f"B{job_index:02d}-O{sequence:02d}",
                    job_id=f"B{job_index:02d}",
                    sequence=sequence,
                    operation_name=f"Operation {sequence}",
                    family="Benchmark",
                    processing_times=processing_times,
                )
            )
        jobs.append(
            Job(
                job_id=f"B{job_index:02d}",
                product_family="Benchmark",
                release_time=0.0,
                due_date=1000.0,
                operations=tuple(operations),
            )
        )
    return Scenario(
        name=name or f"Brandimarte {path.stem.upper()} public FJSP benchmark",
        horizon=1000.0,
        jobs=tuple(jobs),
        machines=machines,
        setup_times={("Benchmark", "Benchmark"): 0.0},
        seed=0,
    )


def load_brandimarte_mk01(path: Path) -> Scenario:
    """Backward-compatible loader for the MK01 benchmark."""

    return load_brandimarte_instance(path, name="Brandimarte MK01 public FJSP benchmark")


def load_brandimarte_metadata(path: Path) -> dict[str, dict[str, object]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    return {str(item["name"]): item for item in payload}


def load_brandimarte_set(directory: Path, names: tuple[str, ...] = tuple(f"mk{index:02d}" for index in range(1, 11))) -> dict[str, Scenario]:
    return {
        name: load_brandimarte_instance(directory / f"{name}.json")
        for name in names
        if (directory / f"{name}.json").exists()
    }
