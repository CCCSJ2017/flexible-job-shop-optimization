from __future__ import annotations

import pandas as pd

from fjsp_opt.data import build_scenario
from fjsp_opt.greedy_aps import greedy_aps_schedule, tune_greedy_aps
from fjsp_opt.v2_2 import merge_kitting_into_orders, validate_kitting_orders


def test_tuned_greedy_accepts_material_release() -> None:
    scenario = build_scenario(seed=2026, job_count=4)
    material = {job.job_id: 500.0 for job in scenario.jobs}
    schedule, _, rows = tune_greedy_aps(scenario, material_release=material)
    assert schedule.operations
    assert all(row["material_constrained"] for row in rows)
    delayed = greedy_aps_schedule(scenario, material_release=material)
    assert delayed.name == "Greedy-APS"


def test_kitting_contract_and_merge() -> None:
    orders = pd.DataFrame(
        {
            "order_id": ["PO1"],
            "sku": ["A"],
            "family": ["A"],
            "quantity": [10],
            "release_week": [37],
            "due_week": [38],
            "priority": ["normal"],
            "route_id": ["ROUTE-A"],
            "kitting_ready_week": [37],
        }
    )
    kitting = pd.DataFrame(
        {
            "order_id": ["PO1"],
            "kitting_ready_week": [39],
            "kitting_status": ["future_arrival"],
        }
    )
    merged = merge_kitting_into_orders(orders, kitting)
    assert merged.loc[0, "kitting_ready_week"] == 39
    assert validate_kitting_orders(merged) == []
    bad = merged.copy()
    bad.loc[0, "kitting_ready_week"] = 30
    assert validate_kitting_orders(bad)
