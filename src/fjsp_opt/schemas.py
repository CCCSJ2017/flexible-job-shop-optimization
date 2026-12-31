from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Machine:
    machine_id: str
    name: str
    machine_type: str
    availability_start: float
    availability_end: float
    maintenance_windows: tuple[tuple[float, float], ...]


@dataclass(frozen=True)
class Operation:
    operation_id: str
    job_id: str
    sequence: int
    operation_name: str
    family: str
    processing_times: dict[str, float]

    @property
    def eligible_machines(self) -> tuple[str, ...]:
        return tuple(self.processing_times)


@dataclass(frozen=True)
class Job:
    job_id: str
    product_family: str
    release_time: float
    due_date: float
    operations: tuple[Operation, ...]


@dataclass(frozen=True)
class Scenario:
    name: str
    horizon: float
    jobs: tuple[Job, ...]
    machines: tuple[Machine, ...]
    setup_times: dict[tuple[str, str], float]
    seed: int

    def __post_init__(self) -> None:
        if self.horizon <= 0:
            raise ValueError("horizon must be positive")
        if not self.jobs:
            raise ValueError("At least one job is required")
        if not self.machines:
            raise ValueError("At least one machine is required")
        job_ids = [job.job_id for job in self.jobs]
        machine_ids = [machine.machine_id for machine in self.machines]
        if len(job_ids) != len(set(job_ids)):
            raise ValueError("Job IDs must be unique")
        if len(machine_ids) != len(set(machine_ids)):
            raise ValueError("Machine IDs must be unique")
        machine_set = set(machine_ids)
        operation_ids: list[str] = []
        for machine in self.machines:
            if machine.availability_start < 0 or machine.availability_end <= machine.availability_start:
                raise ValueError(f"Invalid availability window for {machine.machine_id}")
            for start, end in machine.maintenance_windows:
                if start < machine.availability_start or end <= start or end > machine.availability_end:
                    raise ValueError(f"Invalid maintenance window for {machine.machine_id}")
        for job in self.jobs:
            # A disrupted order can be released after its original due date;
            # tardiness metrics represent that overdue state.
            if job.release_time < 0 or job.due_date < 0:
                raise ValueError(f"Invalid release or due date for {job.job_id}")
            expected_sequence = list(range(1, len(job.operations) + 1))
            actual_sequence = [operation.sequence for operation in job.operations]
            if actual_sequence != expected_sequence:
                raise ValueError(f"Operation sequence must start at 1 for {job.job_id}")
            for operation in job.operations:
                if operation.job_id != job.job_id:
                    raise ValueError(f"Operation {operation.operation_id} has the wrong job_id")
                if not operation.processing_times:
                    raise ValueError(f"Operation {operation.operation_id} has no eligible machine")
                if any(machine_id not in machine_set for machine_id in operation.processing_times):
                    raise ValueError(f"Operation {operation.operation_id} references an unknown machine")
                if any(value <= 0 for value in operation.processing_times.values()):
                    raise ValueError(f"Operation {operation.operation_id} has non-positive processing time")
                operation_ids.append(operation.operation_id)
        if len(operation_ids) != len(set(operation_ids)):
            raise ValueError("Operation IDs must be unique")
        if any(value < 0 for value in self.setup_times.values()):
            raise ValueError("Setup times must be non-negative")

    @property
    def job_map(self) -> dict[str, Job]:
        return {job.job_id: job for job in self.jobs}

    @property
    def machine_map(self) -> dict[str, Machine]:
        return {machine.machine_id: machine for machine in self.machines}

    @property
    def operation_map(self) -> dict[str, Operation]:
        return {
            operation.operation_id: operation
            for job in self.jobs
            for operation in job.operations
        }


@dataclass(frozen=True)
class ScheduledOperation:
    operation_id: str
    job_id: str
    sequence: int
    operation_name: str
    product_family: str
    machine_id: str
    setup_start: float
    start: float
    end: float
    setup_time: float
    processing_time: float


@dataclass
class Schedule:
    name: str
    operations: dict[str, ScheduledOperation]
    objective: float = 0.0
    trace: list[dict[str, float]] = field(default_factory=list)


@dataclass(frozen=True)
class ScheduleMetrics:
    layout: str
    makespan: float
    total_tardiness: float
    tardy_jobs: int
    max_tardiness: float
    average_flow_time: float
    total_flow_time: float
    total_setup_time: float
    total_processing_time: float
    overtime: float
    capacity_overload: float
    average_machine_utilization: float
    bottleneck_machine: str
    bottleneck_utilization: float
    objective: float

