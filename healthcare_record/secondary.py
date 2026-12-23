"""Index openEHR RM JSON and project selected FHIR data into OMOP CDM 5.4."""

import argparse
from datetime import date
from pathlib import Path
import re
from hashlib import sha256

from .fields import dump, index, load, restore


OPENEHR_ROOTS = {
    "EHR",
    "EHR_STATUS",
    "COMPOSITION",
    "VERSIONED_COMPOSITION",
    "ORIGINAL_VERSION",
    "IMPORTED_VERSION",
    "CONTRIBUTION",
}


def open_ehr_index(raw):
    record = load(raw, preserve_numbers=True)
    if not isinstance(record, dict) or record.get("_type") not in OPENEHR_ROOTS:
        raise ValueError("Expected an openEHR RM object with a supported _type")
    return {
        "format": "openEHR-RM-1.1.0-JSON",
        "source_sha256": sha256(raw).hexdigest(),
        "root_type": record["_type"],
        "fields": index(record),
    }


def omop_person(record, person_id, demographic_mappings):
    """Project a single FHIR Patient to a CDM 5.4 PERSON row."""
    if not isinstance(record, dict) or record.get("resourceType") != "Patient":
        raise ValueError("Expected one FHIR Patient")
    if type(person_id) is not int or not 1 <= person_id <= 2**31 - 1:
        raise ValueError("Expected a positive 32-bit person ID")
    birth = record.get("birthDate")
    if not isinstance(birth, str) or not re.fullmatch(
        r"\d{4}(?:-\d{2}(?:-\d{2})?)?", birth
    ):
        raise ValueError("OMOP PERSON requires a valid birth year")
    parts = [int(part) for part in birth.split("-")]
    year, month, day = parts + [None] * (3 - len(parts))
    date(year, month if month is not None else 1, day if day is not None else 1)
    gender = record.get("gender")
    concepts = demographic_mappings.get("gender_concepts")
    if not isinstance(concepts, dict) or not all(
        type(value) is int and 0 <= value <= 2**31 - 1 for value in concepts.values()
    ):
        raise ValueError(
            "Expected gender_concepts mapping to supplied OMOP concept IDs"
        )
    if gender is not None and not isinstance(gender, str):
        raise ValueError("Expected a FHIR administrative gender code")
    used = {"/resourceType", "/birthDate"}
    if gender in concepts:
        used.add("/gender")
    row = {
        "person_id": person_id,
        "year_of_birth": year,
        "month_of_birth": month,
        "day_of_birth": day,
        "gender_concept_id": concepts.get(gender, 0),
        "race_concept_id": 0,
        "ethnicity_concept_id": 0,
    }
    return {
        "format": "OMOP-CDM-5.4",
        "table": "PERSON",
        "rows": [row],
        "unmapped_fields": [
            node["pointer"]
            for node in index(record)
            if node["path"] and node["pointer"] not in used
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "operation", choices=["openehr-index", "openehr-restore", "omop-person"]
    )
    parser.add_argument("input", type=Path)
    parser.add_argument("--person-id", type=int)
    parser.add_argument("--mapping", type=Path)
    args = parser.parse_args()
    try:
        raw = args.input.read_bytes()
        if args.operation == "openehr-index":
            output = open_ehr_index(raw)
        elif args.operation == "openehr-restore":
            saved = load(raw)
            if saved.get("format") != "openEHR-RM-1.1.0-JSON":
                raise ValueError("Expected an openEHR index")
            output = restore(saved["fields"])
        else:
            if args.mapping is None:
                raise ValueError("omop-person requires --mapping")
            output = omop_person(
                load(raw, preserve_numbers=True),
                args.person_id,
                load(args.mapping.read_bytes()),
            )
        print(dump(output))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        parser.exit(2, f"{exc}\n")


if __name__ == "__main__":
    main()
