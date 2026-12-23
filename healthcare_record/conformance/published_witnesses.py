"""Resolve archived exact witness ledgers for normal FHIR ingestion."""

from pathlib import Path

from .post9_witnesses import (
    read_published_witnesses as read_post9_witnesses,
    read_verified_ledger,
    require_published_witness,
)

POST10_R4 = (
    (
        "R4-trials.json",
        "4fd70019ab43e9cdcfb48170b9bf20ea14adaabaee5f8d43dd4bc68ff0613863",
    ),
    (
        "extensions/R4-extensions-trials.json",
        "75036006780253b29e9a2ad0c12d8b0369fedce7fcba74c0ce2000e2c8a791e4",
    ),
)
POST11_BASE = {
    "R4": (
        ("base-R4-live.json", "6470995ac8cb4b1f054af17e4b5abc790a4fb800aa6c02e0317d3a43ea3c7280"),
        ("base-R4-offline.json", "e7954db0a8f3ab9a15a057c2f92d37bd5185902d86251e55a08ac9f7b47f4083"),
    ),
    "R5": (
        ("base-R5-live.json", "e7b6344d8bdc0898e38a5bc218faa8ddc0a72345dcb7185f150d4500533e7f4e"),
        ("base-R5-offline.json", "927734c461f88f6dba073401e20557af3c13658a83234e1868e73de1c7abe2d1"),
    ),
}


def read_published_witnesses(directory, suite):
    directory = Path(directory)
    if any((directory / ledger[0]).is_file() for ledgers in POST11_BASE.values() for ledger in ledgers):
        if suite not in POST11_BASE:
            raise ValueError("No Post11 base witnesses for this suite")
        return [
            row
            for ledger in POST11_BASE[suite]
            for row in read_verified_ledger(directory, suite, ledger, scope_body=True)
        ]
    if not (directory / POST10_R4[0][0]).is_file():
        return read_post9_witnesses(directory, suite)
    if suite != "R4":
        raise ValueError("No Post10 published witnesses for this suite")
    return [
        row
        for ledger in POST10_R4
        for row in read_verified_ledger(directory, suite, ledger)
    ]


__all__ = ["read_published_witnesses", "require_published_witness"]
