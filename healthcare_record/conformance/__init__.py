"""Offline HL7 instance validation. Receipts are integrity checks, not signatures."""

import base64
import json
import hashlib
import os
import re
from hashlib import sha256
from pathlib import Path
from shutil import which
from subprocess import run, PIPE
from tempfile import TemporaryDirectory

from .pins import VALIDATOR, PACKAGES, MIMIC_IG, CONCEPTS

BRIDGE = Path(__file__).with_name("OfflineValidation.java")
R4 = "hl7.fhir.r4.core#4.0.1"
R5 = "hl7.fhir.r5.core#5.0.0"
SUITES = {
    "R4": (R4, "hl7.terminology.r4#7.5.0"),
    "R5": (R5, "hl7.terminology.r5#7.2.0"),
    "IPS": (R4, "hl7.fhir.uv.ips#2.0.1"),
    "USCore": (R4, "hl7.fhir.us.core#9.0.0"),
    "MIMIC": (R4, "hl7.terminology.r4#7.5.0", "hl7.fhir.us.core#4.0.0"),
}
XVER = "hl7.fhir.xver-extensions#0.1.0"


def digest(data):
    return sha256(data).hexdigest()


def canonical(o):
    return json.dumps(
        o, sort_keys=True, allow_nan=False, separators=(",", ":")
    ).encode()


