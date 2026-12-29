from __future__ import annotations

import json
from pathlib import Path
from typing import Any


DEFAULT_CONFIG: dict[str, Any] = {
    "seed": 2026,
    "output": "outputs",
    "job_count": 12,
    "planning_horizon": 720.0,
    "due_date_start": 550.0,
    "iterations": 600,
    "restarts": 1,
    "local_search_rounds": 3,
    "use_gaps": True,
    "enforce_horizon": False,
    "robustness_seed_count": 5,
    "robustness_iterations": 600,
    "robustness_restarts": 1,
    "sensitivity_iterations": 300,
    "ablation_iterations": 250,
    "scale_iterations": 180,
    "scale_seed_count": 2,
    "weight_iterations": 250,
    "public_iterations": 300,
    "public_restarts": 1,
    "public_benchmark": True,
    "objective_weights": {
        "total_tardiness": 10.0,
        "makespan": 0.50,
        "total_flow_time": 0.15,
        "total_setup_time": 0.10,
        "overtime": 8.00,
        "capacity_overload": 12.00
    },
}


def load_config(path: Path | None) -> dict[str, Any]:
    config = dict(DEFAULT_CONFIG)
    if path is not None and path.exists():
        loaded = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(loaded, dict):
            raise ValueError("config file must contain a JSON object")
        unknown = set(loaded) - set(config)
        if unknown:
            raise ValueError(f"unknown config keys: {sorted(unknown)}")
        config.update(loaded)
    return config
