"""Canonical production-order adapter shared with the PMC project."""

from __future__ import annotations

import re

import pandas as pd

from .data import _machines, _route_template
from .schemas import Job, Operation, Scenario


WEEK_MINUTES = 450.0


def _safe_id(value: object) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "_", str(value))


def orders_to_scenario(
    orders: pd.DataFrame,
    max_orders: int = 12,
    seed: int = 2026,
    quantity_time_scaling: bool = False,
    standard_batch_size: float = 50.0,
) -> tuple[Scenario, dict[str, str], dict[str, float]]:
    """Convert weekly PMC orders into a finite FJSP batch scenario.

    Each released production order is modeled as one batch job. By default the
    route template time represents a standard batch. When
    ``quantity_time_scaling=True``, duration is scaled by
    ``quantity / standard_batch_size``; this is a transparent synthetic
    capacity model rather than measured unit cycle time.
    """

    if orders.empty:
        raise ValueError("orders must not be empty")
    frame = orders.copy()
    frame = frame.sort_values(["release_week", "due_week", "order_id"]).head(max_orders)
    first_week = float(frame["release_week"].min())
    horizon = float((frame["due_week"].max() - first_week + 3) * WEEK_MINUTES)
    machines = _machines(horizon)
    families = ("A", "B", "C")
    setup_times = {
        (previous, current): (
            2.0 if previous == current else 8.0 + 2.0 * ((ord(current) - ord(previous)) % 3)
        )
        for previous in families
        for current in families
    }

    jobs: list[Job] = []
    job_to_order: dict[str, str] = {}
    material_release_by_job: dict[str, float] = {}
    for index, row in enumerate(frame.itertuples(), start=1):
        job_id = f"IO-{index:02d}"
        order_id = _safe_id(row.order_id)
        family = str(getattr(row, "family", "A"))
        if family not in families:
            family = "A"
        release_week = float(row.release_week)
        kitting_week = release_week
        if hasattr(row, "kitting_ready_week") and pd.notna(row.kitting_ready_week):
            kitting_week = max(release_week, float(row.kitting_ready_week))
        release = max(0.0, (kitting_week - first_week) * WEEK_MINUTES)
        due = max(release + 60.0, (float(row.due_week) - first_week) * WEEK_MINUTES)
        quantity = max(1.0, float(getattr(row, "quantity", standard_batch_size)))
        quantity_factor = (
            max(0.2, quantity / standard_batch_size)
            if quantity_time_scaling
            else 1.0
        )
        route = _route_template(family, 0.0)
        operations = tuple(
            Operation(
                operation_id=f"{job_id}-O{sequence:02d}",
                job_id=job_id,
                sequence=sequence,
                operation_name=name,
                family=family,
                processing_times={
                    machine: float(duration) * quantity_factor
                    for machine, duration in times.items()
                },
            )
            for sequence, (name, times) in enumerate(route, start=1)
        )
        jobs.append(
            Job(
                job_id=job_id,
                product_family=family,
                release_time=release,
                due_date=due,
                operations=operations,
            )
        )
        job_to_order[job_id] = order_id
        material_release_by_job[job_id] = release

    scenario = Scenario(
        name="Integrated PMC-to-APS production orders",
        horizon=horizon,
        jobs=tuple(jobs),
        machines=machines,
        setup_times=setup_times,
        seed=seed,
    )
    return scenario, job_to_order, material_release_by_job
