"""Dataset inspection script for all FraudShield domains (Phase 3 prerequisite)."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def summarize_csv(path: Path, sample_nrows: int | None = None) -> dict[str, Any]:
    """Return concise schema, row count, null counts, and target balance for a CSV."""
    header_df = pd.read_csv(path, nrows=5)
    df = pd.read_csv(path, nrows=sample_nrows)
    try:
        display_path = str(path.relative_to(PROJECT_ROOT))
    except ValueError:
        display_path = str(path)
    summary: dict[str, Any] = {
        "file": display_path,
        "rows_loaded": int(len(df)),
        "columns": list(header_df.columns),
        "null_columns": {
            col: int(cnt) for col, cnt in df.isna().sum().items() if cnt > 0
        },
    }
    for target_col in ("is_fraud", "isFraud", "Is Fraudulent", "anomaly", "fraud_label"):
        if target_col in df.columns:
            counts = df[target_col].value_counts(dropna=False).to_dict()
            fraud_rate = float(df[target_col].mean()) if len(df) else 0.0
            summary["target_column"] = target_col
            summary["target_counts"] = {str(k): int(v) for k, v in counts.items()}
            summary["fraud_rate"] = round(fraud_rate, 6)
            break
    return summary


def discover_csvs(root: Path, scope: str = "all") -> list[Path]:
    """Find CSV files across data/ and dataset data/."""
    candidates: list[Path] = []
    if scope in ("all", "data"):
        data_dir = root / "data"
        if data_dir.exists():
            candidates.extend(sorted(data_dir.rglob("*.csv")))
    if scope in ("all", "dataset_data"):
        extra_dir = root / "dataset data"
        if extra_dir.exists():
            candidates.extend(sorted(extra_dir.rglob("*.csv")))
    return [p for p in candidates if not p.name.startswith("_")]


def main() -> None:
    parser = argparse.ArgumentParser(description="Inspect FraudShield datasets on disk.")
    parser.add_argument(
        "--scope",
        choices=["all", "data", "dataset_data"],
        default="all",
        help="Which dataset directory to inspect.",
    )
    parser.add_argument(
        "--limit-rows",
        type=int,
        default=None,
        help="Optional max rows per CSV for fast schema checks.",
    )
    args = parser.parse_args()

    csv_files = discover_csvs(PROJECT_ROOT, scope=args.scope)
    if not csv_files:
        print("No CSV datasets found.")
        return

    for csv_path in csv_files:
        info = summarize_csv(csv_path, sample_nrows=args.limit_rows)
        print(f"\n=== {info['file']} ===")
        print(f"  Rows: {info['rows_loaded']:,}")
        print(f"  Columns ({len(info['columns'])}): {info['columns']}")
        if "target_column" in info:
            print(
                f"  Target '{info['target_column']}': {info['target_counts']} "
                f"(fraud_rate={info['fraud_rate']:.4%})"
            )
        if info["null_columns"]:
            print(f"  Nulls: {info['null_columns']}")


if __name__ == "__main__":
    main()
