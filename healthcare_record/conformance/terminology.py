"""Offline loading of caller-approved, content-addressed terminology resources."""

from base64 import b64decode, b64encode
import json
import os
from pathlib import Path
import re
from subprocess import PIPE, run
from tempfile import TemporaryDirectory

from . import (
    BRIDGE,
    _unique_items,
    SUITES,
    canonical,
    digest,
    execute,
    file_hash,
    fragments,
    package_dir,
    packages,
    receipt,
    tool,
    verify,
)

RESOURCE_TYPES = {"CodeSystem", "ValueSet", "ConceptMap"}


def read_pack(directory):
    root = Path(directory).resolve(strict=True)
    manifest_path = root / "manifest.json"
    if manifest_path.is_symlink() or not manifest_path.is_file():
        raise ValueError("Terminology manifest must be a regular local file")
    manifest = json.loads(manifest_path.read_bytes(), object_pairs_hook=_unique_items)
    if (
        not isinstance(manifest, dict)
        or set(manifest) != {"source", "release", "resources"}
        or not re.fullmatch(r"https?://[^\s]+", manifest["source"])
    ):
        raise ValueError("Terminology manifest requires source, release and resources")
    if not isinstance(manifest["release"], str) or not manifest["release"]:
        raise ValueError("Terminology release is required")
    entries = manifest["resources"]
    if not isinstance(entries, dict) or not entries:
        raise ValueError("Empty terminology pack")
    resources = {}
    seen = set()
    for filename, expected in sorted(entries.items()):
        if not re.fullmatch(r"[A-Za-z0-9._-]+\.json", filename) or filename.startswith(
            "."
        ):
            raise ValueError("Invalid terminology resource filename")
        path = root / filename
        if path.is_symlink() or not path.is_file():
            raise ValueError("Terminology resource must be a local regular file")
        data = path.read_bytes()
        if not isinstance(expected, str) or digest(data) != expected:
            raise ValueError("Terminology file digest mismatch")
        resource = json.loads(data, object_pairs_hook=_unique_items)
        kind, url, version = (
            resource.get(k) for k in ("resourceType", "url", "version")
        )
        if (
            kind not in RESOURCE_TYPES
            or not isinstance(url, str)
            or not re.fullmatch(r"(?:https?://|urn:)[^\s|]+", url)
            or not isinstance(version, str)
            or not version
        ):
            raise ValueError("Versioned terminology resource required")
        key = kind, url, version
        if (kind, url) in seen:
            raise ValueError("Ambiguous terminology canonical")
        seen.add((kind, url))
        resources[key] = data
    return manifest, resources


def disallow_replacements(cache, suite, resources):
    folders = [package_dir(cache, key) for key in packages(suite)]
    if suite == "MIMIC":
        folders.append(cache / "mimic")
    urls = {(kind, url) for kind, url, _ in resources}
    for folder in folders:
        for resource_type in RESOURCE_TYPES:
            for path in folder.glob(resource_type + "-*.json"):
                resource = json.loads(path.read_bytes())
                key = resource_type, resource.get("url")
                if key not in urls:
                    continue
                identity = (*key, resource.get("version"))
                # Coexistence is safe only when a distinct version is explicitly
                # requested. Keep the default canonical unambiguous.
                raise ValueError(
                    "Terminology pack overlaps pinned resources: " + str(identity)
                )


def stage_terminology(local, resources):
    """Reject collisions with built-in fragments before loading the local context."""
    generated = {
        (obj["resourceType"], obj["url"])
        for path in local.glob("*.json")
        if (obj := json.loads(path.read_bytes())).get("resourceType") in RESOURCE_TYPES
    }
    for kind, url, _ in resources:
        if (kind, url) in generated:
            raise ValueError(
                "Terminology pack overlaps generated local fragments: " + url
            )
    for number, data in enumerate(resources.values()):
        (local / f"terminology-{number}.json").write_bytes(data)


