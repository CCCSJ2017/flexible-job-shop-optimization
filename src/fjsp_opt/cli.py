from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .config import load_config
from .data import build_scenario
from .metrics import resolve_weights
from .optimizer import optimize_schedule
from .report import run_report
from .scheduler import dispatch_schedule


PROJECT_ROOT = Path(__file__).resolve().parents[2]


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="柔性车间智能排产优化项目")
    parser.add_argument("--config", type=Path, default=PROJECT_ROOT / "project_config.json")
    parser.add_argument("--output", default=None, help="输出目录")
    parser.add_argument("--seed", type=int, default=None, help="随机种子")
    parser.add_argument("--job-count", type=int, default=None, help="主场景工件数量")
    parser.add_argument("--iterations", type=int, default=None, help="主优化迭代次数")
    parser.add_argument("--restarts", type=int, default=None, help="主优化重启次数")
    parser.add_argument("--local-search-rounds", type=int, default=None, help="局部搜索轮数")
    parser.add_argument("--no-gaps", action="store_true", help="关闭空闲段插入解码")
    parser.add_argument("--enforce-horizon", action="store_true", help="将设备可用终点作为硬约束校验")
    parser.add_argument("--robustness-seeds", type=int, default=None, help="稳健性实验种子数量")
    parser.add_argument("--robustness-iterations", type=int, default=None, help="稳健性实验迭代次数")
    parser.add_argument("--robustness-restarts", type=int, default=None, help="稳健性实验重启次数")
    parser.add_argument("--sensitivity-iterations", type=int, default=None)
    parser.add_argument("--ablation-iterations", type=int, default=None)
    parser.add_argument("--scale-iterations", type=int, default=None)
    parser.add_argument("--scale-seeds", type=int, default=None)
    parser.add_argument("--weight-iterations", type=int, default=None)
    parser.add_argument("--public-iterations", type=int, default=None)
    parser.add_argument("--public-restarts", type=int, default=None)
    parser.add_argument("--no-public-benchmark", action="store_true", help="跳过 Brandimarte 公共基准")
    args = parser.parse_args(argv)
    config = load_config(args.config)
    for key in (
        "output",
        "seed",
        "job_count",
        "iterations",
        "restarts",
        "local_search_rounds",
        "robustness_seed_count",
        "robustness_iterations",
        "robustness_restarts",
        "sensitivity_iterations",
        "ablation_iterations",
        "scale_iterations",
        "scale_seed_count",
        "weight_iterations",
        "public_iterations",
        "public_restarts",
    ):
        argument_name = key.replace("_count", "-seeds").replace("_", "-")
        value = getattr(args, key.replace("robustness_seed_count", "robustness_seeds").replace("scale_seed_count", "scale_seeds"), None)
        if value is not None:
            config[key] = value
    if args.no_gaps:
        config["use_gaps"] = False
    if args.enforce_horizon:
        config["enforce_horizon"] = True
    if args.no_public_benchmark:
        config["public_benchmark"] = False

    output_dir = PROJECT_ROOT / (config.get("output") or "outputs")
    scenario = build_scenario(
        seed=config["seed"],
        job_count=config["job_count"],
        horizon=config["planning_horizon"],
        due_date_start=config["due_date_start"],
    )
    baselines = {
        "FCFS": dispatch_schedule(scenario, rule="FCFS", use_gaps=config["use_gaps"]),
        "SPT": dispatch_schedule(scenario, rule="SPT", use_gaps=config["use_gaps"]),
        "EDD": dispatch_schedule(scenario, rule="EDD", use_gaps=config["use_gaps"]),
    }
    optimized = optimize_schedule(
        scenario,
        seed=config["seed"],
        iterations=config["iterations"],
        restarts=config["restarts"],
        weights=resolve_weights(config["objective_weights"]),
        use_gaps=config["use_gaps"],
        local_search_rounds=config["local_search_rounds"],
    )
    result = run_report(
        scenario=scenario,
        baselines=baselines,
        optimized=optimized,
        output_dir=output_dir,
        seed=config["seed"],
        robustness_seed_count=config["robustness_seed_count"],
        robustness_iterations=config["robustness_iterations"],
        robustness_restarts=config["robustness_restarts"],
        local_search_rounds=config["local_search_rounds"],
        use_gaps=config["use_gaps"],
        sensitivity_iterations=config["sensitivity_iterations"],
        ablation_iterations=config["ablation_iterations"],
        scale_iterations=config["scale_iterations"],
        scale_seed_count=config["scale_seed_count"],
        weight_iterations=config["weight_iterations"],
        public_iterations=config["public_iterations"],
        public_restarts=config["public_restarts"],
        weights=resolve_weights(config["objective_weights"]),
        enforce_horizon=config["enforce_horizon"],
        config=config,
        public_benchmark_enabled=config["public_benchmark"],
    )
    print("Flexible job-shop scheduling project complete")
    print(f"Output directory: {output_dir.resolve()}")
    for key, value in result["headline"].items():
        print(f"{key}: {value}")


if __name__ == "__main__":
    main()
