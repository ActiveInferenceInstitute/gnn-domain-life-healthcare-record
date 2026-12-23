"""Compile all supplied FHIR occurrences and all catalog element counts to GNN."""

from base64 import b64encode
from collections import Counter
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import re
import subprocess

from .bindings import BaseBindings
from .catalog import RELEASES, read_catalog
from .fields import dump, load, pointer, read_record


def digest(text):
    return sha256(text.encode()).hexdigest()


def variable(prefix, *parts):
    return prefix + digest(dump(parts))[:24]


def token(row):
    if row["kind"] == "object":
        return "{"
    if row["kind"] == "array":
        return "["
    if row["kind"] == "number":
        return row["value"]
    return dump(row["value"])


def document(title, description, values, edges, footer):
    declarations = "\n".join(
        f"{key}[{len(value)},type=int]" for key, value in values.items()
    )
    assignments = "\n".join(
        key + "={" + ",".join(map(str, value)) + "}" for key, value in values.items()
    )
    return f"""# {title}

## GNNSection
ActInfPOMDP

## GNNVersionAndFlags
GNN v1

## ModelName
{title}

## ModelAnnotation
{description}

## StateSpaceBlock
{declarations}

## Connections
{edges}

## InitialParameterization
{assignments}

## Time
Static

## Footer
{footer}
"""


def compile_record(catalog, record):
    release = catalog["release"]
    rows = BaseBindings(catalog).annotate(record)
    schema = {}
    for canonical, definition in catalog["definitions"].items():
        for element, spec in definition["fields"].items():
            key = variable("c", release, canonical, element)
            schema[key] = {
                "definition": canonical,
                "element": element,
                "type": [item["code"] for item in spec.get("type", [])],
                "min": spec.get("min"),
                "max": spec.get("max"),
            }
    counts = Counter()
    nodes = {}
    values = {}
    edges = []
    for row in rows:
        name = variable("v", release, row["pointer"])
        path = row["path"]
        parent = variable("v", release, pointer(path[:-1])) if path else None
        if parent:
            edges.append(f"{name}>{parent}")
        binding = row["schema"]
        field = None
        if binding:
            field = variable("c", release, binding["definition"], binding["element"])
            if field not in schema:
                raise ValueError("Unknown catalog reference")
            counts[field] += 1
        nodes[name] = {
            "pointer": row["pointer"],
            "kind": row["kind"],
            "parent": parent,
            "key": path[-1] if path else None,
            "schema_variable": field,
            "schema": binding,
        }
        values[name] = token(row).encode("ascii")
    if len(nodes) != len(rows) or len(schema) != sum(
        len(d["fields"]) for d in catalog["definitions"].values()
    ):
        raise ValueError("Variable ID collision")
    instance = document(
        f"FHIR {release} complete supplied record",
        "Each variable contains JSON token bytes. Children point to their parent container. "
        "The deterministic operator assembles the ordered tree using the binding map.",
        values,
        "\n".join(edges),
        "Bindings and tree keys are in bindings.json. Run the field compiler to regenerate.",
    )
    totals = {name: [counts[name]] for name in schema}
    totals["total_bound"] = [sum(counts.values())]
    inventory = document(
        f"FHIR {release} catalog occurrence counts",
        "Each catalog element has one expected occurrence count. Count includes containers "
        "and their instances. Zero means this exact schema binding was unused.",
        totals,
        "\n".join(f"{name}>total_bound" for name in schema),
        "Catalog membership and occurrence links are in bindings.json.",
    )
    manifest = {
        "release": release,
        "version": catalog["version"],
        "catalog_sha256": digest(dump(catalog)),
        "record_sha256": digest(dump(record)),
        "instance_sha256": digest(instance),
        "schema_sha256": digest(inventory),
        "nodes": nodes,
        "schema": schema,
    }
    return instance, inventory, manifest


def parameters(source):
    if (
        "## StateSpaceBlock\n" not in source
        or "## InitialParameterization\n" not in source
    ):
        raise ValueError("Missing field declarations or parameters")
    declarations = source.split("## StateSpaceBlock\n", 1)[1].split("\n\n##", 1)[0]
    assignments = source.split("## InitialParameterization\n", 1)[1].split("\n\n##", 1)[
        0
    ]
    values = {}
    for decl, assignment in zip(
        declarations.splitlines(), assignments.splitlines(), strict=True
    ):
        match = re.fullmatch(
            r"([cv][a-f0-9]{24}|total_bound)\[([0-9]+),type=int\]", decl
        )
        if not match:
            raise ValueError("Invalid deterministic declaration")
        key, size = match.groups()
        name, literal = assignment.split("=", 1)
        if (
            key != name
            or key in values
            or not re.fullmatch(r"\{[0-9]+(,[0-9]+)*\}", literal)
        ):
            raise ValueError("Invalid deterministic assignment")
        values[key] = list(map(int, literal[1:-1].split(",")))
        if len(values[key]) != int(size):
            raise ValueError("Field dimension mismatch")
    return values