def file_hash(path):
    with open(path, "rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def packages(suite):
    names = set(SUITES[suite]) | {XVER}
    queue = list(names)
    while queue:
        for dep in PACKAGES[queue.pop()]["dependencies"]:
            if dep not in names:
                names.add(dep)
                queue.append(dep)
    return sorted(names)


def tree(root):
    value = sha256()
    for path in sorted(root.glob("*.json")):
        if not path.name.startswith("."):
            value.update(path.name.encode() + b"\0" + file_hash(path).encode() + b"\n")
    return value.hexdigest()


def package_dir(cache, package):
    return Path(cache) / "home/.fhir/packages" / package / "package"


def verify(cache, suite):
    if file_hash(cache / "validator_cli.jar") != VALIDATOR:
        raise ValueError("Unexpected HL7 validator binary")
    for name in packages(suite):
        if tree(package_dir(cache, name)) != PACKAGES[name]["tree"]:
            raise ValueError(f"Package content mismatch: {name}")
    if suite == "MIMIC" and tree(cache / "mimic") != MIMIC_IG:
        raise ValueError("Unexpected MIMIC guide content")


def fragments(core, folder):
    """Supply only enumerated codes from these three official release ValueSets."""
    for name in ("observation-vitalsignresult", "ucum-vitals-common", "languages"):
        source = core / f"ValueSet-{name}.json"
        vs = json.loads(source.read_bytes())
        (include,) = vs["compose"]["include"]
        if "exclude" in vs["compose"] or set(include) != {"system", "concept"}:
            raise ValueError("Unsupported fragment input")
        resource = dict(
            resourceType="CodeSystem",
            id="fragment-" + name,
            url=include["system"],
            name="VitalSignsFragment" + name.replace("-", ""),
            status="active",
            description="Fragment of codes explicitly enumerated in " + source.name,
            content="fragment",
            caseSensitive=True,
            concept=include["concept"],
        )
        (folder / f"{name}.json").write_text(json.dumps(resource))


def tool(name):
    default = Path("/opt/homebrew/opt/openjdk@21")
    path = Path(os.environ.get("JAVA_HOME", default)) / "bin" / name
    return str(path) if path.is_file() else which(name) or name


def execute(requests, suite, cache, *, wrappers=()):
    """Each item is (original JSON bytes, additional canonical profiles, snapshot flag)."""
    cache = Path(cache).resolve()
    verify(cache, suite)
    core, *guides = SUITES[suite]
    if suite == "MIMIC":
        guides.append(str(cache / "mimic"))
    java = tool("java")
    version = run([java, "-version"], capture_output=True, check=True).stderr
    if not re.search(rb'version "21[."]', version):
        raise RuntimeError("Java 21 required. Set JAVA_HOME.")
    jar = str(cache / "validator_cli.jar")
    with TemporaryDirectory(dir=cache) as d:
        folder = Path(d)
        local = folder / "fragments"
        local.mkdir()
        fragments(package_dir(cache, core), local)
        for i, wrapper in enumerate(wrappers):
            if not wrapper.get("url", "").startswith(
                "https://gnn.invalid/StructureDefinition/"
            ):
                raise ValueError("A qualification host must have a test canonical")
            (local / f"host-{i}.json").write_bytes(canonical(wrapper))
        run([tool("javac"), "-proc:none", "-cp", jar, "-d", d, BRIDGE], check=True)
        command = [
            java,
            "-Xmx3g",
            "-XX:ActiveProcessorCount=3",
            "-Duser.home=" + str(cache / "home"),
            "-Djava.io.tmpdir=" + d,
            "-cp",
            d + os.pathsep + jar,
            "OfflineValidation",
            core.split("#")[1],
            core,
            *guides,
            str(local),
        ]
        with (
            (folder / "input").open("w+b") as data,
            (folder / "output").open("w+b") as out,
        ):
            count = 0
            for raw, profiles, snapshot in requests:
                data.write(
                    canonical(
                        dict(
                            data=base64.b64encode(raw).decode(),
                            profiles=list(profiles),
                            snapshot=snapshot,
                        )
                    )
                    + b"\n"
                )
                count += 1
            data.seek(0)
            result = run(
                command,
                stdin=data,
                stdout=out,
                stderr=PIPE,
                cwd=folder,
                timeout=max(240, 10 * count),
            )
            if result.returncode:
                hint = re.findall(rb"\b[\w.]+(?:Error|Exception)\b", result.stderr)
                raise RuntimeError(
                    f"Offline HL7 {suite} engine failed ({result.returncode}, {hint[:3]!r})."
                )
            out.seek(0)
            for line in out:
                if line.startswith(b"FHIR-RESULT:"):
                    count -= 1
                    yield json.loads(base64.b64decode(line[12:].strip(), validate=True))
            if count:
                raise RuntimeError("Validator result count mismatch")


def issue_id(issue):
    return next(
        (
            e["valueCode"]
            for e in issue.get("extension", ())
            if e["url"].endswith("operationoutcome-message-id") and "valueCode" in e
        ),
        issue["code"],
    )


def local_match(doc, issue, suite):
    """Resolve a specific skipped binding only by a positive, directly enumerated witness."""
    text = issue.get("details", {}).get("text", "")
    match = re.search(r"value set (\S+) because there is no terminology service", text)
    if not match or len(issue.get("expression", [])) != 1:
        return
    requested = match[1]
    release = SUITES[suite][0].split("#")[1]
    versions = [
        k for k in CONCEPTS if k == requested or k.partition("|")[0] == requested
    ]
    for key in versions:
        if key.startswith("http://mimic.mit.edu/"):
            if suite != "MIMIC":
                continue
        elif not key.endswith("|" + release):
            continue
        parts = re.sub(r"/\*[^*]+\*/", "", issue["expression"][0]).split(".")
        if parts[0] != doc.get("resourceType"):
            return
        node = doc
        for field in parts[1:]:
            piece = re.fullmatch(r"([A-Za-z][A-Za-z0-9]*)(?:\[(\d+)\])?", field)
            if not piece or not isinstance(node, dict):
                return
            node = node.get(piece[1])
            if piece[2]:
                if not isinstance(node, list) or int(piece[2]) >= len(node):
                    return
                node = node[int(piece[2])]
        if not isinstance(node, dict):
            return
        if not isinstance(node.get("coding"), list):
            return
        for coding in node.get("coding", []):
            if (
                isinstance(coding, dict)
                and not coding.get("version")
                and [coding.get("system"), coding.get("code")]
                in CONCEPTS[key]["explicit"]
            ):
                return {
                    "value_set": key,
                    "source_sha256": CONCEPTS[key]["source_sha256"],
                }


def _unique_items(pairs):
    values = dict(pairs)
    if len(values) != len(pairs):
        raise ValueError("Duplicate object property")
    return values


def _bad_constant(value):
    raise ValueError("Non-finite JSON token")


def evaluate(raw, outcome, suite):
    if outcome.get("resourceType") != "OperationOutcome" or not outcome.get("issue"):
        return "unresolved", []
    try:
        doc = json.loads(
            raw, object_pairs_hook=_unique_items, parse_constant=_bad_constant
        )
    except (ValueError, UnicodeError):
        return "invalid", []
    if not isinstance(doc, dict) or not isinstance(doc.get("resourceType"), str):
        return "invalid", []
    flags = set()
    matches = []
    for number, issue in enumerate(outcome["issue"]):
        code = issue_id(issue)
        msg = issue.get("details", {}).get("text", "").lower()
        if issue["severity"] == "information" and code in {
            "TERMINOLOGY_TX_NOSVC_BOUND_REQ",
            "TERMINOLOGY_TX_NOSVC_BOUND_EXT",
        }:
            local = local_match(doc, issue, suite)
            if local:
                matches.append(local | {"issue": number})
                continue
        if (
            "NOSVC" in code
            or code == "UNKNOWN_CODESYSTEM"
            or any(
                k in msg
                for k in (
                    "could not confirm",
                    "cannot be validated",
                    "unable to resolve",
                    "cannot be resolved",
                    "unable to validate",
                    "not known",
                    "is unknown",
                    "could not be found",
                    "could not resolve",
                    "unable to find",
                    "unknown profile",
                    "no terminology service",
                    "not checked",
                    "unable to check",
                    "not validated",
                    "could not be evaluated",
                    "not supported",
                    "could not be loaded",
                    "not able to validate",
                    "could not be validated",
                    "can't be checked",
                    "has been skipped",
                )
            )
        ):
            flags.add("unresolved")
        elif issue["severity"] not in {
            "error",
            "fatal",
            "warning",
            "information",
            "success",
        }:
            flags.add("unresolved")
        elif issue["severity"] in ("error", "fatal"):
            flags.add("invalid")
        elif "extensible" in msg or "no suitable code" in msg:
            flags.add("manual_review")
        elif issue["severity"] == "warning" and not (
            code.endswith("#dom-6")
            or code in {"All_observations_should_have_a_performer", "MSG_DRAFT"}
            or (
                suite == "MIMIC"
                and code == "Type_Specific_Checks_DT_DateTime_Reasonable"
            )
            or code == "Type_Specific_Checks_DT_URL_Resolve"
            and isinstance(issue.get("expression"), list)
            and bool(issue["expression"])
            and all(
                isinstance(loc, str)
                and ".identifier[" in loc
                and loc.endswith(".system")
                for loc in issue.get("expression", [])
            )
        ):
            flags.add("manual_review")
    return next(
        (s for s in ("invalid", "unresolved", "manual_review") if s in flags),
        "conformant",
    ), matches


def receipt(raw, outcome, suite, profiles=(), *, wrappers=()):
    if not isinstance(raw, bytes):
        raise TypeError("Validation requires original JSON bytes")
    status, matches = evaluate(raw, outcome, suite)
    proof = dict(
        schema="gnn-fhir-validation/v1",
        validator="7.0.10",
        validator_sha256=VALIDATOR,
        bridge_sha256=file_hash(BRIDGE),
        rules_sha256=file_hash(__file__),
        pins_sha256=file_hash(Path(__file__).with_name("pins.py")),
        release=SUITES[suite][0].split("#")[1],
        suite=suite,
        packages=packages(suite),
        wrappers_sha256=digest(canonical(wrappers)),
        profiles=sorted(set(profiles)),
        source_sha256=digest(raw),
        status=status,
        local_binding_witnesses=matches,
        outcome=outcome,
    )
    return proof | {"receipt_sha256": digest(canonical(proof))}


def require_conformant(raw, proof, suite, profiles=()):
    """Accept an integrity-protected receipt from a trusted execution of this adapter."""
    expected = receipt(raw, proof["outcome"], suite, profiles)
    if proof != expected or expected["status"] != "conformant":
        raise ValueError(
            "Incomplete FHIR conformance or mismatched source, profiles or validator"
        )
    return expected["receipt_sha256"]


def validate(raw, suite, cache, profiles=()):
    profiles = sorted(set(profiles))
    (result,) = execute([(raw, profiles, False)], suite, cache)
    return receipt(raw, result, suite, profiles)


def snapshot(raw, suite, cache):
    (result,) = execute([(raw, (), True)], suite, cache)
    if result.get("resourceType") != "StructureDefinition" or not result.get(
        "snapshot", {}
    ).get("element"):
        raise ValueError("Unable to generate a profile snapshot")
    return result
