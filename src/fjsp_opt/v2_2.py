"""v2.2 APS contract, kitting and scale-experiment helpers."""

from __future__ import annotations

import pandas as pd


KITTING_COLUMNS = [
    "order_id",
    "sku",
    "family",
    "quantity",
    "release_week",
    "due_week",
    "priority",
    "route_id",
    "kitting_ready_week",
    "kitting_status",
]


def validate_kitting_orders(orders: pd.DataFrame) -> list[str]:
    required = {
        "order_id",
        "quantity",
        "release_week",
        "due_week",
        "kitting_ready_week",
    }
    missing = required - set(orders.columns)
    if missing:
        return [f"missing columns: {sorted(missing)}"]
    errors = []
    if orders.empty:
        errors.append("order table is empty")
    if orders["order_id"].duplicated().any():
        errors.append("order_id must be unique")
    if (pd.to_numeric(orders["quantity"], errors="coerce") <= 0).any():
        errors.append("quantity must be positive")
    if (
        pd.to_numeric(orders["kitting_ready_week"], errors="coerce")
        < pd.to_numeric(orders["release_week"], errors="coerce")
    ).any():
        errors.append("kitting_ready_week cannot precede release_week")
    if (
        pd.to_numeric(orders["due_week"], errors="coerce")
        < pd.to_numeric(orders["release_week"], errors="coerce")
    ).any():
        errors.append("due_week cannot precede release_week")
    return errors


def merge_kitting_into_orders(
    orders: pd.DataFrame,
    kitting: pd.DataFrame,
) -> pd.DataFrame:
    """Replace simplified kitting weeks with component-allocation results."""

    if kitting.empty:
        return orders.copy()
    kit = kitting[["order_id", "kitting_ready_week", "kitting_status"]].copy()
    base = orders.drop(columns=["kitting_ready_week", "kitting_status"], errors="ignore")
    merged = base.merge(kit, on="order_id", how="left")
    merged["kitting_ready_week"] = merged["kitting_ready_week"].fillna(
        merged["release_week"]
    )
    merged["kitting_status"] = merged["kitting_status"].fillna("not_allocated_default")
    return merged
