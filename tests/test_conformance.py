import unittest
from healthcare_record.conformance import (
    canonical,
    evaluate,
    receipt,
    require_conformant,
    local_match,
    packages,
    SUITES,
    PACKAGES,
)


def issue(
    severity="information", text="No issues", code="informational", expression="Patient"
):
    return dict(
        severity=severity, code=code, details={"text": text}, expression=[expression]
    )


def outcome(*issues):
    return dict(resourceType="OperationOutcome", issue=list(issues))


class TestConformance(unittest.TestCase):
    raw = b'{"resourceType":"Patient"}'

    def test_release_packages(self):
        for suite in SUITES:
            deps = packages(suite)
            self.assertTrue(set(deps) <= PACKAGES.keys())
            for dep in deps:
                self.assertTrue(set(PACKAGES[dep]["dependencies"]) <= set(deps))
        self.assertIn("hl7.fhir.us.core#4.0.0", packages("MIMIC"))
        self.assertNotIn("hl7.fhir.us.core#9.0.0", packages("MIMIC"))
        self.assertNotIn("hl7.fhir.us.core#4.0.0", packages("USCore"))

    def test_mandatory_gate_rejects_every_nonpass(self):
        samples = [
            ("invalid", outcome(issue("error", "Wrong data type"))),
            ("manual_review", outcome(issue("warning", "A reviewer should evaluate"))),
            ("unresolved", outcome(issue(text="No terminology service"))),
            ("unresolved", {}),
            ("unresolved", outcome()),
        ]
        for expected, data in samples:
            with self.subTest(status=expected):
                proof = receipt(self.raw, data, "R4")
                self.assertEqual(proof["status"], expected)
                with self.assertRaises(ValueError):
                    require_conformant(self.raw, proof, "R4")

    def test_integrity_and_profile_scope(self):
        proof = receipt(self.raw, outcome(issue()), "R4", ["urn:abc"])
        self.assertEqual(
            require_conformant(self.raw, proof, "R4", ["urn:abc"]),
            proof["receipt_sha256"],
        )
        for raw, candidate, suite, profiles in [
            (self.raw + b" ", proof, "R4", ["urn:abc"]),
            (self.raw, proof, "R5", ["urn:abc"]),
            (self.raw, proof, "R4", []),
            (self.raw, proof | {"outcome": outcome(issue("error"))}, "R4", ["urn:abc"]),
            (self.raw, proof | {"receipt_sha256": "a" * 64}, "R4", ["urn:abc"]),
        ]:
            with self.assertRaises(ValueError):
                require_conformant(raw, candidate, suite, profiles)

    def test_value_set_witness_is_bound_to_exact_expression_and_release(self):
        observation = dict(
            resourceType="Observation",
            code={"coding": [{"system": "http://loinc.org", "code": "8480-6"}]},
        )
        doc = dict(resourceType="Bundle", entry=[dict(resource=observation)])
        item = issue(
            text="Could not confirm that the codes provided are from the extensible value set "
            "http://hl7.org/fhir/ValueSet/observation-vitalsignresult|4.0.1 because there is no terminology service",
            expression="Bundle.entry[0].resource/*Observation/x*/.code",
            code="TERMINOLOGY_TX_NOSVC_BOUND_EXT",
        )
        self.assertTrue(local_match(doc, item, "R4"))
        self.assertFalse(local_match(doc, item, "R5"))
        self.assertFalse(
            local_match(
                doc, item | {"expression": ["Bundle.entry[1].resource.code"]}, "R4"
            )
        )
        observation["code"]["coding"][0]["code"] = "wrong-code"
        self.assertFalse(local_match(doc, item, "R4"))
        self.assertEqual(evaluate(canonical(doc), outcome(item), "R4")[0], "unresolved")

    def test_supplement_cannot_resolve_unrelated_binding(self):
        obs = dict(
            resourceType="Observation",
            code={"coding": [{"system": "http://loinc.org", "code": "85354-9"}]},
        )
        item = issue(
            text="Could not confirm that the codes provided are from the required value set "
            "http://mimic.mit.edu/fhir/mimic/ValueSet/mimic-observation-type-vital because there is no terminology service",
            expression="Observation.code",
            code="TERMINOLOGY_TX_NOSVC_BOUND_REQ",
        )
        self.assertEqual(
            evaluate(canonical(obs), outcome(item), "MIMIC")[0], "conformant"
        )
        self.assertEqual(evaluate(canonical(obs), outcome(item), "R4")[0], "unresolved")
        obs["code"]["coding"][0]["version"] = "unavailable"
        self.assertEqual(
            evaluate(canonical(obs), outcome(item), "MIMIC")[0], "unresolved"
        )

    def test_identifier_exemption_requires_explicit_paths(self):
        warning = issue(
            "warning", "Unresolved URL", code="Type_Specific_Checks_DT_URL_Resolve"
        )
        for paths in [None, [], [""], ["Patient.identifier[0].system", "Patient.name"]]:
            diagnostic = dict(warning, expression=paths)
            with self.subTest(paths=paths):
                self.assertEqual(
                    evaluate(self.raw, outcome(diagnostic), "R4")[0], "manual_review"
                )
        valid = dict(warning, expression=["Patient.identifier[0].system"])
        self.assertEqual(evaluate(self.raw, outcome(valid), "R4")[0], "conformant")
