from __future__ import annotations

from collections import defaultdict
from .schemas import Operation, Scenario, Schedule, ScheduledOperation


def _calendar_fit(machine: Machine, earliest: float, duration: float) -> float:
    start = max(earliest, machine.availability_start)
    while True:
        moved = False
        for window_start, window_end in machine.maintenance_windows:
            if start + duration <= window_start or start >= window_end:
                continue
            start = window_end
            moved = True
            break
        if not moved:
            break
    return start


def _setup_time(scenario: Scenario, previous_family: str | None, current_family: str) -> float:
    if previous_family is None:
        return 0.0
    return float(scenario.setup_times.get((previous_family, current_family), 0.0))


def _ready_operations(
    scenario: Scenario,
    remaining: set[str],
    scheduled: dict[str, ScheduledOperation],
) -> list[Operation]:
    operation_map = scenario.operation_map
    ready: list[Operation] = []
    for operation_id in remaining:
        operation = operation_map[operation_id]
        if operation.sequence == 1:
            ready.append(operation)
            continue
        predecessor_id = f"{operation.job_id}-O{operation.sequence - 1:02d}"
        if predecessor_id in scheduled:
            ready.append(operation)
    return ready


def _place_operation(
    scenario: Scenario,
    operation: Operation,
    machine_id: str,
    scheduled: dict[str, ScheduledOperation],
    machine_end: dict[str, float],
    machine_last_family: dict[str, str | None],
) -> ScheduledOperation:
    machine = scenario.machine_map[machine_id]
    if machine_id not in operation.processing_times:
        raise ValueError(f"{operation.operation_id} cannot run on {machine_id}")
    predecessor_end = 0.0
    if operation.sequence > 1:
        predecessor_id = f"{operation.job_id}-O{operation.sequence - 1:02d}"
        predecessor_end = scheduled[predecessor_id].end
    job = scenario.job_map[operation.job_id]
    process_time = float(operation.processing_times[machine_id])
    setup_time = _setup_time(scenario, machine_last_family[machine_id], operation.family)
    earliest = max(predecessor_end, machine_end[machine_id], job.release_time)
    setup_start = _calendar_fit(machine, earliest, setup_time + process_time)
    start = setup_start + setup_time
    end = start + process_time
    placed = ScheduledOperation(
        operation_id=operation.operation_id,
        job_id=operation.job_id,
        sequence=operation.sequence,
        operation_name=operation.operation_name,
        product_family=job.product_family,
        machine_id=machine_id,
        setup_start=setup_start,
        start=start,
        end=end,
        setup_time=setup_time,
        processing_time=process_time,
    )
    scheduled[operation.operation_id] = placed
    machine_end[machine_id] = end
    machine_last_family[machine_id] = operation.family
    return placed


def _place_operation_with_gap_insertion(
    scenario: Scenario,
    operation: Operation,
    machine_id: str,
    scheduled: dict[str, ScheduledOperation],
    machine_sequences: dict[str, list[ScheduledOperation]],
) -> ScheduledOperation:
    """Place an operation in the earliest compatible machine gap.

    Already scheduled operations are never shifted. An insertion is accepted
    only when it fits before the next operation and preserves that operation's
    sequence-dependent setup requirement. This keeps the decoder incremental
    while using idle time created by job precedence or maintenance windows.
    """

    machine = scenario.machine_map[machine_id]
    if machine_id not in operation.processing_times:
        raise ValueError(f"{operation.operation_id} cannot run on {machine_id}")
    job = scenario.job_map[operation.job_id]
    process_time = float(operation.processing_times[machine_id])
    predecessor_end = 0.0
    if operation.sequence > 1:
        predecessor_id = f"{operation.job_id}-O{operation.sequence - 1:02d}"
        predecessor_end = scheduled[predecessor_id].end

    sequence = machine_sequences[machine_id]
    candidates: list[tuple[float, int, ScheduledOperation]] = []
    for position in range(len(sequence) + 1):
        previous = sequence[position - 1] if position else None
        following = sequence[position] if position < len(sequence) else None
        previous_family = previous.product_family if previous else None
        setup_time = _setup_time(scenario, previous_family, operation.family)
        earliest = max(
            predecessor_end,
            previous.end if previous else machine.availability_start,
            job.release_time,
        )
        setup_start = _calendar_fit(machine, earliest, setup_time + process_time)
        start = setup_start + setup_time
        end = start + process_time
        if following is not None:
            if end > following.setup_start + 1e-8:
                continue
            expected_following_setup = _setup_time(
                scenario,
                operation.family,
                following.product_family,
            )
            if abs(expected_following_setup - following.setup_time) > 1e-8:
                continue
        placed = ScheduledOperation(
            operation_id=operation.operation_id,
            job_id=operation.job_id,
            sequence=operation.sequence,
            operation_name=operation.operation_name,
            product_family=job.product_family,
            machine_id=machine_id,
            setup_start=setup_start,
            start=start,
            end=end,
            setup_time=setup_time,
            processing_time=process_time,
        )
        candidates.append((end, position, placed))

    if not candidates:
        raise ValueError(f"No feasible insertion position for {operation.operation_id} on {machine_id}")
    _, position, placed = min(candidates, key=lambda item: (item[0], item[1]))
    sequence.insert(position, placed)
    scheduled[operation.operation_id] = placed
    return placed


