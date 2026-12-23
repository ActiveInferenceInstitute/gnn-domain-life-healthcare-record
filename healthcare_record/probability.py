"""Source-bound synthetic probability cases for clinical record fields.

The catalog emits local field witnesses. Clinical and profile-wide validity
require a separate validator. The record path retains the supplied value
lexemes in the deterministic representation and exposes projections here.
"""

from base64 import b64decode
from binascii import Error as Base64Error
from collections import Counter, defaultdict
from datetime import date, datetime
from decimal import Decimal
from hashlib import sha256
from math import asinh, isfinite, log
import re

from .bindings import BaseBindings
from .catalog import read_catalog
from .fields import Number, dump, index, pointer, restore
from .references import audit as reference_audit

FHIR_TYPE_EXTENSION = (
    "http://hl7.org/fhir/StructureDefinition/structuredefinition-fhir-type"
)
SYSTEM_TYPES = {
    "Boolean": "boolean",
    "Date": "date",
    "DateTime": "dateTime",
    "Decimal": "decimal",
    "Integer": "integer",
    "String": "string",
    "Time": "time",
}
INTEGER_LIMITS = {
    "integer": (-(2**31), 2**31 - 1),
    "integer64": (-(2**63), 2**63 - 1),
    "unsignedInt": (0, 2**31 - 1),
    "positiveInt": (1, 2**31 - 1),
}
URI_TYPES = {"canonical", "uri", "url", "oid", "uuid"}
TEXT_TYPES = {"id", "markdown", "string", "xhtml"}
DATE_TYPES = {"date", "dateTime", "instant", "time"}
PRIMITIVE_TYPES = (
    URI_TYPES
    | TEXT_TYPES
    | DATE_TYPES
    | INTEGER_LIMITS.keys()
    | {"boolean", "decimal", "base64Binary", "code"}
)
POSITIVE_QUANTITY_TYPES = {"Age", "Distance", "Duration", "Count"}
SYNTHETIC_PRIOR = "gnn-life-healthcare synthetic prior v1"


def source_id(*parts):
    return sha256(dump(list(parts)).encode()).hexdigest()[:24]


def designation(type_row):
    """Resolve FHIRPath primitives via the declared FHIR wire datatype."""
    for extension in type_row.get("extension", []):
        if extension.get("url") == FHIR_TYPE_EXTENSION:
            return extension["valueUrl"].removeprefix(
                "http://hl7.org/fhir/StructureDefinition/"
            )
    code = type_row["code"]
    prefix = "http://hl7.org/fhirpath/System."
    return SYSTEM_TYPES[code[len(prefix) :]] if code.startswith(prefix) else code


class Inventory:
    """Resolve local and cross-definition contentReference edges in a snapshot."""

    def __init__(self, catalog):
        self.catalog = catalog
        self.release = catalog["release"]
        self.definitions = catalog["definitions"]
        self.canonicals = defaultdict(list)
        self.children = defaultdict(list)
        for canonical, definition in self.definitions.items():
            self.canonicals[canonical.split("|", 1)[0]].append(canonical)
            for element, field in definition["fields"].items():
                parent, dot, name = element.rpartition(".")
                if dot and ":" not in name and not field.get("sliceName"):
                    self.children[(canonical, parent)].append((element, name, field))
        self.core = BaseBindings(catalog).core

    def resolve(self, canonical, element):
        seen = set()
        while True:
            if (canonical, element) in seen:
                raise ValueError(f"Content reference cycle at {canonical} {element}")
            seen.add((canonical, element))
            field = self.definitions[canonical]["fields"][element]
            ref = field.get("contentReference")
            if ref is None:
                return canonical, element, field
            target, delimiter, name = ref.partition("#")
            if not delimiter or not name:
                raise ValueError(f"Malformed contentReference: {ref}")
            choices = (
                [canonical]
                if not target
                else [target]
                if target in self.definitions
                else self.canonicals[target]
            )
            choices = [c for c in choices if name in self.definitions[c]["fields"]]
            if len(choices) != 1:
                raise ValueError(f"Unresolved or ambiguous contentReference: {ref}")
            canonical, element = choices[0], name

    def metadata(self, canonical, element, field):
        target, target_element, resolved = self.resolve(canonical, element)
        definition = self.definitions[canonical]
        fixed = {key: value for key, value in field.items() if key.startswith("fixed")}
        if len(fixed) > 1:
            raise ValueError(f"Ambiguous fixed value: {element}")
        parent = element.rsplit(".", 1)[0] if "." in element else None
        parent_id = (
            f"fhir:{self.release}:{source_id(canonical, parent)}"
            if parent in definition["fields"]
            else None
        )
        return {
            "source": "FHIR",
            "release": self.release,
            "release_version": self.catalog["version"],
            "field_id": f"fhir:{self.release}:{source_id(canonical, element)}",
            "canonical": canonical,
            "element": element,
            "schema_path": field["path"],
            "parent_field_id": parent_id,
            "definition_type": definition["type"],
            "definition_kind": definition["kind"],
            "abstract_definition": definition["abstract"],
            "min": field["min"],
            "max": None if field["max"] == "*" else int(field["max"]),
            "branch_types": sorted({designation(t) for t in resolved.get("type", [])}),
            "type_declarations": resolved.get("type", []),
            "binding": field.get("binding"),
            "slice": field.get("sliceName"),
            "slicing": field.get("slicing"),
            "constraints": [c["key"] for c in field.get("constraint", [])],
            "pattern": {k: v for k, v in field.items() if k.startswith("pattern")},
            "bounds": {
                k: v for k, v in field.items() if k.startswith(("minValue", "maxValue"))
            },
            "content_reference": (
                {"definition": target, "element": target_element}
                if (target, target_element) != (canonical, element)
                else None
            ),
            "fixed": fixed,
        }


