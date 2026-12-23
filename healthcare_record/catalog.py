"""Compile a FHIR field catalog from local upstream artifacts."""
import gzip
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile

RELEASES = {"R4": "4.0.1", "R5": "5.0.0"}
BUNDLES = ("profiles-resources.json", "profiles-types.json", "profiles-others.json",
           "extension-definitions.json")


def definitions(obj):
    if obj.get("resourceType") == "Bundle":
        for entry in obj.get("entry", []):
            yield from definitions(entry["resource"])
    elif obj.get("resourceType") == "StructureDefinition":
        yield obj


def compile_catalog(archive, release, profiles=()):
    version = RELEASES[release]
    result = {"release": release, "version": version, "sources": [], "definitions": {}}

    def add(definition):
        key = definition["url"] + "|" + str(definition.get("version", ""))
        declared = definition.get("fhirVersion")
        if declared and declared != version:
            raise ValueError(f"StructureDefinition {key} uses FHIR {declared}")
        fields = definition.get("snapshot", {}).get("element")
        if not fields:
            raise ValueError(f"StructureDefinition lacks snapshot: {key}")
        projected = {}
        for field in fields:
            identifier = field["id"]
            if identifier in projected:
                raise ValueError(f"Duplicate element in {key}: {identifier}")
            projected[identifier] = {
                k: v for k, v in field.items()
                if k in {"path", "sliceName", "slicing", "representation", "min", "max",
                         "type", "contentReference", "binding", "constraint", "isModifier",
                         "isModifierReason", "mustSupport", "condition", "base", "meaningWhenMissing"}
                or k.startswith(("fixed", "pattern", "defaultValue", "minValue", "maxValue"))
            }
        row = {
            "type": definition["type"], "kind": definition["kind"],
            "abstract": definition.get("abstract", False),
            "base": definition.get("baseDefinition"), "derivation": definition.get("derivation"),
            "fields": projected,
        }
        existing = result["definitions"].get(key)
        if existing is not None and existing != row:
            raise ValueError(f"Conflicting StructureDefinition {key}")
        result["definitions"][key] = row

    with ZipFile(archive) as source:
        version_info = source.read("version.info").decode()
        if f"FhirVersion={version}" not in version_info:
            raise ValueError("Archive version does not match selected release")
        result["sources"].append(
            {"url": f"https://hl7.org/fhir/{release}/definitions.json.zip",
             "sha256": hashlib.file_digest(archive.open("rb"), "sha256").hexdigest()})
        for filename in BUNDLES:
            if filename in source.namelist():
                for definition in definitions(json.loads(source.read(filename))):
                    add(definition)
    for profile in profiles:
        content = profile.read_bytes()
        profile_defs = list(definitions(json.loads(content)))
        if not profile_defs:
            raise ValueError(f"No StructureDefinitions in {profile.name}")
        result["sources"].append(
            {"file": profile.name, "sha256": hashlib.sha256(content).hexdigest()})
        for definition in profile_defs:
            add(definition)
    return result


def read_catalog(release):
    catalog_dir = Path(__file__).with_name("data")
    with gzip.open(catalog_dir / f"{release}.json.gz", "rt", encoding="utf-8") as source:
        return json.load(source)


def write_catalog(catalog, path):
    payload = json.dumps(catalog, sort_keys=True, separators=(",", ":")).encode()
    path.write_bytes(gzip.compress(payload, mtime=0))