def schedule_in_order(
    scenario: Scenario,
    job_order: list[str],
    machine_choices: dict[str, str],
    name: str = "Priority schedule",
    use_gaps: bool = True,
) -> Schedule:
    """Decode a job permutation and machine choices into a feasible schedule."""

    if len(job_order) != len(scenario.job_map) or set(job_order) != set(scenario.job_map):
        raise ValueError("job_order must contain each job exactly once")
    priority = {job_id: index for index, job_id in enumerate(job_order)}
    remaining = set(scenario.operation_map)
    scheduled: dict[str, ScheduledOperation] = {}
    machine_end = {machine.machine_id: machine.availability_start for machine in scenario.machines}
    machine_last_family: dict[str, str | None] = {machine.machine_id: None for machine in scenario.machines}
    machine_sequences: dict[str, list[ScheduledOperation]] = {
        machine.machine_id: [] for machine in scenario.machines
    }
    while remaining:
        ready = _ready_operations(scenario, remaining, scheduled)
        if not ready:
            raise ValueError("No ready operation found. The route graph may contain a cycle.")
        ready.sort(key=lambda operation: (priority[operation.job_id], operation.sequence, operation.operation_id))
        operation = ready[0]
        machine_id = machine_choices.get(operation.operation_id)
        if machine_id is None:
            machine_id = min(
                operation.eligible_machines,
                key=lambda candidate: operation.processing_times[candidate],
            )
        if use_gaps:
            placed = _place_operation_with_gap_insertion(
                scenario,
                operation,
                machine_id,
                scheduled,
                machine_sequences,
            )
            machine_end[machine_id] = max(machine_end[machine_id], placed.end)
            machine_last_family[machine_id] = placed.product_family
        else:
            _place_operation(
                scenario,
                operation,
                machine_id,
                scheduled,
                machine_end,
                machine_last_family,
            )
        remaining.remove(operation.operation_id)
    return Schedule(name=name, operations=scheduled)


def _estimate_end(
    scenario: Scenario,
    operation: Operation,
    machine_id: str,
    scheduled: dict[str, ScheduledOperation],
    machine_end: dict[str, float],
    machine_last_family: dict[str, str | None],
) -> tuple[float, float, float, float]:
    predecessor_end = 0.0
    if operation.sequence > 1:
        predecessor_end = scheduled[f"{operation.job_id}-O{operation.sequence - 1:02d}"].end
    job = scenario.job_map[operation.job_id]
    process_time = operation.processing_times[machine_id]
    setup = _setup_time(scenario, machine_last_family[machine_id], operation.family)
    earliest = max(predecessor_end, machine_end[machine_id], job.release_time)
    setup_start = _calendar_fit(scenario.machine_map[machine_id], earliest, setup + process_time)
    return setup_start, setup, process_time, setup_start + setup + process_time


def dispatch_schedule(scenario: Scenario, rule: str = "EDD", use_gaps: bool = True) -> Schedule:
    """Build a feasible schedule with a classical dispatching rule."""

    if rule not in {"FCFS", "SPT", "EDD"}:
        raise ValueError("rule must be FCFS, SPT, or EDD")
    remaining = set(scenario.operation_map)
    scheduled: dict[str, ScheduledOperation] = {}
    machine_end = {machine.machine_id: machine.availability_start for machine in scenario.machines}
    machine_last_family: dict[str, str | None] = {machine.machine_id: None for machine in scenario.machines}
    machine_sequences: dict[str, list[ScheduledOperation]] = {
        machine.machine_id: [] for machine in scenario.machines
    }
    while remaining:
        ready = _ready_operations(scenario, remaining, scheduled)

        def operation_key(operation: Operation) -> tuple:
            job = scenario.job_map[operation.job_id]
            if rule == "FCFS":
                return (job.release_time, job.job_id, operation.sequence)
            if rule == "SPT":
                return (min(operation.processing_times.values()), job.due_date, job.job_id, operation.sequence)
            return (job.due_date, job.release_time, job.job_id, operation.sequence)

        operation = min(ready, key=operation_key)
        machine_candidates: list[tuple[float, str]] = []
        for machine_id in operation.eligible_machines:
            _, setup, process, end = _estimate_end(
                scenario, operation, machine_id, scheduled, machine_end, machine_last_family
            )
            if rule == "SPT":
                score = process + 0.15 * setup
            elif rule == "EDD":
                score = end
            else:
                score = end + 0.05 * setup
            machine_candidates.append((score, machine_id))
        machine_id = min(machine_candidates)[1]
        if use_gaps:
            placed = _place_operation_with_gap_insertion(
                scenario,
                operation,
                machine_id,
                scheduled,
                machine_sequences,
            )
            machine_end[machine_id] = max(machine_end[machine_id], placed.end)
            machine_last_family[machine_id] = machine_sequences[machine_id][-1].product_family
        else:
            _place_operation(
                scenario,
                operation,
                machine_id,
                scheduled,
                machine_end,
                machine_last_family,
            )
        remaining.remove(operation.operation_id)
    return Schedule(name=rule, operations=scheduled)


