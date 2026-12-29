from __future__ import annotations

import argparse
from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from fjsp_opt.evaluation import run_public_benchmark_suite


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate Hybrid-SA on Brandimarte MK01-MK10")
    parser.add_argument("--iterations", type=int, default=300)
    parser.add_argument("--restarts", type=int, default=1)
    parser.add_argument("--seeds", type=int, default=3)
    parser.add_argument("--output", type=Path, default=PROJECT_ROOT / "outputs/public_benchmark.csv")
    args = parser.parse_args()
    directory = PROJECT_ROOT / "src/fjsp_opt/benchmark_data/brandimarte"
    seeds = tuple(52026 + offset for offset in range(args.seeds))
    frame = run_public_benchmark_suite(
        directory,
        directory / "instances.json",
        seed=seeds,
        heuristic_iterations=args.iterations,
        heuristic_restarts=args.restarts,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(args.output, index=False)
    print(frame.groupby("instance")["gap_vs_known_pct"].agg(["mean", "min", "max"]).to_string())
    print(f"Wrote {args.output.resolve()}")


if __name__ == "__main__":
    main()
