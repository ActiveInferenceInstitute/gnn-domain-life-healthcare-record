import gzip
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest

from healthcare_record.catalog import read_catalog
from healthcare_record.field_compiler import (
    compile_fields,
    compile_record,
    coverage,
    digest,
    parameters,
    render,
    verify_fields,
)
from healthcare_record.fields import dump, load, read_record


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "fixtures" / "record.json"
MODELS = ROOT / "models"


class FieldCompilerTests(unittest.TestCase):
    def test_published_instance_and_schema(self):
        instance, inventory, manifest = compile_record(
            read_catalog("R4"), read_record(FIXTURE)
        )
        self.assertEqual(instance, (MODELS / "record.complete.gnn.md").read_text())
        self.assertEqual(
            inventory,
            gzip.decompress((MODELS / "record.schema.gnn.md.gz").read_bytes()).decode(),
        )
        self.assertEqual(
            dump(manifest),
            gzip.decompress(
                (MODELS / "record.complete.bindings.json.gz").read_bytes()
            ).decode(),
        )
        self.assertEqual(
            render(instance, inventory, manifest),
            (MODELS / "record.complete.jl").read_text(),
        )
        self.assertEqual(len(parameters(instance)), 65)
        self.assertEqual(len(parameters(inventory)), 12927 + 1)
        self.assertEqual(coverage(manifest)["unresolved_pointers"], [])
        with self.assertRaisesRegex(ValueError, "digest"):
            render(instance.replace("={123}", "={125}", 1), inventory, manifest)
        key = next(iter(manifest["nodes"]))
        manifest["nodes"][key]["kind"] = "bad"
        with self.assertRaisesRegex(ValueError, "Invalid field binding"):
            render(instance, inventory, manifest)

    @unittest.skipUnless(
        shutil.which("julia"), "Julia is required for native qualification"
    )
    def test_native_reconstruction(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for release, count in (("R4", 12927), ("R5", 15312)):
                dest = root / release
                compile_fields(release, FIXTURE, dest)
                native = verify_fields(dest)
                self.assertEqual(native["schema_variables"], count)
                self.assertEqual(
                    native, load((MODELS / f"coverage-{release}.json").read_bytes())
                )
                with self.assertRaisesRegex(ValueError, "new output"):
                    compile_fields(release, FIXTURE, dest)
                (dest / "reconstruct.jl").write_text("bad")
                with self.assertRaisesRegex(ValueError, "differs"):
                    verify_fields(dest)

    @unittest.skipUnless(
        shutil.which("julia"), "Julia is required for native qualification"
    )
    def test_unresolved_and_escaped_fields(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source.json"
            source.write_text(
                '{"resourceType":"Patient","a/~$":["🍔",null,true,{},[],1.230e-12]}'
            )
            compile_fields("R5", source, root / "model")
            result = verify_fields(root / "model")
            self.assertIn("/a~1~0$/0", result["unresolved_pointers"])
            self.assertEqual(result["record_sha256"], digest(dump(read_record(source))))