def validate_schedule(
    scenario: Scenario,
    schedule: Schedule,
    enforce_horizon: bool = False,
) -> list[str]:
    """Validate structural, routing, calendar and machine-capacity constraints.

    Overtime remains a supported soft constraint and is therefore reported by
    the metrics layer instead of making a schedule invalid here.
    """

    messages: list[str] = []
    operation_map = scenario.operation_map
    if set(schedule.operations) != set(operation_map):
        missing = sorted(set(operation_map) - set(schedule.operations))
        extra = sorted(set(schedule.operations) - set(operation_map))
        messages.append(f"operation set mismatch missing={missing} extra={extra}")
        return messages
    for job in scenario.jobs:
        for operation in job.operations:
            current = schedule.operations[operation.operation_id]
            tolerance = 1e-8
            if current.setup_start < job.release_time - tolerance:
                messages.append(f"{operation.operation_id} setup starts before release")
            if current.start < job.release_time - tolerance:
                messages.append(f"{operation.operation_id} starts before release")
            if operation.sequence > 1:
                previous_id = f"{job.job_id}-O{operation.sequence - 1:02d}"
                previous = schedule.operations[previous_id]
                if current.setup_start < previous.end - tolerance:
                    messages.append(f"precedence violation {previous_id}->{operation.operation_id}")
            if current.machine_id not in operation.processing_times:
                messages.append(f"{operation.operation_id} assigned to ineligible machine {current.machine_id}")
                continue
            expected_processing = float(operation.processing_times[current.machine_id])
            if abs(current.processing_time - expected_processing) > tolerance:
                messages.append(f"processing time mismatch {operation.operation_id}")
            if current.setup_time < -tolerance or current.processing_time < -tolerance:
                messages.append(f"negative duration {operation.operation_id}")
            if abs(current.setup_start + current.setup_time - current.start) > tolerance:
                messages.append(f"setup interval error {operation.operation_id}")
            if abs(current.start + current.processing_time - current.end) > tolerance:
                messages.append(f"processing interval error {operation.operation_id}")
    by_machine: dict[str, list[ScheduledOperation]] = defaultdict(list)
    for operation in schedule.operations.values():
        if operation.machine_id not in scenario.machine_map:
            messages.append(f"unknown machine {operation.machine_id} for {operation.operation_id}")
            continue
        by_machine[operation.machine_id].append(operation)
        machine = scenario.machine_map[operation.machine_id]
        if operation.setup_start < machine.availability_start - 1e-8:
            messages.append(f"{operation.operation_id} starts before machine availability")
        for window_start, window_end in machine.maintenance_windows:
            if operation.setup_start < window_end - 1e-8 and operation.end > window_start + 1e-8:
                messages.append(f"maintenance overlap {operation.operation_id} on {machine.machine_id}")
        if enforce_horizon and operation.end > machine.availability_end + 1e-8:
            messages.append(f"horizon violation {operation.operation_id} on {machine.machine_id}")
    for machine_id, operations in by_machine.items():
        operations.sort(key=lambda operation: operation.setup_start)
        for previous, current in zip(operations, operations[1:]):
            if current.setup_start < previous.end - 1e-8:
                messages.append(f"machine overlap {machine_id}: {previous.operation_id}->{current.operation_id}")
            expected_setup = scenario.setup_times.get(
                (previous.product_family, current.product_family),
                0.0,
            )
            if abs(current.setup_time - expected_setup) > 1e-8:
                messages.append(
                    f"setup mismatch {machine_id}: {previous.operation_id}->{current.operation_id}"
                )
    return messages