def encoded(text):
    return b64encode(text.encode("ascii")).decode("ascii")


def render(instance, inventory, manifest):
    if (
        digest(instance) != manifest["instance_sha256"]
        or digest(inventory) != manifest["schema_sha256"]
    ):
        raise ValueError("GNN digest mismatch")
    if manifest["release"] not in RELEASES or not re.fullmatch(
        "[a-f0-9]{64}", manifest["record_sha256"]
    ):
        raise ValueError("Invalid release or digest")
    values = parameters(instance)
    totals = parameters(inventory)
    bound = totals.pop("total_bound")
    if list(values) != list(manifest["nodes"]) or list(totals) != list(
        manifest["schema"]
    ):
        raise ValueError("Binding inventory differs from GNN variables")
    lines = []
    for name, node in manifest["nodes"].items():
        if (
            node["kind"] not in {"object", "array", "scalar", "number"}
            or (node["parent"] is not None and node["parent"] not in values)
            or (
                node["schema_variable"] is not None
                and node["schema_variable"] not in totals
            )
        ):
            raise ValueError("Invalid field binding")
        key = node["key"]
        label = encoded(dump(key) + ":") if isinstance(key, str) else "-"
        payload = b64encode(bytes(values[name])).decode("ascii")
        lines.append(
            " ".join(
                [
                    name,
                    node["parent"] or "-",
                    node["schema_variable"] or "-",
                    label,
                    node["kind"],
                    payload,
                ]
            )
        )
    edges = "\n".join(
        f"{name}>{node['parent']}"
        for name, node in manifest["nodes"].items()
        if node["parent"]
    )
    if f"## Connections\n{edges}\n\n##" not in instance:
        raise ValueError("GNN field graph differs from its bindings")
    totals_edges = "\n".join(f"{name}>total_bound" for name in totals)
    if f"## Connections\n{totals_edges}\n\n##" not in inventory:
        raise ValueError("GNN count graph differs from its bindings")
    template = Path(__file__).with_name("reconstruct.jl").read_text()
    return (
        template.replace("INSTANCE_DATA", "\n".join(lines))
        .replace(
            "SCHEMA_COUNTS",
            "\n".join(f"{key} {value[0]}" for key, value in totals.items()),
        )
        .replace("BOUND_TOTAL", str(bound[0]))
        .replace("RECORD_DIGEST", manifest["record_sha256"])
    )


def coverage(manifest):
    nodes = manifest["nodes"]
    return {
        "release": manifest["release"],
        "record_sha256": manifest["record_sha256"],
        "schema_variables": len(manifest["schema"]),
        "instance_variables": len(nodes),
        "scalar_variables": sum(
            node["kind"] in ("scalar", "number") for node in nodes.values()
        ),
        "distinct_schema_bindings": len(
            {n["schema_variable"] for n in nodes.values() if n["schema_variable"]}
        ),
        "unresolved_pointers": [
            n["pointer"] for n in nodes.values() if not n["schema_variable"]
        ],
    }


def compile_fields(release, record_path, output):
    instance, inventory, manifest = compile_record(
        read_catalog(release), read_record(record_path)
    )
    generated = render(instance, inventory, manifest)
    report = coverage(manifest)
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists():
        raise ValueError("Use a new output directory")
    with TemporaryDirectory(dir=output.parent) as tmp:
        root = Path(tmp)
        for file, data in (
            ("instance.gnn.md", instance),
            ("schema.gnn.md", inventory),
            ("bindings.json", dump(manifest)),
            ("coverage.json", dump(report)),
            ("reconstruct.jl", generated),
        ):
            (root / file).write_text(data)
        root.rename(output)
    return report


def verify_fields(output):
    manifest = load((output / "bindings.json").read_bytes())
    instance = (output / "instance.gnn.md").read_text()
    inventory = (output / "schema.gnn.md").read_text()
    script = render(instance, inventory, manifest)
    if (output / "reconstruct.jl").read_text() != script:
        raise ValueError("Julia program differs from its GNN inputs")
    if coverage(manifest) != load((output / "coverage.json").read_bytes()):
        raise ValueError("Coverage report differs from the manifest")
    run = subprocess.run(
        ["julia", "--startup-file=no", "-"],
        input=script,
        text=True,
        capture_output=True,
        timeout=120,
    )
    if run.returncode:
        raise ValueError("Julia reconstruction failed: " + run.stderr[:300])
    record = load(run.stdout, preserve_numbers=True)
    original = compile_record(read_catalog(manifest["release"]), record)
    if original != (instance, inventory, manifest):
        raise ValueError(
            "Julia reconstruction failed re-compilation against bundled catalog"
        )
    return coverage(manifest) | {
        "native_reconstruction": True,
        "all_counts_verified": True,
    }