def execute_offline(
    requests, suite, cache, *, terminology_dir=None, wrappers=(), locked_pack=None
):
    """Return native HL7 outcomes with optional versioned offline terminology."""
    if terminology_dir is None:
        yield from execute(requests, suite, cache, wrappers=wrappers)
        return
    _, resources = (
        locked_pack if locked_pack is not None else read_pack(terminology_dir)
    )
    cache = Path(cache).resolve()
    verify(cache, suite)
    disallow_replacements(cache, suite, resources)
    core, *guides = SUITES[suite]
    if suite == "MIMIC":
        guides.append(str(cache / "mimic"))
    java = tool("java")
    version = run([java, "-version"], capture_output=True, check=True).stderr
    if not re.search(rb'version "21[."]', version):
        raise RuntimeError("Java 21 required. Set JAVA_HOME.")
    jar = str(cache / "validator_cli.jar")
    with TemporaryDirectory(dir=cache) as tmp:
        directory = Path(tmp)
        local = directory / "resources"
        local.mkdir()
        fragments(package_dir(cache, core), local)
        for number, wrapper in enumerate(wrappers):
            if not wrapper.get("url", "").startswith(
                "https://gnn.invalid/StructureDefinition/"
            ):
                raise ValueError("A qualification host must have a test canonical")
            (local / f"host-{number}.json").write_bytes(canonical(wrapper))
        stage_terminology(local, resources)
        run([tool("javac"), "-proc:none", "-cp", jar, "-d", tmp, BRIDGE], check=True)
        command = [
            java,
            "-Xmx3g",
            "-XX:ActiveProcessorCount=3",
            "-Duser.home=" + str(cache / "home"),
            "-Djava.io.tmpdir=" + tmp,
            "-cp",
            tmp + os.pathsep + jar,
            "OfflineValidation",
            core.split("#")[1],
            core,
            *guides,
            str(local),
        ]
        with (
            (directory / "requests").open("w+b") as inputs,
            (directory / "responses").open("w+b") as outputs,
        ):
            count = 0
            for raw, assertions, snapshot in requests:
                inputs.write(
                    canonical(
                        dict(
                            data=b64encode(raw).decode(),
                            profiles=list(assertions),
                            snapshot=snapshot,
                        )
                    )
                    + b"\n"
                )
                count += 1
            inputs.seek(0)
            result = run(
                command,
                stdin=inputs,
                stdout=outputs,
                stderr=PIPE,
                cwd=directory,
                timeout=max(240, 10 * count),
            )
            if result.returncode:
                raise RuntimeError(
                    f"Offline HL7 {suite} engine failed ({result.returncode})"
                )
            outputs.seek(0)
            for line in outputs:
                if line.startswith(b"FHIR-RESULT:"):
                    count -= 1
                    yield json.loads(b64decode(line[12:].strip(), validate=True))
            if count:
                raise RuntimeError("Validator result count mismatch")


def pack_receipt(
    raw, outcome, suite, terminology_dir, profiles=(), *, wrappers=(), locked_pack=None
):
    manifest, _ = locked_pack if locked_pack is not None else read_pack(terminology_dir)
    result = receipt(raw, outcome, suite, profiles, wrappers=wrappers)
    result.pop("receipt_sha256")
    result.update(
        schema="gnn-fhir-validation-with-terminology/v1",
        terminology_sha256=digest(canonical(manifest)),
        terminology_adapter_sha256=file_hash(__file__),
    )
    return result | {"receipt_sha256": digest(canonical(result))}


def validate_with_terminology(raw, suite, cache, terminology_dir, profiles=()):
    profiles = sorted(set(profiles))
    pack = read_pack(terminology_dir)
    (result,) = execute_offline(
        [(raw, profiles, False)],
        suite,
        cache,
        terminology_dir=terminology_dir,
        locked_pack=pack,
    )
    return pack_receipt(raw, result, suite, terminology_dir, profiles, locked_pack=pack)


def require_conformant_with_terminology(
    raw, proof, suite, terminology_dir, profiles=()
):
    expected = pack_receipt(raw, proof["outcome"], suite, terminology_dir, profiles)
    if expected != proof or expected["status"] != "conformant":
        raise ValueError("Incomplete conformance or mismatched terminology receipt")
    return expected["receipt_sha256"]