def stochastic(identifier, family, role, metadata, observations, **parameters):
    return {
        "id": identifier,
        "family": family,
        "observations": observations,
        **parameters,
        "metadata": metadata | {"role": role, "parameter_provenance": SYNTHETIC_PRIOR},
    }


def deterministic(identifier, role, metadata, value, *, check, **condition):
    if check == "container_type":
        constraint = {"kind": value, "actual": {} if value == "object" else []}
    elif role == "prohibited":
        constraint = {"kind": "absent", "actual": None}
    else:
        constraint = {"kind": "equal", "actual": value, "expected": value}
    return {
        "id": identifier,
        "family": "deterministic",
        "constraint": constraint,
        "metadata": metadata
        | {"role": role, "witness": value, "check": check, **condition},
    }


def _categorical(identifier, role, metadata, value, labels):
    observations = [] if value is None else [labels.index(value)]
    return stochastic(
        identifier,
        "dirichlet_categorical",
        role,
        metadata | {"labels": labels},
        observations,
        concentration=[1.0] * len(labels),
    )


def _integer(value, *, allow_string=False):
    if isinstance(value, Number):
        decimal = Decimal(value.token)
        if decimal == decimal.to_integral_value():
            return int(decimal)
    elif type(value) is int:
        return value
    elif (
        allow_string
        and isinstance(value, str)
        and re.fullmatch(r"-?(?:0|[1-9]\d*)", value)
    ):
        return int(value)
    raise ValueError("Expected a finite integer representation")


def _decimal(value):
    decimal = Decimal(value.token if isinstance(value, Number) else str(value))
    if not decimal.is_finite():
        raise ValueError("Expected a finite decimal")
    return decimal


def _decimal_projection(decimal):
    # asinh is approximately log(2*x) for large magnitude, preserving sign.
    value = float(decimal)
    if isfinite(value):
        return asinh(value)
    magnitude = (decimal.copy_abs().adjusted() + 1) * log(10)
    return magnitude if decimal > 0 else -magnitude


def _length_case(identifier, metadata, value, units):
    return stochastic(
        identifier,
        "gamma_poisson",
        "observed_length",
        metadata
        | {
            "projection": "length",
            "units": units,
        },
        [] if value is None else [value],
        shape=2.0,
        rate=0.05,
    )


def _normal(identifier, metadata, value, *, family="gaussian"):
    return stochastic(
        identifier,
        family,
        "value",
        metadata,
        [] if value is None else [value],
        mean=0.0,
        variance=4.0,
        noise=1.0,
    )


def _shape(value):
    if value.startswith("#"):
        return "fragment"
    if value.lower().startswith("urn:uuid:"):
        return "uuid"
    if value.lower().startswith("urn:oid:"):
        return "oid"
    if "|" in value and re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", value):
        return "versioned_absolute"
    if re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", value):
        return "absolute"
    return "relative"


