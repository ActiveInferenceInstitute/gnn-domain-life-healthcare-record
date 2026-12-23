"""GNN source contract and Julia rendering for independent field factors."""

from base64 import b64encode
from hashlib import sha256
import json
import math
from pathlib import Path
import re

SECTION = "ProbabilisticFields"
PROFILE = "probabilistic-fields/v1"
LIMIT = 512
RUNTIME = Path(__file__).with_name("runtime.jl")
PARAMETERS = {
    "categorical": {"prior", "likelihood"},
    "gaussian": {"mean", "variance", "noise"},
    "lognormal": {"mean", "variance", "noise"},
    "beta_bernoulli": {"alpha", "beta"},
    "gamma_poisson": {"shape", "rate"},
    "dirichlet_categorical": {"concentration"},
}


def canonical(value):
    return json.dumps(
        value, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False
    )


def _keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON key {key}")
        result[key] = value
    return result


def _number(value):
    return type(value) in (int, float) and math.isfinite(value)


def _distribution(values):
    return (
        isinstance(values, list)
        and 2 <= len(values) <= 256
        and all(_number(v) and 0 <= v <= 1 for v in values)
        and math.isclose(math.fsum(values), 1.0, abs_tol=1e-12, rel_tol=0)
    )


def _positive(value):
    return _number(value) and value > 0


def _validate_constraint(case):
    constraint = case["constraint"]
    kind = constraint.get("kind")
    if kind not in {"equal", "absent", "object", "array", "member", "range", "pattern"}:
        raise ValueError(f"Unknown deterministic constraint {kind}")
    names = {"kind", "actual"}
    if kind in {"equal", "member", "range", "pattern"}:
        names.add("expected")
    if set(constraint) != names:
        raise ValueError("Incorrect constraint parameters")
    if kind == "member" and not isinstance(constraint["expected"], list):
        raise ValueError("Member constraint needs an array of allowed values")
    if kind == "range":
        expected = constraint["expected"]
        if (
            not isinstance(expected, list)
            or len(expected) != 2
            or not all(x is None or _number(x) for x in expected)
            or not _number(constraint["actual"])
            or (None not in expected and expected[0] > expected[1])
        ):
            raise ValueError("Malformed range constraint")


def _validate_stochastic(case, family):
    obs = case["observations"]
    if not isinstance(obs, list) or not 1 <= len(obs) <= 256:
        raise ValueError("A stochastic witness requires 1–256 observations")
    if family in {"gaussian", "lognormal"}:
        if not (
            _number(case["mean"])
            and _positive(case["variance"])
            and _positive(case["noise"])
        ):
            raise ValueError("Require finite mean and strictly positive variances")
        if not all(_positive(o) if family == "lognormal" else _number(o) for o in obs):
            raise ValueError("Observation outside measurement support")
        return
    if not all(type(o) is int and o >= 0 for o in obs):
        raise ValueError("Discrete observations must be nonnegative integers")
    if family == "categorical":
        prior, likelihood = case["prior"], case["likelihood"]
        if (
            not _distribution(prior)
            or not isinstance(likelihood, list)
            or not 2 <= len(likelihood) <= 256
            or not all(
                isinstance(row, list) and len(row) == len(prior) for row in likelihood
            )
            or not all(
                _distribution(list(col)) for col in zip(*likelihood, strict=True)
            )
            or max(obs) >= len(likelihood)
        ):
            raise ValueError(
                "Invalid categorical dimensions, probabilities or observation"
            )
        if not any(
            p > 0 and all(likelihood[o][s] > 0 for o in obs)
            for s, p in enumerate(prior)
        ):
            raise ValueError("Impossible observations")
    elif family == "dirichlet_categorical":
        values = case["concentration"]
        if not (
            isinstance(values, list)
            and 2 <= len(values) <= 256
            and all(_positive(x) for x in values)
            and max(obs) < len(values)
        ):
            raise ValueError("Invalid Dirichlet concentration or observation")
    else:
        if not all(_positive(case[key]) for key in PARAMETERS[family]):
            raise ValueError("Invalid prior parameter")
        if family == "beta_bernoulli" and max(obs) > 1:
            raise ValueError("Bernoulli observations must be 0 or 1")
        if family == "gamma_poisson" and max(obs) > 2**53:
            raise ValueError("Count exceeds exact Float64 integer range")


def validate_cases(cases):
    if not isinstance(cases, list) or not 1 <= len(cases) <= LIMIT:
        raise ValueError(f"Require 1–{LIMIT} cases per GNN document")
    identifiers = set()
    for case in cases:
        if not isinstance(case, dict):
            raise ValueError("Each case must be an object")
        identifier, family = case.get("id"), case.get("family")
        if (
            not isinstance(identifier, str)
            or not identifier
            or identifier in identifiers
        ):
            raise ValueError("Require unique nonempty case IDs")
        identifiers.add(identifier)
        if "metadata" in case and not isinstance(case["metadata"], dict):
            raise ValueError(f"{identifier}: metadata must be an object")
        if family == "deterministic":
            required = {"constraint"}
        elif family == "unsupported":
            required = set()
            reason = case.get("metadata", {}).get("reason")
            if not isinstance(reason, str) or not reason:
                raise ValueError(f"{identifier}: unsupported requires a reason")
        elif isinstance(family, str) and family in PARAMETERS:
            required = PARAMETERS[family] | {"observations"}
        else:
            raise ValueError(f"{identifier}: unknown family {family!r}")
        if set(case) - {"metadata"} != required | {"id", "family"}:
            raise ValueError(f"{identifier}: wrong keys for {family}")
        try:
            if family in PARAMETERS:
                _validate_stochastic(case, family)
            elif family == "deterministic":
                _validate_constraint(case)
        except (ValueError, TypeError, KeyError, OverflowError, AttributeError) as exc:
            raise ValueError(f"{identifier}: {exc}") from exc
    canonical(cases)


