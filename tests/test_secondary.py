import unittest

from healthcare_record.fields import dump, restore
from healthcare_record.secondary import omop_person, open_ehr_index


class SecondaryTests(unittest.TestCase):
    def test_open_ehr_version_payload_and_precision(self):
        raw = (
            b'{"_type":"ORIGINAL_VERSION","preceding_version_uid":{"value":"prior"},'
            b'"commit_audit":{"system_id":"test"},"data":{"quantity":12.500}}'
        )
        self.assertEqual(dump(restore(open_ehr_index(raw)["fields"])), raw.decode())

    def test_person_requires_birth_year_and_reports_omissions(self):
        patient = {
            "resourceType": "Patient",
            "birthDate": "2004-02-29",
            "gender": "unknown",
            "name": [{"text": "Synthetic"}],
        }
        view = omop_person(patient, 1, {"gender_concepts": {}})
        self.assertEqual(view["rows"][0]["day_of_birth"], 29)
        self.assertEqual(view["rows"][0]["gender_concept_id"], 0)
        self.assertIn("/name/0/text", view["unmapped_fields"])
        self.assertIn("/gender", view["unmapped_fields"])
        with self.assertRaises(ValueError):
            omop_person({"resourceType": "Patient"}, 1, {"gender_concepts": {}})
