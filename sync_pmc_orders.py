from __future__ import annotations

import argparse
import shutil
from pathlib import Path

import pandas as pd

REQUIRED_COLUMNS = {
    "order_id",
    "sku",
    "family",
    "quantity",
    "release_week",
    "due_week",
    "priority",
    "route_id",
}


def main() -> None:
    parser = argparse.ArgumentParser(description="Sync PMC production orders into FJSP data/")
    parser.add_argument("--orders", required=True, help="Path to PMC aps_production_orders CSV")
    parser.add_argument("--arrivals", help="Optional component arrivals CSV")
    parser.add_argument("--kitting", help="Optional order-level kitting CSV")
    args = parser.parse_args()

    root = Path(__file__).resolve().parent
    data_dir = root / "data"
    data_dir.mkdir(exist_ok=True)

    orders_path = Path(args.orders)
    orders = pd.read_csv(orders_path)
    missing = REQUIRED_COLUMNS - set(orders.columns)
    if missing:
        raise ValueError(f"PMC order file missing columns: {sorted(missing)}")
    if orders.empty or (orders["quantity"] <= 0).any():
        raise ValueError("PMC order file contains invalid quantities")

    target = data_dir / "integrated_production_orders.csv"
    shutil.copyfile(orders_path, target)
    print(f"Synced {len(orders)} orders to {target}")

    if args.arrivals:
        arrivals_path = Path(args.arrivals)
        arrivals_target = data_dir / "component_arrivals.csv"
        shutil.copyfile(arrivals_path, arrivals_target)
        print(f"Synced component arrivals to {arrivals_target}")

    if args.kitting:
        kitting_path = Path(args.kitting)
        kitting_target = data_dir / "order_kitting.csv"
        shutil.copyfile(kitting_path, kitting_target)
        print(f"Synced order kitting to {kitting_target}")


if __name__ == "__main__":
    main()