def _temporal(value, datatype):
    if not isinstance(value, str):
        raise ValueError("Expected temporal lexical value")
    if datatype == "time":
        if not re.fullmatch(
            r"(?:[01][0-9]|2[0-3]):[0-5][0-9]:(?:[0-5][0-9]|60)(?:\.[0-9]+)?", value
        ):
            raise ValueError("Expected FHIR time")
        hh, mm, ss = value.split(":")
        seconds = int(hh) * 3600 + int(mm) * 60 + float(ss)
        return min(int(seconds) // 3600, 23), "hour_of_day"
    civil = re.fullmatch(r"\d{4}(?:-\d{2}(?:-\d{2})?)?", value)
    if civil and datatype != "instant":
        parts = value.split("-")
        epoch = date(*(list(map(int, parts)) + [1] * (3 - len(parts)))).toordinal()
        return (epoch - date(1970, 1, 1).toordinal()) / 365.2425, {
            1: "year",
            2: "month",
            3: "day",
        }[len(parts)]
    if datatype == "date" or not re.fullmatch(
        r"\d{4}-\d{2}-\d{2}T(?:[01]\d|2[0-3]):[0-5]\d:(?:[0-5]\d|60)"
        r"(?:\.\d+)?(?:Z|[+-](?:(?:0\d|1[0-3]):[0-5]\d|14:00))",
        value,
    ):
        raise ValueError("Expected FHIR dateTime with seconds and explicit timezone")
    # Python does not accept FHIR's possible leap second in ISO input.
    leap = bool(re.search(r":60(?=[.Z+-])", value))
    parseable = re.sub(r":60(?=[.Z+-])", ":59", value) if leap else value
    point = datetime.fromisoformat(parseable)
    return (point.timestamp() + leap) / (365.2425 * 86400), "timestamp"


def _encoded_binary_length(value):
    if not isinstance(value, str):
        raise ValueError("Expected a base64 string")
    try:
        return len(b64decode("".join(value.split()), validate=True))
    except (ValueError, Base64Error) as exc:
        raise ValueError("Invalid base64 witness") from exc


def _reference_kind(value):
    if not isinstance(value, dict):
        raise ValueError("Expected a Reference object")
    if reference := value.get("reference"):
        return _shape(reference)
    return "logical" if "identifier" in value else "display_only"


def _object_case(identifier, datatype, metadata, value):
    if value is not None and not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object for {datatype}")
    if datatype == "Reference":
        return _categorical(
            identifier,
            "reference_form",
            metadata | {"projection": "linkage form"},
            None if value is None else _reference_kind(value),
            [
                "fragment",
                "uuid",
                "oid",
                "versioned_absolute",
                "absolute",
                "relative",
                "logical",
                "display_only",
            ],
        )
    return deterministic(
        identifier,
        "structured_value",
        metadata,
        "object",
        check="container_type",
        delegated_to_children=True,
    )


def _primitive_case(identifier, datatype, metadata, value):
    if datatype == "boolean":
        if value is not None and type(value) is not bool:
            raise ValueError("Expected FHIR boolean")
        return stochastic(
            identifier,
            "beta_bernoulli",
            "value",
            metadata,
            [] if value is None else [int(value)],
            alpha=1.5,
            beta=1.5,
        )
    if datatype in INTEGER_LIMITS:
        lower, upper = INTEGER_LIMITS[datatype]
        number = (
            None
            if value is None
            else _integer(value, allow_string=datatype == "integer64")
        )
        if number is not None and not lower <= number <= upper:
            raise ValueError(f"Out of range for {datatype}")
        # The sign and magnitude bands retain ordering and bounded observed support.
        labels = (
            [1, 2, 3, 4, 5]
            if lower == 1
            else [0, 1, 2, 3, 4, 5]
            if lower == 0
            else list(range(-5, 6))
        )
        band = (
            None
            if number is None
            else (
                0
                if number == 0
                else min(5, len(str(abs(number)))) * (1 if number > 0 else -1)
            )
        )
        return _categorical(
            identifier,
            "ordinal_value",
            metadata
            | {
                "projection": "signed base-10 digit count clipped at five",
                "raw_min": lower,
                "raw_max": upper,
            },
            band,
            labels,
        )
    if datatype == "decimal":
        number = None if value is None else _decimal(value)
        element = metadata.get("element", "").split(":")[0]
        if metadata.get(
            "definition_type"
        ) in POSITIVE_QUANTITY_TYPES and element.endswith(".value"):
            if number is not None and number < 0:
                raise ValueError("Expected nonnegative measurement")
            if number is not None and not isfinite(float(number)):
                raise ValueError("Measurement exceeds binary64 inference range")
            transformed = None if number is None else 1.0 + float(number)
            return _normal(
                identifier,
                metadata
                | {
                    "projection": "shift by one",
                    "units": "source unit",
                    "noise_units": "log scale",
                },
                transformed,
                family="lognormal",
            )
        return _normal(
            identifier,
            metadata
            | {
                "projection": "asinh",
                "units": "source unit",
                "noise_units": "transformed scale",
            },
            None if number is None else _decimal_projection(number),
        )
    if datatype in DATE_TYPES:
        projection, precision = (
            (None, None) if value is None else _temporal(value, datatype)
        )
        if datatype == "time":
            return _categorical(
                identifier,
                "time_of_day",
                metadata
                | {
                    "projection": "local hour bucket",
                    "units": "hour",
                },
                projection,
                list(range(24)),
            )
        return _normal(
            identifier,
            metadata
            | {
                "projection": "precision-aware lower endpoint relative to 1970-01-01",
                "precision": precision,
                "units": "tropical year",
                "noise_units": "year squared",
            },
            projection,
        )
    if datatype in URI_TYPES:
        if value is not None and not isinstance(value, str):
            raise ValueError(f"Expected string for {datatype}")
        return _categorical(
            identifier,
            "identifier_form",
            metadata | {"projection": "URI lexical form"},
            None if value is None else _shape(value),
            ["fragment", "uuid", "oid", "versioned_absolute", "absolute", "relative"],
        )
    if datatype == "code":
        if value is not None and (not isinstance(value, str) or not value):
            raise ValueError("Expected a nonempty code string")
        vocabulary = [None, "other"]
        if value is not None:
            # A local category is namespaced by this field. Never embed records' codes
            # in a reusable catalog or claim membership of a terminology value set.
            vocabulary[0] = "sha256:" + sha256(value.encode()).hexdigest()
        return _categorical(
            identifier,
            "code_token",
            metadata
            | {
                "projection": "observed token and other",
                "clinical_vocabulary_verified": False,
            },
            None if value is None else vocabulary[0],
            vocabulary,
        )
    if datatype == "base64Binary":
        size = None if value is None else _encoded_binary_length(value)
        return _length_case(identifier, metadata, size, "decoded byte")
    if value is not None and not isinstance(value, str):
        raise ValueError(f"Expected string for {datatype}")
    return _length_case(
        identifier,
        metadata,
        None if value is None else len(value),
        "Unicode code point",
    )


def value_case(identifier, datatype, metadata, value):
    metadata = metadata | {
        "datatype": datatype,
        "raw_source": "deterministic GNN bindings",
    }
    if datatype in PRIMITIVE_TYPES:
        return _primitive_case(identifier, datatype, metadata, value)
    return _object_case(identifier, datatype, metadata, value)


def cardinality_case(identifier, metadata, count):
    minimum, maximum = metadata["min"], metadata["max"]
    if count is not None and (
        type(count) is not int
        or count < minimum
        or (maximum is not None and count > maximum)
    ):
        raise ValueError(
            f"Cardinality violation for {metadata.get('element', identifier)}"
        )
    if minimum == maximum:
        return deterministic(
            identifier,
            "prohibited" if maximum == 0 else "fixed_cardinality",
            metadata,
            minimum,
            check="exact_count",
        )
    if maximum == 1:
        return stochastic(
            identifier,
            "beta_bernoulli",
            "occurrence",
            metadata | {"units": "field occurrence"},
            [] if count is None else [count],
            alpha=2.0,
            beta=2.0,
        )
    if maximum is None:
        return stochastic(
            identifier,
            "gamma_poisson",
            "multiplicity",
            metadata
            | {
                "projection": "count above lower bound",
                "units": "field occurrence",
            },
            [] if count is None else [count - minimum],
            shape=2.0,
            rate=1.0,
        )
    return _categorical(
        identifier,
        "bounded_multiplicity",
        metadata | {"units": "field occurrence"},
        count,
        list(range(minimum, maximum + 1)),
    )


def _local_witness(datatype):
    witnesses = {
        "boolean": True,
        "integer": -17,
        "integer64": "-4294967312",
        "positiveInt": 7,
        "unsignedInt": 0,
        "decimal": Number("0.125"),
        "date": "2026-03-01",
        "dateTime": "2026-03-01T13:00:00Z",
        "instant": "2026-03-01T13:00:00Z",
        "time": "12:30:00",
        "base64Binary": "dGVzdA==",
        "id": "synthetic-id",
        "uri": "urn:example:synthetic",
        "url": "https://example.test/synthetic",
        "canonical": "https://example.test/StructureDefinition/synthetic|1",
        "oid": "urn:oid:2.25.1",
        "uuid": "urn:uuid:12345678-1234-4321-8123-123456789abc",
        "code": "synthetic-code",
        "xhtml": '<div xmlns="http://www.w3.org/1999/xhtml">Synthetic</div>',
        "Reference": {"reference": "Patient/synthetic"},
        "Resource": {"resourceType": "Patient"},
        "Extension": {"url": "https://example.test/StructureDefinition/synthetic"},
    }
    if datatype in witnesses:
        return witnesses[datatype]
    if datatype in TEXT_TYPES:
        return "Synthetic example"
    return {}


def catalog_cases(release, catalog=None):
    """Yield cases for all fields and all nonfixed choice branches."""
    inv = Inventory(catalog if catalog is not None else read_catalog(release))
    if release != inv.release:
        raise ValueError("Catalog release mismatch")
    for canonical, definition in inv.definitions.items():
        for element, field in definition["fields"].items():
            metadata = inv.metadata(canonical, element, field) | {
                "witness_scope": "element-local synthetic projection",
            }
            field_id = metadata["field_id"]
            minimum, maximum = metadata["min"], metadata["max"]
            datatypes = metadata["branch_types"]
            if maximum == 0:
                yield cardinality_case(field_id + "/count", metadata, 0)
                continue
            if "." not in field["path"]:
                yield deterministic(
                    field_id + "/root",
                    "schema_root",
                    metadata,
                    {"definition": canonical, "element": element},
                    check="definition_membership",
                )
                continue
            sample_count = max(minimum, 1)
            yield cardinality_case(
                field_id + "/count",
                metadata
                | {
                    "witness": sample_count,
                },
                sample_count,
            )
            if fixed := metadata["fixed"]:
                yield deterministic(
                    field_id + "/fixed",
                    "fixed_value",
                    metadata,
                    next(iter(fixed.values())),
                    check="declared_fixed_value",
                )
                continue
            if not datatypes:
                raise ValueError(f"Unresolved datatype for {element}")
            if len(datatypes) > 1:
                yield stochastic(
                    field_id + "/choice",
                    "dirichlet_categorical",
                    "type_selection",
                    metadata | {"labels": datatypes},
                    list(range(len(datatypes))),
                    concentration=[1.0] * len(datatypes),
                )
            for datatype in datatypes:
                value = _local_witness(datatype)
                extra = metadata | {
                    "witness": value.token if isinstance(value, Number) else value,
                    "conditioned_on_occurrence": field_id + "/count",
                    "conditioned_on_type": field_id + "/choice"
                    if len(datatypes) > 1
                    else None,
                }
                yield value_case(field_id + "/" + datatype, datatype, extra, value)


def _json_type(row):
    if row["kind"] in {"array", "object"}:
        return "Element"
    if row["kind"] == "number":
        return "decimal"
    value = row["value"]
    if type(value) is bool:
        return "boolean"
    if type(value) is int:
        return "integer64"
    if type(value) is float:
        return "decimal"
    return "string"


def _direct_members(inventory, binding, record):
    """Return immediate base fields applicable to a materialized object."""
    resource = record.get("resourceType")
    if isinstance(resource, str) and resource in inventory.core:
        chains = [(inventory.core[resource], resource)]
    elif binding is not None:
        canonical, element, _ = inventory.resolve(
            binding["definition"], binding["element"]
        )
        chains = [(canonical, element)]
        datatype = binding.get("type")
        if datatype in inventory.core and datatype not in PRIMITIVE_TYPES:
            chains.append((inventory.core[datatype], datatype))
    else:
        return
    names = set()
    for canonical, element in chains:
        for member, name, field in inventory.children[(canonical, element)]:
            if name not in names:
                names.add(name)
                yield name, inventory.metadata(canonical, member, field)


def _property_count(record, name, datatypes):
    property_names = (
        [name[:-3] + kind[:1].upper() + kind[1:] for kind in datatypes]
        if name.endswith("[x]")
        else [name]
    )
    count = 0
    for key in property_names:
        raw, extension = record.get(key), record.get("_" + key)
        main_count = len(raw) if isinstance(raw, list) else int(raw is not None)
        extension_count = (
            len(extension)
            if isinstance(extension, list)
            else int(extension is not None)
        )
        count += max(main_count, extension_count)
    return count


def _object_occurrences(inventory, binding, record, path, root):
    for name, metadata in _direct_members(inventory, binding, record):
        count = _property_count(record, name, metadata["branch_types"])
        # A choice or primitive metadata companion represents one schema occurrence.
        # Retain the concrete supplied property paths in their own cases.
        schema_pointer = pointer([*path, name])
        yield cardinality_case(
            root
            + ":"
            + source_id(schema_pointer, metadata["field_id"])
            + "/occurrence",
            metadata
            | {
                "pointer": schema_pointer,
                "instance_id": root,
                "schema_resolution": "base",
                "witness_scope": "observed member count",
            },
            count,
        )


def _quantity_units(metadata, parent, path):
    if not isinstance(parent, dict) or not path or path[-1] != "value":
        return metadata
    sources = {
        label: parent[label]
        for label in ("unit", "system", "code", "comparator")
        if isinstance(parent.get(label), str)
    }
    if not sources:
        return metadata
    return metadata | {
        "observed_unit_context": sources,
        "value_comparator_preserved": "comparator" in sources,
    }


def _fixed_matches(value, expected):
    if isinstance(value, Number) and type(expected) in (int, float):
        return _decimal(value) == _decimal(expected)
    if type(value) is not type(expected):
        return False
    if isinstance(value, dict):
        return value.keys() == expected.keys() and all(
            _fixed_matches(item, expected[key]) for key, item in value.items()
        )
    if isinstance(value, list):
        return len(value) == len(expected) and all(
            _fixed_matches(left, right)
            for left, right in zip(value, expected, strict=True)
        )
    return value == expected


def _pattern_matches(value, pattern):
    if isinstance(pattern, dict):
        return isinstance(value, dict) and all(
            key in value and _pattern_matches(value[key], expected)
            for key, expected in pattern.items()
        )
    if isinstance(pattern, list):
        return isinstance(value, list) and all(
            any(_pattern_matches(item, expected) for item in value)
            for expected in pattern
        )
    return _fixed_matches(value, pattern)


def _different_value(value):
    if type(value) is bool:
        return not value
    if isinstance(value, str):
        return value + "-synthetic-alternative"
    if type(value) in (int, float):
        return value + 1
    if isinstance(value, dict) and value:
        key = next(iter(value))
        return value | {key: _different_value(value[key])}
    if isinstance(value, list):
        return [] if value else ["synthetic-extra"]
    return {"id": "synthetic-extra"}


def _constraint_witness(metadata, suffix, kind, actual, expected=None, *, holds):
    constraint = {"kind": kind, "actual": actual}
    if kind != "absent":
        constraint["expected"] = expected
    return {
        "id": metadata["field_id"] + suffix,
        "family": "deterministic",
        "constraint": constraint,
        "metadata": metadata
        | {
            "role": "constraint_" + kind,
            "witness_scope": "element-local declared constraint",
            "expect_constraint": holds,
        },
    }


def constraint_cases(release, catalog=None):
    """Generate extra negative, boundary and pattern witnesses by schema element."""
    inv = Inventory(catalog if catalog is not None else read_catalog(release))
    if inv.release != release:
        raise ValueError("Catalog release mismatch")
    for canonical, definition in inv.definitions.items():
        for element, field in definition["fields"].items():
            if (
                not any(
                    key.startswith(("fixed", "pattern", "minValue", "maxValue"))
                    for key in field
                )
                and field["max"] != "0"
            ):
                continue
            meta = inv.metadata(canonical, element, field)
            if meta["max"] == 0:
                yield _constraint_witness(
                    meta, "/prohibited-present", "absent", 1, holds=False
                )
            if fixed := meta["fixed"]:
                expected = next(iter(fixed.values()))
                yield _constraint_witness(
                    meta,
                    "/fixed-mismatch",
                    "equal",
                    _different_value(expected),
                    expected,
                    holds=False,
                )
            if patterns := meta["pattern"]:
                expected = next(iter(patterns.values()))
                if isinstance(expected, dict) and expected:
                    positive = {"id": "synthetic-additional-element"} | expected
                    negative = {
                        k: v for k, v in expected.items() if k != next(iter(expected))
                    }
                else:
                    positive, negative = expected, _different_value(expected)
                yield _constraint_witness(
                    meta, "/pattern-match", "pattern", positive, expected, holds=True
                )
                yield _constraint_witness(
                    meta,
                    "/pattern-mismatch",
                    "pattern",
                    negative,
                    expected,
                    holds=False,
                )
            if bounds := meta["bounds"]:
                lower = next(
                    (
                        int(v)
                        for k, v in bounds.items()
                        if k.startswith("minValueInteger")
                    ),
                    None,
                )
                upper = next(
                    (
                        int(v)
                        for k, v in bounds.items()
                        if k.startswith("maxValueInteger")
                    ),
                    None,
                )
                if len(bounds) != int(lower is not None) + int(upper is not None):
                    raise ValueError(
                        f"Unsupported catalog value bound: {canonical} {element}"
                    )
                for label, point, direction in (("min", lower, -1), ("max", upper, 1)):
                    if point is not None:
                        yield _constraint_witness(
                            meta,
                            f"/{label}-boundary",
                            "range",
                            point,
                            [lower, upper],
                            holds=True,
                        )
                        yield _constraint_witness(
                            meta,
                            f"/{label}-outside",
                            "range",
                            point + direction,
                            [lower, upper],
                            holds=False,
                        )


def constraint_rejections(release, catalog=None):
    """Generate only the witnesses expected to fail a constraint."""
    return (
        case
        for case in constraint_cases(release, catalog)
        if not case["metadata"]["expect_constraint"]
    )


def _row_cases(rows, record, source_metadata, inventory=None):
    values = {(): record}
    references = (
        {r["pointer"]: r for r in reference_audit(record, rows)} if inventory else {}
    )
    for row in rows:
        path = tuple(row["path"])
        if path:
            values[path] = values[path[:-1]][path[-1]]
        value = values[path]
        binding = row.get("schema")
        metadata = source_metadata | {
            "pointer": row["pointer"],
            "json_kind": row["kind"],
            "schema_resolution": "base" if binding else "wire_only",
        }
        item_id = source_metadata["instance_id"] + ":" + source_id(row["pointer"])
        if binding and inventory:
            definition = binding["definition"]
            element = binding["element"]
            field = inventory.definitions[definition]["fields"][element]
            metadata |= inventory.metadata(definition, element, field)
            choices = metadata["branch_types"]
            datatype = binding["type"]
            if datatype:
                datatype = designation({"code": datatype})
            elif len(choices) == 1:
                datatype = choices[0]
        else:
            choices = []
            datatype = None
        if inventory and isinstance(value, dict):
            yield from _object_occurrences(
                inventory, binding, value, path, source_metadata["instance_id"]
            )
        if not path or (
            path[-1] in {"resourceType", "_type"}
            and row["kind"] == "scalar"
            and isinstance(value, str)
        ):
            yield deterministic(
                item_id + "/node",
                "discriminator",
                metadata,
                value if path else "object",
                check="structural_binding",
            )
            continue
        if row["kind"] == "array":
            if binding:
                yield deterministic(
                    item_id + "/container",
                    "structured_value",
                    metadata,
                    "array",
                    check="container_type",
                    delegated_to_children=True,
                )
            else:
                yield cardinality_case(
                    item_id + "/count", metadata | {"min": 0, "max": None}, len(value)
                )
            continue
        if value is None:
            yield stochastic(
                item_id + "/missing",
                "beta_bernoulli",
                "documentation",
                metadata | {"coding": {"0": "missing", "1": "recorded"}},
                [0],
                alpha=2.0,
                beta=2.0,
            )
            continue
        if not (path and type(path[-1]) is int) and binding and metadata["max"] == 0:
            raise ValueError(f"Prohibited FHIR field at {row['pointer']}")
        if (
            binding
            and metadata["pattern"]
            and not _pattern_matches(value, next(iter(metadata["pattern"].values())))
        ):
            raise ValueError(f"FHIR pattern field mismatch at {row['pointer']}")
        if binding and metadata["fixed"]:
            expected = next(iter(metadata["fixed"].values()))
            if not _fixed_matches(value, expected):
                raise ValueError(f"Fixed FHIR field mismatch at {row['pointer']}")
            yield deterministic(
                item_id + "/fixed",
                "fixed_value",
                metadata,
                expected,
                check="declared_fixed_value",
            )
            continue
        parent = values[path[:-1]]
        parent_type = parent.get("_type") if isinstance(parent, dict) else None
        if source_metadata["source"] == "openEHR" and isinstance(path[-1], str):
            datatype = _open_ehr_type(parent_type, path[-1]) or datatype
        if source_metadata["source"] == "OMOP" and path[-1] in OMOP_PERSON_TYPES:
            datatype = OMOP_PERSON_TYPES[path[-1]]
            if datatype == "code":
                value = str(value)
        datatype = datatype or _json_type(row)
        if datatype == "decimal":
            metadata = _quantity_units(metadata, parent, path)
        if link := references.get(row["pointer"]):
            yield _categorical(
                item_id + "/linkage",
                "local_reference_resolution",
                metadata
                | {
                    "projection": "local FHIR reference match",
                    "candidate_count": len(link["targets"]),
                },
                link["status"],
                ["resolved", "ambiguous", "unresolved"],
            )
        if len(choices) > 1 and datatype in choices:
            yield _categorical(
                item_id + "/choice", "type_selection", metadata, datatype, choices
            )
        if row["kind"] == "object" and datatype in PRIMITIVE_TYPES:
            datatype = "Element"
        yield value_case(item_id + "/value", datatype, metadata, value)


def record_cases(release, record, catalog=None):
    """Yield case projections for all supplied FHIR record nodes."""
    inv = Inventory(catalog if catalog is not None else read_catalog(release))
    if inv.release != release:
        raise ValueError("Catalog release mismatch")
    key = f"instance:fhir:{release}:{source_id(record)}"
    meta = {"source": "FHIR", "release": release, "instance_id": key}
    yield from _row_cases(BaseBindings(inv.catalog).annotate(record), record, meta, inv)


OMOP_PERSON_TYPES = {
    "person_id": "positiveInt",
    "year_of_birth": "positiveInt",
    "month_of_birth": "positiveInt",
    "day_of_birth": "positiveInt",
    "gender_concept_id": "code",
    "race_concept_id": "code",
    "ethnicity_concept_id": "code",
}
OPEN_EHR_VALUE_TYPES = {
    "DV_BOOLEAN": "boolean",
    "DV_COUNT": "integer64",
    "DV_DATE": "date",
    "DV_DATE_TIME": "dateTime",
    "DV_TIME": "time",
    "DV_TEXT": "string",
    "DV_CODED_TEXT": "string",
    "DV_URI": "uri",
    "DV_EHR_URI": "uri",
    "DV_IDENTIFIER": "id",
    "CODE_PHRASE": "code",
}


def _open_ehr_type(parent_type, field):
    if field == "magnitude":
        if parent_type == "DV_COUNT":
            return "integer64"
        if parent_type in {"DV_QUANTITY", "DV_PROPORTION"}:
            return "decimal"
    if field in {"value", "code_string", "id"}:
        return OPEN_EHR_VALUE_TYPES.get(parent_type)
    return None


def secondary_cases(adapter, view):
    """Yield cases for the existing supported openEHR and OMOP projections."""
    if adapter == "openEHR" and view.get("format") == "openEHR-RM-1.1.0-JSON":
        record = restore(view["fields"])
    elif (
        adapter == "OMOP"
        and view.get("format") == "OMOP-CDM-5.4"
        and view.get("table") == "PERSON"
    ):
        record = {"rows": view["rows"]}
    else:
        raise ValueError("Expected a supported secondary adapter view")
    key = f"instance:{adapter}:{source_id(record)}"
    metadata = {"source": adapter, "release": view["format"], "instance_id": key}
    yield from _row_cases(index(record), record, metadata)


def case_summary(cases):
    """Count source elements, cases, and mathematical roles independently."""
    fields = set()
    pointers = set()
    families = Counter()
    roles = Counter()
    for case in cases:
        meta = case["metadata"]
        families[case["family"]] += 1
        roles[meta["role"]] += 1
        if field := meta.get("field_id"):
            fields.add(field)
        if (path := meta.get("pointer")) is not None:
            pointers.add(path)
    return {
        "schema_elements": len(fields),
        "observed_or_candidate_paths": len(pointers),
        "cases": sum(families.values()),
        "by_family": dict(families),
        "by_role": dict(roles),
    }
