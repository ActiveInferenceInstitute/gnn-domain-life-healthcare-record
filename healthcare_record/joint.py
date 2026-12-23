"""Versioned clinical rules, patient partitions, provenance and temporal factors."""

import argparse, json
from collections import defaultdict
from pathlib import Path
from .fields import load, dump
from .bindings import BaseBindings
from .references import audit
from .catalog import read_catalog
from .probability import Inventory
from .joint_factors import digest, canonical, require, write_document
from .joint_factors.events import event_id, reconcile, timestamp

HUMAN = "NCBITaxon:9606"


def schema_dependencies(release):
    """One disposition per catalog element, including absent and sliced elements."""
    inv = Inventory(read_catalog(release))
    for canonical_id, definition in inv.definitions.items():
        for element, field in definition["fields"].items():
            meta = inv.metadata(canonical_id, element, field)
            links = {
                k: meta[k]
                for k in [
                    "parent_field_id",
                    "content_reference",
                    "constraints",
                    "slicing",
                    "slice",
                    "binding",
                    "min",
                    "max",
                    "branch_types",
                ]
                if meta[k] is not None
            }
            if meta["max"] == 0 or meta["fixed"] or meta["pattern"]:
                disposition = "constraint"
            elif "Reference" in meta["branch_types"]:
                disposition = "reference"
            elif meta["parent_field_id"] is None or meta["branch_types"] in (
                ["BackboneElement"],
                ["Element"],
            ):
                disposition = "structural"
            else:
                disposition = "context_required"
            yield dict(
                field_id=meta["field_id"],
                definition=canonical_id,
                element=element,
                disposition=disposition,
                links=links,
            )


def ingest(
    raw,
    release,
    format="json",
    *,
    receipt=None,
    suite=None,
    profiles=(),
    terminology_dir=None,
    published_witness_dir=None,
    synthetic=False,
):
    if format == "ndjson":
        records = [
            load(line, preserve_numbers=True)
            for line in raw.splitlines()
            if line.strip()
        ]
        require(records, "No NDJSON records")
        record = {
            "resourceType": "Bundle",
            "type": "collection",
            "entry": [{"resource": r} for r in records],
        }
    else:
        require(format == "json", "Unknown format")
        record = load(raw, preserve_numbers=True)
    require(release in ("R4", "R5"), "Unknown release")
    if synthetic:
        require(
            not receipt and terminology_dir is None and published_witness_dir is None,
            "No receipt or terminology override in synthetic mode",
        )
        proof = None
    else:
        from .conformance import require_conformant

        guide = suite or release
        require(
            ("R5" if guide == "R5" else "R4") == release, "Profile and release disagree"
        )
        require(
            terminology_dir is None or published_witness_dir is None,
            "Choose either a terminology pack or a published witness ledger",
        )
        if terminology_dir is not None:
            from .conformance.terminology import require_conformant_with_terminology

        if published_witness_dir is not None:
            from .conformance.published_witnesses import (
                read_published_witnesses,
                require_published_witness,
            )

            witnesses = read_published_witnesses(published_witness_dir, guide)

        def admit(record_bytes, outcome):
            if published_witness_dir is not None:
                return require_published_witness(
                    record_bytes, outcome, profiles, witnesses
                )
            if terminology_dir is not None:
                return require_conformant_with_terminology(
                    record_bytes, outcome, guide, terminology_dir, profiles
                )
            return require_conformant(record_bytes, outcome, guide, profiles)

        if format == "ndjson":
            lines = [l for l in raw.splitlines() if l.strip()]
            require(
                isinstance(receipt, list) and len(lines) == len(receipt),
                "Per-resource receipts required",
            )
            proof = digest(
                canonical([admit(l, r) for l, r in zip(lines, receipt)]).encode()
            )
        else:
            require(isinstance(receipt, dict), "Validation receipt required")
            proof = admit(raw, receipt)
    rows = BaseBindings(read_catalog(release)).annotate(record)
    references = audit(record, rows)
    entries = (
        record["entry"]
        if record["resourceType"] == "Bundle"
        else [{"resource": record}]
    )
    people = {}
    aliases = {}
    resources = []
    for i, e in enumerate(entries):
        r = e.get("resource")
        if not r:
            continue
        uid = r["resourceType"] + "/" + r["id"] if r.get("id") else e.get("fullUrl")
        ptr = f"/entry/{i}/resource" if record["resourceType"] == "Bundle" else ""
        if uid:
            for alias in {uid, e.get("fullUrl")} - {None}:
                require(alias not in aliases, "Ambiguous resource identity")
                aliases[alias] = uid
            if r["resourceType"] == "Patient":
                people[uid] = []
        resources.append((ptr, r, uid))
    unassigned = []
    by_id = {}
    for ptr, r, uid in resources:
        subject = (r.get("subject") or r.get("patient") or {}).get("reference")
        owner = uid if r["resourceType"] == "Patient" else aliases.get(subject)
        if owner not in people or not uid:
            unassigned.append(ptr)
            continue
        by_id[uid] = owner
        people[owner].append((ptr, r, uid))
    for patient, items in people.items():
        for _, r, _ in items:
            for key in (
                "encounter",
                "context",
                "request",
                "basedOn",
                "partOf",
                "specimen",
                "reasonReference",
                "derivedFrom",
            ):
                value = r.get(key, [])
                for ref in value if isinstance(value, list) else [value]:
                    target = (
                        aliases.get(ref.get("reference"))
                        if isinstance(ref, dict)
                        else None
                    )
                    if target in by_id:
                        require(by_id[target] == patient, "Cross-patient clinical link")
    return dict(
        patients=people,
        aliases=aliases,
        unassigned=unassigned,
        source_sha256=digest(raw),
        release=release,
        receipt_sha256=proof,
        synthetic=synthetic,
        references=references,
        rows=rows,
    )