def projection(cases):
    declarations = []
    edges = []
    for i, case in enumerate(cases, 1):
        family = case["family"]
        if family not in PARAMETERS:
            declarations.extend(
                [f"constraint_{i}[1,type=int]", f"status_{i}[1,type=int]"]
            )
            edges.append(f"constraint_{i}>status_{i}")
            continue
        state_dim = len(case.get("prior", case.get("concentration", [1])))
        declarations.append(f"state_{i}[{state_dim},type=float]")
        for param in sorted(PARAMETERS[family]):
            if param == "likelihood":
                dims = f"{len(case[param])},{state_dim}"
                target = "obs"
            else:
                dims = str(len(case[param])) if isinstance(case[param], list) else "1"
                target = "state" if param != "noise" else "obs"
            declarations.append(f"{param}_{i}[{dims},type=float]")
            edges.append(f"{param}_{i}>{target}_{i}")
        dtype = "float" if family in {"gaussian", "lognormal"} else "int"
        declarations.append(f"obs_{i}[{len(case['observations'])},type={dtype}]")
        edges.append(f"state_{i}>obs_{i}")
    return "\n".join(declarations), "\n".join(edges)


def write_document(cases):
    validate_cases(cases)
    state, edges = projection(cases)
    return (
        "# Probabilistic field model\n\n## GNNSection\nActInfPOMDP\n\n"
        "## GNNVersionAndFlags\nGNN v1\n\n## ModelName\nProbabilistic field model\n\n"
        f"## StateSpaceBlock\n{state}\n\n## Connections\n{edges}\n\n"
        "## ModelAnnotation\nIndependent probabilistic field factors and declared constraints.\n\n"
        "## InitialParameterization\nprofile_version=1\n\n"
        "## Time\nStatic\n\n## ActInfOntologyAnnotation\n"
        "## Footer\nExecute the declared field profile in RxInfer.\n\n"
        f"## {SECTION}\n{canonical({'profile': PROFILE, 'cases': cases})}\n"
    )


def has_profile(raw):
    return re.search(rb"(?m)^## ProbabilisticFields[ \t]*\r?$", raw) is not None


def read_document(raw):
    sections = {}
    tokens = re.split(r"(?m)^## (\w+)[ \t]*\r?\n", raw.decode("utf-8"))
    for key, body in zip(tokens[1::2], tokens[2::2], strict=True):
        if key in sections:
            raise ValueError(f"Duplicate GNN section {key}")
        sections[key] = body.strip()
    required = {
        "GNNSection",
        "GNNVersionAndFlags",
        "ModelName",
        "StateSpaceBlock",
        "Connections",
        "InitialParameterization",
        "ActInfOntologyAnnotation",
        "Footer",
        "Time",
        "ModelAnnotation",
        SECTION,
    }
    if (
        set(sections) != required
        or sections["GNNSection"] != "ActInfPOMDP"
        or sections["GNNVersionAndFlags"] != "GNN v1"
        or sections["InitialParameterization"] != "profile_version=1"
        or sections["Time"] != "Static"
        or sections["ActInfOntologyAnnotation"]
        or tokens[0].strip() != "# Probabilistic field model"
        or sections["ModelName"] != "Probabilistic field model"
    ):
        raise ValueError("Unsupported GNN document structure")
    spec = json.loads(sections[SECTION], object_pairs_hook=_keys)
    if (
        not isinstance(spec, dict)
        or spec.keys() != {"profile", "cases"}
        or spec["profile"] != PROFILE
    ):
        raise ValueError("Unsupported probabilistic fields profile")
    cases = spec["cases"]
    validate_cases(cases)
    if projection(cases) != (sections["StateSpaceBlock"], sections["Connections"]):
        raise ValueError("GNN declarations disagree with the probability model")
    return cases


def render_document(raw):
    cases = read_document(raw)
    runtime = RUNTIME.read_bytes()
    source_hash = sha256(raw).hexdigest()
    runtime_hash = sha256(runtime).hexdigest()
    # Metadata remains in the source. No identifier or observation is evaluated as code.
    payload = b64encode(
        canonical(
            [{k: v for k, v in row.items() if k != "metadata"} for row in cases]
        ).encode()
    ).decode()
    tail = f'\nrun_gnn_cases(JSON.parse(String(base64decode("{payload}"))), "{source_hash}", "{runtime_hash}")\n'
    return runtime + tail.encode()
