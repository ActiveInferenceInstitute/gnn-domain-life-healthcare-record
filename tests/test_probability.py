from collections import defaultdict
from pathlib import Path
import unittest

from healthcare_record.catalog import read_catalog
from healthcare_record.fields import index, load, read_record
from healthcare_record.probability import (
    case_summary,
    constraint_cases,
    constraint_rejections,
    catalog_cases,
    record_cases,
    _pattern_matches,
    secondary_cases,
)
from healthcare_record.secondary import omop_person, open_ehr_index


FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "record.json"


class ProbabilityTests(unittest.TestCase):
    def test_every_catalog_field_and_choice_has_a_case(self):
        for release, size, total in (("R4", 12927, 26245), ("R5", 15312, 32562)):
            with self.subTest(release=release):
                catalog = read_catalog(release)
                coverage = defaultdict(set)
                case_ids = set()
                branch_sets = {}
                for case in catalog_cases(release, catalog):
                    self.assertNotIn(case["id"], case_ids)
                    case_ids.add(case["id"])
                    meta = case["metadata"]
                    key = meta["canonical"], meta["element"]
                    role = meta["role"]
                    if case["family"] == "deterministic":
                        self.assertIn(
                            case["constraint"]["kind"], {"absent", "equal", "object"}
                        )
                    else:
                        self.assertTrue(case["observations"])
                    if case["id"].rsplit("/", 1)[1] in meta["branch_types"]:
                        coverage[key].add(meta["datatype"])
                    else:
                        coverage[key].add(role)
                    if role == "type_selection":
                        branch_sets[key] = meta["labels"]
                expected = {
                    (definition, element)
                    for definition, value in catalog["definitions"].items()
                    for element in value["fields"]
                }
                self.assertEqual(set(coverage), expected)
                self.assertEqual(len(coverage), size)
                self.assertEqual(len(case_ids), total)
                for key, branches in branch_sets.items():
                    self.assertTrue(set(branches) <= coverage[key])

    def test_supplied_nodes_and_unrecorded_base_members(self):
        record = read_record(FIXTURE)
        cases = list(record_cases("R5", record))
        projected = {case["metadata"]["pointer"] for case in cases}
        self.assertTrue({row["pointer"] for row in index(record)} <= projected)
        missing = next(
            case
            for case in cases
            if case["metadata"]["pointer"] == "/entry/0/resource/deceased[x]"
        )
        self.assertEqual(missing["observations"], [0])
        units = next(
            case["metadata"]["observed_unit_context"]
            for case in cases
            if case["metadata"]["pointer"].endswith("/valueQuantity/value")
            and case["family"] == "gaussian"
        )
        self.assertEqual(units["code"], "mm")
        self.assertEqual(
            [
                case["observations"]
                for case in cases
                if case["metadata"]["role"] == "local_reference_resolution"
            ],
            [[0], [0]],
        )

    def test_fixed_and_prohibited_constraints_reject_violations(self):
        catalog = read_catalog("R4")
        active = catalog["definitions"][
            "http://hl7.org/fhir/StructureDefinition/Patient|4.0.1"
        ]["fields"]["Patient.active"]
        record = {"resourceType": "Patient", "active": True}
        active["max"] = "0"
        with self.assertRaisesRegex(ValueError, "Cardinality violation"):
            list(record_cases("R4", record, catalog))
        active["max"] = "1"
        active["fixedBoolean"] = False
        with self.assertRaisesRegex(ValueError, "Fixed FHIR field mismatch"):
            list(record_cases("R4", record, catalog))
        self.assertTrue(
            any(
                case["metadata"]["role"] == "fixed_value"
                for case in record_cases("R4", record | {"active": False}, catalog)
            )
        )

    def test_open_ehr_and_omop_instances(self):
        open_ehr = b'{"_type":"COMPOSITION","content":[{"_type":"DV_QUANTITY","magnitude":1.250,"units":"mm"}]}'
        open_cases = list(secondary_cases("openEHR", open_ehr_index(open_ehr)))
        supplied = {item["pointer"] for item in index(load(open_ehr))}
        self.assertEqual({case["metadata"]["pointer"] for case in open_cases}, supplied)
        self.assertTrue(any(case["family"] == "gaussian" for case in open_cases))
        person = omop_person(
            {"resourceType": "Patient", "birthDate": "1999", "gender": "female"},
            1234,
            {"gender_concepts": {"female": 8532}},
        )
        omop_cases = list(secondary_cases("OMOP", person))
        self.assertEqual(case_summary(omop_cases)["by_role"]["documentation"], 2)
        self.assertEqual(case_summary(omop_cases)["by_role"]["code_token"], 3)

    def test_all_declared_constraint_witnesses(self):
        for release, totals in (("R4", (1112, 1108)), ("R5", (270, 233))):
            with self.subTest(release=release):
                cases = list(constraint_cases(release))
                self.assertEqual(len(cases), totals[0])
                self.assertEqual(len(list(constraint_rejections(release))), totals[1])
                self.assertEqual(len({case["id"] for case in cases}), len(cases))
                for case in cases:
                    constraint = case["constraint"]
                    actual = constraint["actual"]
                    expected = constraint.get("expected")
                    kind = constraint["kind"]
                    if kind == "absent":
                        result = actual is None
                    elif kind == "equal":
                        result = actual == expected
                    elif kind == "pattern":
                        result = _pattern_matches(actual, expected)
                    else:
                        lower, upper = expected
                        result = lower <= actual <= upper
                    self.assertEqual(result, case["metadata"]["expect_constraint"])

    def test_pattern_allows_extra_fields_and_unordered_matches(self):
        pat = {"coding": [{"code": "value", "system": "urn:one"}, {"code": "other"}]}
        obs = {
            "id": "test",
            "coding": [
                {"code": "other"},
                {"code": "value", "system": "urn:one", "display": "Synthetic"},
            ],
        }
        self.assertTrue(_pattern_matches(obs, pat))
        obs["coding"][1]["system"] = "urn:wrong"
        self.assertFalse(_pattern_matches(obs, pat))
