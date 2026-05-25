#!/usr/bin/env python3
"""Validate that all .yaml.example files parse correctly.

Run from repo root:
    python scripts/validate_yaml_examples.py

Used by CI to catch YAML syntax errors in example configuration files.
"""

import sys
from pathlib import Path

import yaml


def main() -> int:
    repo_root = Path(__file__).resolve().parent.parent
    examples = sorted(repo_root.glob("services/*/*.yaml.example"))

    if not examples:
        print("ERROR: No .yaml.example files found — expected at least 6.")
        return 1

    errors = 0
    for path in examples:
        rel = path.relative_to(repo_root)
        try:
            with open(path) as f:
                data = yaml.safe_load(f)
            if data is None:
                print(f"  WARN  {rel} — empty or all-comments (OK)")
            else:
                print(f"  OK    {rel} — {len(data)} top-level keys")
        except yaml.YAMLError as exc:
            print(f"  FAIL  {rel} — {exc}")
            errors += 1

    print(f"\n{len(examples)} files checked, {errors} errors.")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
