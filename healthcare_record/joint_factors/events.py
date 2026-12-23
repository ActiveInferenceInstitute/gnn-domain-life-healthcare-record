"""Shared observation-level lineage contract for clinical and phenotype adapters."""

from collections import defaultdict
from datetime import datetime, timezone
from . import digest, canonical, require


def timestamp(t):
    stamp = datetime.fromisoformat(t)
    require(stamp.tzinfo is not None, "Timestamp requires an offset")
    return stamp.astimezone(timezone.utc)


def event_id(dataset, subject, taxon, source, component):
    return digest(canonical([dataset, subject, taxon, source, component]).encode())


def reconcile(packet, asof=None):
    """Resolve explicit revisions, echoes and shared lineage before constructing factors."""
    require(
        packet["schema_version"] == 2 and packet["subject_id"] and packet["taxon_id"],
        "Invalid packet header",
    )
    rows = packet["findings"]
    indexed = {}
    active = set()
    ignored = []
    for row in rows:
        key = row["id"]
        require(key and key not in indexed, "Duplicate finding identity")
        require(
            row["subject_id"] == packet["subject_id"]
            and row["taxon_id"] == packet["taxon_id"],
            "Mismatched evidence scope",
        )
        require(
            row["channel"] in ("record", "phenotype")
            and row["term_id"]
            and row["event_id"]
            and isinstance(row["evidence_ids"], list)
            and row["evidence_ids"]
            and all(isinstance(x, str) and x for x in row["evidence_ids"]),
            "Missing evidence identity",
        )
        require(
            row["status"]
            in (
                "present",
                "excluded",
                "measured",
                "uncertain",
                "unobserved",
                "retracted",
                "missing",
            ),
            "Unknown assertion",
        )
        indexed[key] = row
        t = timestamp(row["recorded_at"])
        effective = timestamp(row["effective_at"])
        if row.get("derived") or (asof and max(effective, t) > timestamp(asof)):
            ignored.append(key)
        else:
            active.add(key)
    eligible = active.copy()
    for key in sorted(eligible):
        row = indexed[key]
        if prior := row.get("supersedes"):
            require(
                prior in eligible
                and indexed[prior]["event_id"] == row["event_id"]
                and indexed[prior]["term_id"] == row["term_id"]
                and timestamp(row["recorded_at"])
                > timestamp(indexed[prior]["recorded_at"]),
                "Invalid correction chain",
            )
            active.discard(prior)
            ignored.append(prior)
        if row["status"] in ("uncertain", "unobserved", "retracted"):
            active.discard(key)
            ignored.append(key)
    # A retraction remains a tombstone for its connected source component.
    # An explicit new version may supersede that retraction.
    invalidated = {k for k in eligible if indexed[k]["status"] == "retracted"}
    for k in eligible:
        invalidated.discard(indexed[k].get("supersedes"))
    active.update(invalidated)
    # Source tokens describe a measurement, not a paper or panel as a whole.
    owner = {}
    parent = {x: x for x in active}

    def root(x):
        while x != parent[x]:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for key in sorted(active):
        row = indexed[key]
        for token in [*row["evidence_ids"], row["event_id"]]:
            parent[root(key)] = root(owner.setdefault(token, key))
    groups = defaultdict(list)
    for key in sorted(active):
        groups[root(key)].append(indexed[key])
    accepted = []
    conflicts = []
    for group in groups.values():
        if any(x["id"] in invalidated for x in group):
            ignored.extend(x["id"] for x in group)
            continue
        identities = {
            canonical(
                [
                    x["term_id"],
                    timestamp(x["effective_at"]).isoformat(),
                    x["status"],
                    x.get("value"),
                    x.get("unit"),
                    x.get("comparator"),
                ]
            )
            for x in group
        }
        if len(identities) > 1:
            conflicts.append([x["id"] for x in group])
            continue
        ordered = sorted(group, key=lambda x: (x["channel"] != "record", x["id"]))
        accepted.append(
            ordered[0]
            | {"evidence_ids": sorted({e for x in group for e in x["evidence_ids"]})}
        )
        ignored.extend(x["id"] for x in ordered[1:])
    return {
        "accepted": sorted(
            accepted, key=lambda x: (timestamp(x["effective_at"]), x["id"])
        ),
        "ignored": sorted(set(ignored)),
        "conflicts": conflicts,
    }
