"""Explicit, provenance-preserving synthetic phenotype exchange."""
import hashlib
from math import isfinite

from .fields import dump


def resources(record):
    if record["resourceType"] != "Bundle":
        return [(record, None)]
    return [(entry["resource"], entry.get("fullUrl")) for entry in record.get("entry", [])
            if "resource" in entry]


def evidence_id(resource, full_url=None):
    if not isinstance(resource.get("id"), str):
        raise ValueError("Evidence resource must have an id")
    identity = [full_url, resource["resourceType"], resource["id"],
                resource.get("meta", {}).get("versionId")]
    return "fhir:" + hashlib.sha256(dump(identity).encode()).hexdigest()


def patient(record):
    patients = [(item, full_url) for item, full_url in resources(record)
                if item["resourceType"] == "Patient"]
    if len(patients) != 1 or not isinstance(patients[0][0].get("id"), str):
        raise ValueError("Phenotype exchange requires exactly one identified Patient")
    person, full_url = patients[0]
    ids = {f"Patient/{person['id']}"}
    if full_url:
        ids.add(full_url)
    return person["id"], ids


def has_modifier(value):
    if isinstance(value, dict):
        return bool(value.get("modifierExtension")) or any(map(has_modifier, value.values()))
    if isinstance(value, list):
        return any(map(has_modifier, value))
    return False


def extract(record, mapping):
    subject, references = patient(record)
    if has_modifier(record):
        raise ValueError("Modifier extension blocks phenotype extraction")
    rules = {}
    for row in mapping["mappings"]:
        key = row["system"], row["code"]
        term = row["term_id"]
        if key in rules or not isinstance(term, str) or not term.startswith("HP:"):
            raise ValueError("Expected unique coding rules with HPO term ids")
        rules[key] = term
    result = {}
    payloads = {}
    for obs, full_url in resources(record):
        if (obs["resourceType"] != "Observation" or obs.get("status") != "final"
                or obs.get("subject", {}).get("reference") not in references
                or type(obs.get("valueBoolean")) is not bool):
            continue
        matches = {rules[key] for coding in obs.get("code", {}).get("coding", [])
                   if (key := (coding.get("system"), coding.get("code"))) in rules}
        if len(matches) > 1:
            raise ValueError("Multiple phenotype terms match the same observation")
        for term in matches:
            source = evidence_id(obs, full_url)
            if source in payloads and payloads[source] != obs:
                raise ValueError("Conflicting resources share an evidence identity")
            payloads[source] = obs
            status = "present" if obs["valueBoolean"] else "excluded"
            finding_id = f"{source}/{term}"
            entry = {"id": finding_id, "term_id": term, "status": status,
                     "evidence_ids": [source]}
            if isinstance(obs.get("effectiveDateTime"), str):
                entry["observed_at"] = obs["effectiveDateTime"]
            result[finding_id] = entry
    return {"schema_version": 1, "subject_id": subject, "taxon_id": "NCBITaxon:9606",
            "findings": [result[key] for key in sorted(result)]}


def attach(packet, record):
    subject, references = patient(record)
    if (type(packet.get("schema_version")) is not int or packet["schema_version"] != 1
            or packet.get("subject_id") != subject or packet.get("taxon_id") != "NCBITaxon:9606"
            or not isinstance(packet.get("findings"), list)):
        raise ValueError("Invalid packet version, patient or taxonomy")
    evidence = {evidence_id(obs, full_url) for obs, full_url in resources(record)
                if obs.get("resourceType") == "Observation" and isinstance(obs.get("id"), str)
                and obs.get("status") == "final"
                and obs.get("subject", {}).get("reference") in references}
    findings = {}
    for finding in packet["findings"]:
        ids = finding.get("evidence_ids")
        identifier = finding.get("id")
        term = finding.get("term_id")
        if (not isinstance(identifier, str) or not identifier or identifier in findings
                or not isinstance(term, str) or not term.startswith("HP:")
                or finding.get("status") not in {"present", "excluded", "uncertain"}
                or not isinstance(ids, list) or not ids or any(not isinstance(x, str) for x in ids)
                or len(ids) != len(set(ids)) or not set(ids) <= evidence):
            raise ValueError("Invalid finding or evidence identity")
        findings[identifier] = finding
    view = {"schema_version": 1, "subject_id": subject, "findings": list(findings.values()),
            "source_sha256": hashlib.sha256(dump(record).encode()).hexdigest()}
    if "phenotype_inference" in packet:
        view["phenotype_inference"] = validate_inferences(packet["phenotype_inference"], findings)
    return view


def validate_inferences(inferences, findings):
    if not isinstance(inferences, dict):
        raise ValueError("Expected named phenotype model inferences")
    for result in inferences.values():
        term = result["term_id"]
        posterior = result["posterior_present"]
        state = result["observation_state"]
        if (not isinstance(term, str) or not term.startswith("HP:")
                or type(posterior) not in {int, float} or not 0 <= posterior <= 1
                or not isfinite(posterior) or state not in {"observed", "uncertain", "unobserved"}):
            raise ValueError("Invalid human phenotype inference")
        term_findings = {key for key, item in findings.items() if item["term_id"] == term}
        term_evidence = {source for key in term_findings for source in findings[key]["evidence_ids"]}
        for name, allowed in (("evidence_ids", term_evidence), ("finding_ids", term_findings),
                              ("repeated_evidence_ids", term_evidence),
                              ("conflicting_evidence_ids", term_evidence)):
            ids = result.get(name, [])
            if (not isinstance(ids, list) or any(not isinstance(item, str) for item in ids)
                    or len(ids) != len(set(ids)) or not set(ids) <= allowed):
                raise ValueError("Unknown inference lineage")
        if "evidence_ids" not in result or state == "observed" and not result["evidence_ids"]:
            raise ValueError("Observed inference requires source evidence")
    return inferences