def _rules(config):
    require(
        config.get("version") and config.get("provenance"), "Missing mapping provenance"
    )
    rules = {(m["resource"], m["system"], m["code"]): m for m in config["mappings"]}
    require(len(rules) == len(config["mappings"]), "Duplicate mappings")
    for rule in rules.values():
        for role in ("present", "missing", "linked_present"):
            if role in rule:
                weights = rule[role]
                require(
                    len(weights) == (4 if role == "linked_present" else 2)
                    and all(type(p) in (int, float) and 0 <= p <= 1 for p in weights),
                    "Invalid probability",
                )
    return rules


def events(collection, subject, config, dataset):
    """A coded observation or component contributes one evidence event."""
    from .bridge import has_modifier

    rules = _rules(config)
    found = []
    omissions = []
    for ptr, r, uid in collection["patients"][subject]:
        resource = r["resourceType"]
        if resource == "Patient":
            continue
        if r.get("derivedFrom") or r.get("hasMember"):
            omissions.append([ptr, "derived_or_panel_summary"])
            continue
        if has_modifier(r):
            omissions.append([ptr, "unhandled_modifier"])
            continue
        effective = next(
            (
                r[k]
                for k in (
                    "effectiveDateTime",
                    "effectiveInstant",
                    "onsetDateTime",
                    "performedDateTime",
                    "authoredOn",
                    "occurrenceDateTime",
                    "occurenceDateTime",
                )
                if k in r
            ),
            None,
        )
        for prefix in (
            "period",
            "effectivePeriod",
            "onsetPeriod",
            "actualPeriod",
            "performedPeriod",
            "occurrencePeriod",
            "occurencePeriod",
        ):
            period = r.get(prefix, {})
            if period.get("start") and period.get("end"):
                require(
                    timestamp(period["start"]) <= timestamp(period["end"]),
                    "Reversed clinical period",
                )
            effective = effective or period.get("start")
        effective = effective or r.get("recordedDate") or r.get("issued")
        if resource == "Observation" and r.get("status") not in (
            "final",
            "corrected",
            "amended",
        ):
            omissions.append([ptr, "nonfinal"])
            continue
        per_term = defaultdict(list)
        for suffix, b in [("", r)] + [
            (f"/component/{i}", c) for i, c in enumerate(r.get("component", []))
        ]:
            code = (
                b.get("code")
                or b.get("medicationCodeableConcept")
                or b.get("medication", {}).get("concept", {})
            )
            keys = {
                (resource, c.get("system"), c.get("code"))
                for c in code.get("coding", [])
            } & rules.keys()
            if len(keys) != 1 or not effective:
                omissions.append([ptr + suffix, "mapping_or_time_unresolved"])
                continue
            rule = rules[next(iter(keys))]
            if r.get("status") and r["status"] not in rule.get("statuses", []):
                omissions.append([ptr + suffix, "status_not_modeled"])
                continue
            if rule.get("state_path"):
                path = rule["state_path"]
                if not any(
                    c.get("code") in rule["state_codes"]
                    for c in r.get(path, {}).get("coding", [])
                ):
                    omissions.append([ptr + suffix, "state_not_modeled"])
                    continue
            term = rule["term_id"]
            component = ("id/" + b["id"] if b.get("id") else suffix) if suffix else ""
            item = event_id(dataset, subject, HUMAN, uid, term + component)
            dates = [
                t
                for t in (
                    r.get("recordedDate"),
                    r.get("recorded") if resource in {"MedicationAdministration", "Procedure"} else None,
                    r.get("issued"),
                    r.get("meta", {}).get("lastUpdated"),
                )
                if t
            ]
            available = max(dates, key=timestamp) if dates else effective
            emitted = dict(
                id=item,
                event_id=item,
                subject_id=subject,
                taxon_id=HUMAN,
                channel="record",
                term_id=term,
                evidence_ids=[item],
                effective_at=effective,
                recorded_at=available,
                pointer=ptr + suffix,
                resource=uid,
                version=r.get("meta", {}).get("versionId"),
                encounter=collection["aliases"].get(
                    r.get("encounter", {}).get("reference")
                ),
                rule=rule,
            )
            if rule.get("link"):
                ref = r.get(rule["link"], {}).get("reference")
                emitted["linked_resource"] = collection["aliases"].get(ref)
                if not emitted["linked_resource"]:
                    omissions.append([ptr + suffix, "missing_link"])
                    continue
            if "valueBoolean" in b:
                emitted["status"] = "present" if b["valueBoolean"] else "excluded"
            elif (q := b.get("valueQuantity")) and "value" in q:
                require(
                    q.get("system") == "http://unitsofmeasure.org"
                    and q.get("code") == rule.get("unit")
                    and q.get("code"),
                    "Quantity needs matching UCUM code",
                )
                emitted.update(
                    status="measured",
                    value=float(dump(q["value"])),
                    unit=q["code"],
                    comparator=q.get("comparator"),
                    reference_range=json.loads(dump(b.get("referenceRange", []))),
                    interpretation=b.get("interpretation", []),
                    method=r.get("method"),
                )
            elif b.get("dataAbsentReason") and rule.get("missing"):
                emitted["status"] = "missing"
            elif resource != "Observation":
                emitted["status"] = "present"
            else:
                omissions.append([ptr + suffix, "unmodeled_value"])
                continue
            per_term[term].append(emitted)
        for group in per_term.values():
            if len(group) > 1:
                omissions.extend([x["pointer"], "correlated_repeats"] for x in group)
            else:
                found.append(group[0])
    return dict(
        schema_version=2,
        subject_id=subject,
        taxon_id=HUMAN,
        findings=found,
        omissions=omissions,
    )


