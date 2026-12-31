import pandas as pd

from fjsp_opt.aps_constraints import with_material_release, with_shift_breaks
from fjsp_opt.data import build_scenario
from fjsp_opt.dynamic import add_machine_breakdown, schedule_stability
from fjsp_opt.greedy_aps import greedy_aps_schedule
from fjsp_opt.metrics import calculate_metrics
from fjsp_opt.order_adapter import orders_to_scenario
from fjsp_opt.scheduler import dispatch_schedule


def test_shift_and_material_constraints():
    scenario = build_scenario(job_count=4)
    shifted = with_shift_breaks(scenario)
    assert any((120.0, 135.0) in m.maintenance_windows for m in shifted.machines)
    delayed = with_material_release(scenario, {"J01": 500.0})
    assert delayed.job_map["J01"].release_time == 500.0


def test_greedy_schedule_is_complete_and_feasible():
    scenario = build_scenario(job_count=6)
    schedule = greedy_aps_schedule(scenario)
    assert len(schedule.operations) == len(scenario.operation_map)
    metrics = calculate_metrics(scenario, schedule)
    assert metrics.makespan > 0
    for job in scenario.jobs:
        ends = [schedule.operations[op.operation_id].end for op in job.operations]
        assert ends == sorted(ends)


def test_breakdown_and_stability():
    scenario = build_scenario(job_count=4)
    before = dispatch_schedule(scenario, rule="EDD")
    disrupted = add_machine_breakdown(scenario, "M01", 100, 60)
    after = dispatch_schedule(disrupted, rule="EDD")
    stability = schedule_stability(before, after)
    assert stability["common_operations"] == len(scenario.operation_map)
    assert stability["max_abs_start_shift_min"] >= 0


def test_order_adapter():
    orders = pd.DataFrame(
        [
            {"order_id": "PO-1", "sku": "SKU-A01", "family": "A", "quantity": 10, "release_week": 36, "due_week": 37},
            {"order_id": "PO-2", "sku": "SKU-B01", "family": "B", "quantity": 8, "release_week": 37, "due_week": 38},
        ]
    )
    scenario, mapping = orders_to_scenario(orders)
    assert len(scenario.jobs) == 2
    assert set(mapping.values()) == {"PO-1", "PO-2"}
    schedule = greedy_aps_schedule(scenario)
    assert len(schedule.operations) == len(scenario.operation_map)
