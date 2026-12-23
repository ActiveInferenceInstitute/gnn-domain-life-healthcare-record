"""Compile, render or execute a standalone GNN probabilistic-fields document."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess

from . import read_document, render_document, write_document


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="operation", required=True)
    for operation, source in (
        ("compile", "json_cases"),
        ("render", "gnn"),
        ("execute", "gnn"),
    ):
        child = commands.add_parser(operation)
        child.add_argument(source, type=Path)
        child.add_argument("output", type=Path)
        if operation == "execute":
            child.add_argument(
                "--project",
                type=Path,
                default=Path(__file__).resolve().parent.parent / "native",
            )
    args = parser.parse_args()
    if args.operation == "compile":
        cases = json.loads(args.json_cases.read_bytes())
        args.output.write_text(write_document(cases), encoding="utf-8")
        return 0
    raw = args.gnn.read_bytes()
    program = render_document(raw)
    args.output.write_bytes(program)
    if args.operation == "render":
        return 0
    result = subprocess.run(
        [
            "julia",
            "--startup-file=no",
            f"--project={args.project.resolve()}",
            args.output.resolve(),
        ],
        env=os.environ | {"JULIA_LOAD_PATH": "@:@stdlib", "JULIA_PKG_OFFLINE": "true"},
        text=True,
        stdout=subprocess.PIPE,
        check=True,
        timeout=300,
    )
    receipt = json.loads(result.stdout)
    cases = read_document(raw)
    if receipt["source_sha256"] != sha256(raw).hexdigest() or [
        (r["id"], r["family"]) for r in receipt["results"]
    ] != [(c["id"], c["family"]) for c in cases]:
        raise ValueError("Unexpected native result bindings")
    manifest = args.project / "Manifest.toml"
    receipt["manifest_sha256"] = sha256(manifest.read_bytes()).hexdigest()
    receipt["julia_sha256"] = sha256(program).hexdigest()
    print(json.dumps(receipt, indent=2, allow_nan=False))
    for case, row in zip(cases, receipt["results"], strict=True):
        if row["status"] in {"error", "unsupported"}:
            return 2
        if row["status"] == "constraint" and row["holds"] is not case.get(
            "metadata", {}
        ).get("expect_constraint", True):
            return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