def compile_patient(collection, subject, config, dataset, asof=None):
    packet = events(collection, subject, config, dataset)
    ledger = reconcile(packet, asof)
    accepted = ledger["accepted"]
    starts = sorted(timestamp(s) for s in config["windows"])
    require(starts and len(starts) == len(set(starts)), "Invalid windows")
    if asof:
        starts = [t for t in starts if t <= timestamp(asof)]
    require(starts, "No available windows")
    names = []
    factors = []
    used = {}

    def node(name):
        require(name not in names, "Duplicate variable")
        names.append(name)
        return len(names) - 1

    def factor(role, scope, weights, **kwargs):
        factors.append(
            dict(
                id="record-" + str(len(factors)),
                role=role,
                scope=scope,
                weights=weights,
                **kwargs,
            )
        )

    person = node("subject_baseline")
    factor("prior", [person], config["prior"], conditional=True)
    windows = []
    for j, t in enumerate(starts):
        z = node("state@" + t.isoformat())
        factor(
            "patient_effect" if not j else "transition",
            [windows[-1] if j else person, z],
            config["transition"] if j else config["baseline"],
            conditional=True,
        )
        windows.append(z)
    encounters = {}
    contexts = {}
    for event in accepted:
        t = timestamp(event["effective_at"])
        require(t >= starts[0], "Event precedes timeline")
        j = max(k for k, s in enumerate(starts) if s <= t)
        z = windows[j]
        if event["encounter"]:
            key = (event["encounter"], j)
            if key not in encounters:
                encounters[key] = node(f"encounter/{key[0]}@{j}")
                factor(
                    "encounter_effect",
                    [z, encounters[key]],
                    config["encounter"],
                    conditional=True,
                )
            z = encounters[key]
        contexts[event["resource"]] = z
        rule = event["rule"]
        status = event["status"]
        kwargs = {"lineage": event["evidence_ids"], "pointer": event["pointer"]}
        if status == "measured":
            cmp = event["comparator"]
            require(cmp in (None, "<", "<=", ">", ">="), "Unsupported comparator")
            kind = "density" if not cmp else "left" if cmp.startswith("<") else "right"
            kwargs["observation"] = dict(
                kind=kind,
                value=event["value"],
                means=rule["means"],
                variances=rule["variances"],
                unit=rule["unit"],
            )
            w = [1.0, 1.0]
        elif status == "excluded":
            w = [1 - p for p in rule["present"]]
        else:
            w = rule[status]
        if status != "missing" and "missing" in rule:
            w = [p * (1 - m) for p, m in zip(w, rule["missing"], strict=True)]
        scope = [z]
        if "linked_resource" in event:
            previous = contexts.get(event["linked_resource"])
            if previous is None:
                packet["omissions"].append(
                    [event["pointer"], "linked_evidence_unavailable"]
                )
                continue
            require(
                status == "present"
                and "linked_present" in rule
                and "missing" not in rule,
                "Expected a linked event",
            )
            if z == previous:
                w = [rule["linked_present"][i] for i in (0, 3)]
            else:
                scope = [previous, z]
                w = rule["linked_present"]
            kwargs["link"] = event["linked_resource"]
        factor(event["term_id"], scope, w, **kwargs)
        used[event["pointer"]] = factors[-1]["id"]
    spec = dict(
        names=names,
        cardinalities=[2] * len(names),
        factors=factors,
        queries=[[j] for j in range(len(names))],
        provenance=dict(
            claims_sha256=digest(canonical(accepted).encode()),
            factor_sha256=digest(canonical(factors).encode()),
            source_sha256=collection["source_sha256"],
            receipt_sha256=collection["receipt_sha256"],
            synthetic=collection["synthetic"],
            mapping_sha256=digest(canonical(config).encode()),
            parameters=config["provenance"],
            subject_id=subject,
            release=collection["release"],
        ),
    )
    report = dict(
        ledger=ledger,
        references=collection["references"],
        unassigned=collection["unassigned"],
        omissions=packet["omissions"],
        windows=windows,
        occurrences=[],
    )
    for row in collection["rows"]:
        f = next(
            (
                fid
                for prefix, fid in used.items()
                if row["pointer"] == prefix or row["pointer"].startswith(prefix + "/")
            ),
            None,
        )
        report["occurrences"].append(
            dict(
                pointer=row["pointer"],
                schema=row.get("schema"),
                factor_context=f,
                disposition="factor_context"
                if f
                else "structural"
                if row.get("schema")
                else "unresolved",
            )
        )
    return dict(kind="finite", spec=spec), report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("release", choices=["R4", "R5"])
    p.add_argument("record", type=Path)
    p.add_argument("mapping", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--dataset", required=True)
    p.add_argument("--suite")
    p.add_argument("--profile", action="append", default=[])
    p.add_argument("--format", default="json", choices=["ndjson", "json"])
    p.add_argument("--synthetic", action="store_true")
    p.add_argument("--receipt", type=Path)
    proof_source = p.add_mutually_exclusive_group()
    proof_source.add_argument("--terminology-dir", type=Path)
    proof_source.add_argument(
        "--published-witness-dir",
        type=Path,
        help="Release evidence directory for exact published witnesses",
    )
    p.add_argument("--asof")
    a = p.parse_args()
    coll = ingest(
        a.record.read_bytes(),
        a.release,
        a.format,
        receipt=json.loads(a.receipt.read_bytes()) if a.receipt else None,
        suite=a.suite,
        profiles=a.profile,
        terminology_dir=a.terminology_dir,
        published_witness_dir=a.published_witness_dir,
        synthetic=a.synthetic,
    )
    a.output.mkdir(parents=True, exist_ok=False)
    for i, subject in enumerate(sorted(coll["patients"])):
        doc, report = compile_patient(
            coll, subject, json.loads(a.mapping.read_bytes()), a.dataset, a.asof
        )
        (a.output / f"patient-{i}.gnn.md").write_text(write_document(doc))
        (a.output / f"patient-{i}.json").write_text(canonical(report))


if __name__ == "__main__":
    main()
