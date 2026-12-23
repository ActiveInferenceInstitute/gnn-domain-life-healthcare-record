"""Offline validation and snapshot command."""

import argparse
import json
from pathlib import Path
from . import SUITES, snapshot, validate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=["validate", "snapshot"])
    parser.add_argument("suite", choices=SUITES)
    parser.add_argument("source", type=Path)
    parser.add_argument("--cache", required=True, type=Path)
    parser.add_argument("--terminology-dir", type=Path)
    parser.add_argument("--profile", action="append", default=[])
    args = parser.parse_args()
    raw = args.source.read_bytes()
    if args.operation == "snapshot":
        if args.terminology_dir:
            parser.error("Terminology packages are used by validate only")
        if args.profile:
            parser.error("Supply the differential itself for snapshot generation")
        print(json.dumps(snapshot(raw, args.suite, args.cache)))
    else:
        if args.terminology_dir:
            from .terminology import validate_with_terminology

            result = validate_with_terminology(
                raw, args.suite, args.cache, args.terminology_dir, args.profile
            )
        else:
            result = validate(raw, args.suite, args.cache, args.profile)
        print(json.dumps(result))
        if result["status"] != "conformant":
            raise SystemExit(1)


if __name__ == "__main__":
    main()
