#!/usr/bin/env python3
"""Read-only exact coverage and pair counts for local FAFB CSVs."""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from src.science.connectivity import analyze  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Exact FAFB coverage and connectivity counts")
    parser.add_argument("--raw-root", type=Path, default=ROOT / "data/raw")
    parser.add_argument("--threshold", type=int, default=5, help="documented FAFB pair threshold")
    args = parser.parse_args()
    result = analyze(args.raw_root / "connections_princeton.csv.gz",
                     args.raw_root / "consolidated_cell_types.csv.gz", args.threshold)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
