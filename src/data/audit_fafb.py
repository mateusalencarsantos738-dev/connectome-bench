#!/usr/bin/env python3
"""Run the read-only FAFB v783 audit from the repository root."""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from src.science.audit import audit  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only FAFB v783 data audit")
    parser.add_argument("--manifest", type=Path, default=ROOT / "data/metadata/fafb_v783_manifest.json")
    parser.add_argument("--raw-root", type=Path, default=ROOT / "data/raw")
    parser.add_argument("--contract", type=Path, default=ROOT / "data/metadata/fafb_v783_contract.json")
    args = parser.parse_args()
    try:
        with args.contract.open(encoding="utf-8") as stream:
            metadata = json.load(stream)
    except (OSError, ValueError) as exc:
        print(f"FAIL dataset.contract: cannot load metadata: {type(exc).__name__}: {exc}")
        return 2
    report = audit(args.manifest, args.raw_root, metadata)
    print(report.render())
    return 1 if report.failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
