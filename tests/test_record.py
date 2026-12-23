import copy
import unittest
from pathlib import Path

from healthcare_record.bindings import BaseBindings
from healthcare_record.bridge import attach, extract
from healthcare_record.catalog import read_catalog
from healthcare_record.fields import dump, index, load, read_record, restore
from healthcare_record.references import audit
from healthcare_record.study import filter_observations

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


class RecordTests(unittest.TestCase):
    def setUp(self):
        self.record = read_record(FIXTURES / "record.json")
        self.mapping = load((FIXTURES / "mapping.json").read_text())

    def test_full_fixture_roundtrip_and_bindings(self):
        for release, definitions, fields in [("R4", 649, 12927), ("R5", 295, 15312)]:
            with self.subTest(release=release):
                catalog = read_catalog(release)
                self.assertEqual(len(catalog["definitions"]), definitions)
                self.assertEqual(sum(len(item["fields"]) for item in catalog["definitions"].values()),
                                 fields)
                rows = BaseBindings(catalog).annotate(self.record)
                self.assertTrue(all(row["schema"] is not None for row in rows))
                output = dump(restore(rows))
                self.assertEqual(output, dump(self.record))
                self.assertIn("12.3400", output)
                self.assertTrue(any(row["schema"]["element"] == "Observation.value[x]"
                                    for row in rows))

    def test_reference_audit_preserves_ambiguity_and_unresolved_links(self):
        subject = self.record["entry"][2]["resource"]["subject"]
        bindings = BaseBindings(read_catalog("R4"))
        result = audit(self.record, bindings.annotate(self.record))
        self.assertEqual([item["status"] for item in result], ["resolved", "resolved"])
        subject["reference"] = "Patient/missing"
        self.record["entry"].append(copy.deepcopy(self.record["entry"][0]))
        result = audit(self.record, bindings.annotate(self.record))
        self.assertEqual([item["status"] for item in result], ["ambiguous", "unresolved"])

    def test_pointer_escaping_and_unknown_fields(self):
        data = load('{"resourceType":"Patient","new/~":[{},null,3e+02,[]]}', preserve_numbers=True)
        rows = BaseBindings(read_catalog("R4")).annotate(data)
        self.assertIsNone(rows[2]["schema"])
        self.assertEqual(rows[2]["pointer"], "/new~1~0")
        self.assertEqual(dump(restore(rows)), dump(data))

    def test_invalid_source_and_index(self):
        for raw in ('{"x":1,"x":2}', '[Infinity]'):
            with self.assertRaises(ValueError):
                load(raw, preserve_numbers=True)
        rows = index(self.record)
        rows[-1]["pointer"] = "/malformed"
        with self.assertRaises(ValueError):
            restore(rows)

    def test_bridge_preserves_sources_and_deduplicates(self):
        self.record["entry"].append(copy.deepcopy(self.record["entry"][1]))
        packet = extract(self.record, self.mapping)
        self.assertEqual(len(packet["findings"]), 1)
        finding = packet["findings"][0]
        self.assertEqual(finding["status"], "present")
        before = dump(self.record)
        self.assertEqual(attach(packet, self.record)["findings"], [finding])
        self.assertEqual(dump(self.record), before)
        finding["evidence_ids"] = ["foreign"]
        with self.assertRaises(ValueError):
            attach(packet, self.record)

    def test_attach_preserves_inference_and_its_lineage(self):
        packet = extract(self.record, self.mapping)
        finding = packet["findings"][0]
        inference = {
            "term_id": finding["term_id"], "posterior_present": 0.6923,
            "observation_state": "observed", "evidence_ids": finding["evidence_ids"][:],
            "finding_ids": [finding["id"]],
        }
        packet["phenotype_inference"] = {"human": inference}
        self.assertEqual(attach(packet, self.record)["phenotype_inference"], {"human": inference})
        inference["evidence_ids"] = ["foreign"]
        with self.assertRaisesRegex(ValueError, "lineage"):
            attach(packet, self.record)

    def test_bridge_unknown_modifier_and_negative_finding(self):
        obs = self.record["entry"][1]["resource"]
        obs["valueBoolean"] = False
        self.assertEqual(extract(self.record, self.mapping)["findings"][0]["status"], "excluded")
        obs["modifierExtension"] = [{"url": "https://example.invalid/unknown"}]
        with self.assertRaises(ValueError):
            extract(self.record, self.mapping)

    def test_reference_filter(self):
        episodes = [[{"id": "a", "value": True}], [], [{"id": "a", "value": True}]]
        actual = filter_observations(episodes)
        self.assertEqual([value["exact"] for value in actual], ["4/5", "37/50", "173/250"])
