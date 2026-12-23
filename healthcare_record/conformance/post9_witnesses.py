"""Offline admission of the exact positive witnesses qualified in Post9."""

import json
from pathlib import Path

from . import VALIDATOR, canonical, digest


LEDGERS = {
    "R4": (
        "core/R4-trials.json",
        "b06e81c0de6b18c718587dce7a3d3420a47e1f6b9ca6ee55a0a2fe08fa83cfef",
    ),
    "R5": (
        "core/R5-trials.json",
        "c689a47a84c396b153749e48b6c9f3ad6470fd9a39e7210024f530619de9c080",
    ),
    "USCore": (
        "uscore/USCore-trials.json",
        "265728e21a8afb100c0ed735b1a5ce476e300f19979870e14da6e1292f0b446b",
    ),
}


def read_published_witnesses(directory, suite):
    """Read the exact release ledger for the selected suite."""
    if suite not in LEDGERS:
        raise ValueError("No Post9 published witnesses for this suite")
    return read_verified_ledger(directory, suite, LEDGERS[suite])


def read_verified_ledger(directory, suite, ledger, *, scope_body=False):
    name, content_hash = ledger
    source = (Path(directory) / name).read_bytes()
    if digest(source) != content_hash:
        raise ValueError("Unexpected published witness ledger")
    rows = json.loads(source)
    if scope_body:
        if (
            rows["schema"] != "gnn-post11-profile-trials/v1"
            or rows["suite"] != suite
            or rows["scope"] != "base"
        ):
            raise ValueError("Unexpected versioned base witness scope")
        rows = rows["rows"]
    witnesses = []
    for trial in rows:
        if trial["status"] != "verified":
            continue
        expected = trial["positive_receipt"]
        body = {k: v for k, v in expected.items() if k != "receipt_sha256"}
        if (
            trial["suite"] != suite
            or expected["suite"] != suite
            or expected["status"] != "conformant"
            or expected["validator_sha256"] != VALIDATOR
            or expected["source_sha256"] != digest(canonical(trial["witness"]))
            or expected["receipt_sha256"] != digest(canonical(body))
        ):
            raise ValueError("Inconsistent published witness ledger")
        witnesses.append(expected)
    return witnesses


def require_published_witness(raw, receipt, profiles, witnesses):
    """Accept a positive pair member only with its original bytes and scope."""
    source_hash = digest(raw)
    profile_list = sorted(set(profiles))
    supplied_receipt = canonical(receipt)
    for expected in witnesses:
        if (
            expected["source_sha256"] == source_hash
            and expected["profiles"] == profile_list
            and canonical(expected) == supplied_receipt
        ):
            return expected["receipt_sha256"]
    raise ValueError("Source, receipt, or profiles do not match a qualified witness")
