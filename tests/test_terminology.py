import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from healthcare_record.conformance import canonical, digest, require_conformant
from healthcare_record.conformance.terminology import (
    pack_receipt,
    read_pack,
    require_conformant_with_terminology,
    stage_terminology,
)


class TerminologyTests(unittest.TestCase):
    def setUp(self):
        self.private = TemporaryDirectory()
        self.addCleanup(self.private.cleanup)
        self.path = Path(self.private.name)
        self.name = "ValueSet-qualification.json"
        self.resource = dict(
            resourceType="ValueSet",
            url="https://qualification.invalid/ValueSet/sample",
            version="2026.1",
            status="active",
            compose=dict(
                include=[dict(system="urn:qualification", concept=[{"code": "a"}])]
            ),
        )

    def record(self, **resource):
        file = self.path / self.name
        file.write_bytes(canonical(self.resource | resource))
        self.manifest = dict(
            source="https://qualification.invalid/published",
            release="2026.1",
            resources={self.name: digest(file.read_bytes())},
        )
        (self.path / "manifest.json").write_bytes(canonical(self.manifest))
        return file

    def test_integrity_and_scope(self):
        file = self.record()
        raw = b'{"resourceType":"Patient"}'
        outcome = dict(
            resourceType="OperationOutcome",
            issue=[
                dict(
                    severity="information",
                    code="informational",
                    details={"text": "Checked"},
                )
            ],
        )
        proof = pack_receipt(raw, outcome, "R4", self.path)
        self.assertEqual(
            proof["receipt_sha256"],
            require_conformant_with_terminology(raw, proof, "R4", self.path),
        )
        with self.assertRaises(ValueError):
            require_conformant(raw, proof, "R4")
        with self.assertRaises(ValueError):
            require_conformant_with_terminology(raw, proof, "R5", self.path)
        file.write_bytes(file.read_bytes() + b" ")
        with self.assertRaises(ValueError):
            read_pack(self.path)

    def test_pack_refuses_privileged_resource_types_and_unversioned_documents(self):
        for resource in ({"resourceType": "StructureDefinition"}, {"version": ""}):
            with self.subTest(resource=resource):
                self.record(**resource)
                with self.assertRaises(ValueError):
                    read_pack(self.path)

    def test_pack_refuses_path_traversal_and_symbolic_links(self):
        self.record()
        manifest = self.path / "manifest.json"
        unpacked = json.loads(manifest.read_bytes())
        unpacked["resources"]["../" + self.name] = unpacked["resources"].pop(self.name)
        manifest.write_bytes(canonical(unpacked))
        with self.assertRaises(ValueError):
            read_pack(self.path)
        raw = self.record()
        other = raw.with_name("data.json")
        raw.rename(other)
        raw.symlink_to(other)
        with self.assertRaises(ValueError):
            read_pack(self.path)

    def test_pack_refuses_collision_with_generated_local_fragment(self):
        local = self.path / "staged"
        local.mkdir()
        fragment = {
            "resourceType": "CodeSystem",
            "url": "http://unitsofmeasure.org",
            "version": "3.0.1",
            "concept": [{"code": "mm[Hg]"}],
            "content": "fragment",
        }
        (local / "fragment-ucum.json").write_bytes(canonical(fragment))
        with self.assertRaisesRegex(ValueError, "overlaps generated local fragments"):
            stage_terminology(
                local,
                {("CodeSystem", fragment["url"], "larger-pack"): canonical(fragment)},
            )
        self.assertEqual(len(list(local.glob("*.json"))), 1)
