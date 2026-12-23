"""Authoritative JointFactors GNN profile, validation and native lowering."""

from base64 import b64encode
from hashlib import sha256
from math import isfinite, prod
from pathlib import Path
import json
import re

ROOT = Path(__file__).parent
PROFILE = "joint-factors/v1"


def canonical(v):
    return json.dumps(
        v, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False
    )


def digest(b):
    return sha256(b).hexdigest()


def unique(items):
    m = dict(items)
    if len(items) != len(m):
        raise ValueError("Repeated key")
    return m


def require(cond, why):
    if not cond:
        raise ValueError(why)


def finite(x):
    return type(x) in (int, float) and isfinite(x)


def vector(a, n):
    return isinstance(a, list) and len(a) == n and all(map(finite, a))


def distinct(s):
    return isinstance(s, list) and len(set(s)) == len(s)


def check_table(m):
    card = m["cardinalities"]
    n = len(card)
    require(
        n and all(type(x) is int and 2 <= x <= 65536 for x in card), "Bad cardinality"
    )
    require(
        distinct(m["names"])
        and len(m["names"]) == n
        and all(isinstance(x, str) and x for x in m["names"]),
        "Bad variable identities",
    )

    def scope(s):
        require(
            distinct(s) and s and all(type(i) is int and 0 <= i < n for i in s),
            "Invalid scope",
        )
        return prod(card[i] for i in s)

    seen = set()
    for f in m["factors"]:
        width = scope(f["scope"])
        require(
            f["id"] and f["id"] not in seen and f.get("role"),
            "Missing or duplicate factor",
        )
        seen.add(f["id"])
        w = f["weights"]
        require(
            vector(w, width) and min(w) >= 0 and max(w) > 0,
            "Impossible or malformed potential",
        )
        if "observation" in f:
            o = f["observation"]
            require(
                o["kind"] in ("density", "left", "right")
                and finite(o["value"])
                and vector(o["means"], width)
                and vector(o["variances"], width)
                and min(o["variances"]) > 0,
                "Invalid measurement",
            )
        if f.get("conditional"):
            k = card[f["scope"][-1]]
            require(
                all(abs(sum(w[j : j + k]) - 1) < 1e-12 for j in range(0, width, k)),
                "Invalid conditional table",
            )
    require(
        set(range(n)) == {i for f in m["factors"] for i in f["scope"]}, "Unbound state"
    )
    require(m["queries"] and all(scope(s) <= 65536 for s in m["queries"]), "Bad query")
    require(
        m.get("method", "auto") in ("auto", "exact", "approximate"), "Unknown method"
    )
    for name, default in (("cap", 65536), ("bytes", 2**31)):
        require(
            type(m.get(name, default)) is int and 0 < m.get(name, default) <= default,
            "Unsafe graph budget",
        )


def project(kind, spec):
    """Rebuild declarations, edges and parameter dimensions from actual scopes."""
    decl, edges, eq = [], [], []

    def node(name, *dims, parents=()):
        decl.append(name + "[" + ",".join(map(str, dims)) + ",type=float]")
        edges.extend(p + ">" + name for p in parents)

    if kind == "finite":
        check_table(spec)
        for i, k in enumerate(spec["cardinalities"]):
            node(f"v_{i}", k)
        for j, f in enumerate(spec["factors"]):
            node(f"w_{j}", len(f["weights"]))
            parents = [f"w_{j}", *(f"v_{i}" for i in f["scope"])]
            if o := f.get("observation"):
                node(f"measurement_{j}", 1)
                node(f"means_{j}", len(o["means"]))
                node(f"variances_{j}", len(o["variances"]))
                node(
                    f"emission_{j}",
                    len(f["weights"]),
                    parents=[f"measurement_{j}", f"means_{j}", f"variances_{j}"],
                )
                parents.append(f"emission_{j}")
                equation = {
                    "density": "NormalPDF",
                    "left": "NormalCDF",
                    "right": "NormalCCDF",
                }[o["kind"]]
                eq.append(
                    f"emission_{j} = {equation}(measurement_{j},means_{j},variances_{j})"
                )
            node(f"f_{j}", 1, parents=parents)
            eq.append(
                f"f_{j} = Potential(w_{j},"
                + ",".join("v_" + str(i) for i in f["scope"])
                + ")"
                + (f" * emission_{j}" if o else "")
            )
        for j, s in enumerate(spec["queries"]):
            node(
                f"q_{j}",
                prod(spec["cardinalities"][i] for i in s),
                parents=[f"v_{i}" for i in s],
            )
        eq.append("P = Normalize(Product(f))")
    elif kind == "traits":
        require(
            spec["source"] in ("hp", "dpo", "entity_quality")
            and spec["mode"] in ("closures", "joint", "approximate"),
            "Unsupported DAG",
        )
        seen = set()
        for i, v in enumerate(spec["nodes"]):
            parents = v["parents"]
            require(
                distinct(parents)
                and all(type(p) is int and 0 <= p < i for p in parents),
                "Invalid topological order",
            )
            require(
                v["id"] and v["id"] not in seen and finite(v["p"]) and 0 <= v["p"] <= 1,
                "Bad term",
            )
            seen.add(v["id"])
            w = v["likelihood"]
            require(vector(w, 2) and min(w) >= 0 and max(w) > 0, "Bad evidence")
            node(f"p_{i}", 1)
            node(f"l_{i}", 2)
            node(
                f"v_{i}", 2, parents=[f"p_{i}", f"l_{i}", *(f"v_{p}" for p in parents)]
            )
        require(seen, "Empty DAG")
        eq.append("P(v_i=1 | parents_i) = p_i * Product(parents_i)")
        if spec["mode"] == "closures":
            eq.append("P_i = Marginal(i, AncestorsInclusive(i))")
        else:
            eq.append(
                "P(v | observations) = Normalize(Product(P(v_i | parents_i) * l_i[v_i]))"
            )
    elif kind == "validation":
        require(
            spec["suite"] in ("R4", "R5", "MIMIC", "IPS", "USCore")
            and spec["checks"]
            and distinct([r["id"] for r in spec["checks"]]),
            "Unbound validation suite",
        )
        for i, r in enumerate(spec["checks"]):
            require(
                all(
                    re.fullmatch("[0-9a-f]{64}", r[k])
                    for k in ("source_sha256", "receipt_sha256")
                )
                and r["status"]
                in ("conformant", "invalid", "unresolved", "manual_review")
                and type(r["redacted"]) is bool,
                "Invalid outcome",
            )
            node(f"source_{i}", 32)
            node(f"outcome_{i}", 32)
            node(f"status_{i}", 4)
            node(
                f"admitted_{i}",
                1,
                parents=[f"source_{i}", f"outcome_{i}", f"status_{i}"],
            )
        eq.append("admitted_i = verified(source_i, outcome_i) * conformant(status_i)")
    elif kind == "mixture":
        mode = spec["mode"]
        require(
            mode in ("central", "likelihood", "update") and spec["models"],
            "Invalid conditional mixture",
        )
        require(distinct([m["id"] for m in spec["models"]]), "Ambiguous fold")
        for i, m in enumerate(spec["models"]):
            k = len(m["features"])
            require(k and distinct(m["features"]), "Invalid features")
            node(f"x_{i}", k)
            prior = []
            if mode != "likelihood":
                require(vector(m["history"], k + 1), "Invalid prior parameters")
                node(f"b_{i}", k + 1)
                prior = [f"x_{i}", f"b_{i}"]
                eq.append(f"prior_{i} = sigmoid(linear(x_{i},b_{i}))")
            else:
                eq.append(f"prior_{i} = 0.5")
            node(f"h_{i}", 2, parents=prior)
            if mode != "update":
                require(
                    vector(m["response"], k + 2)
                    and finite(m["noise"])
                    and m["noise"] > 0
                    and len(m["covariance"]) == k + 2
                    and all(vector(r, k + 2) for r in m["covariance"]),
                    "Malformed conditional channel",
                )
                node(f"a_{i}", k + 2)
                node(f"cov_{i}", k + 2, k + 2)
                node(f"noise_{i}", 1)
                node(
                    f"y_{i}",
                    1,
                    parents=[f"x_{i}", f"h_{i}", f"a_{i}", f"cov_{i}", f"noise_{i}"],
                )
                eq.append(
                    f"y_{i} ~ NormalMeanVariance(linear(x_{i},h_{i},a_{i}),integrate(cov_{i},noise_{i}))"
                )
            else:
                node(f"y_{i}", 1, parents=[f"h_{i}"])
                eq.append(f"y_{i} ~ RelativeEvidence(h_{i})")
            node(f"posterior_{i}", 2, parents=[f"h_{i}", f"y_{i}"])
            eq.append(f"posterior_{i} = Normalize(prior_{i} * likelihood_{i})")
    elif kind == "regression":
        seen = set()
        for i, m in enumerate(spec["models"]):
            k = len(m["features"])
            require(
                m["id"] and m["id"] not in seen and distinct(m["features"]),
                "Duplicate model or feature",
            )
            seen.add(m["id"])
            require(
                finite(m["intercept"]) and vector(m["coefficients"], k),
                "Invalid coefficients",
            )
            require(m["family"] in ("gaussian", "logistic"), "Invalid regression")
            parents = [f"b_{i}"]
            node(f"b_{i}", k + 1)
            for j in range(k):
                node(f"x_{i}_{j}", 1)
                parents.append(f"x_{i}_{j}")
            if m["family"] == "gaussian":
                require(
                    finite(m["variance"]) and m["variance"] > 0, "Bad residual variance"
                )
                node(f"s_{i}", 1)
                parents.append(f"s_{i}")
                if m.get("covariance") is not None:
                    c = m["covariance"]
                    require(
                        len(c) == k + 1 and all(vector(r, k + 1) for r in c),
                        "Invalid covariance",
                    )
                    require(
                        all(
                            abs(c[a][b] - c[b][a]) < 1e-8 * (1 + abs(c[a][b]))
                            for a in range(k + 1)
                            for b in range(a)
                        ),
                        "Asymmetric covariance",
                    )
                    node(f"c_{i}", k + 1, k + 1)
                    parents.append(f"c_{i}")
                eq.append(
                    f"y_{i} ~ NormalMeanVariance(linear_{i}, predictive_variance_{i})"
                )
            else:
                eq.append(f"y_{i} ~ Bernoulli(sigmoid(linear_{i}))")
            node(f"y_{i}", 1, parents=parents)
        require(seen, "Empty models")
    elif kind == "conjugate":
        from .conjugate import project_conjugate

        project_conjugate(spec, node, eq)
    else:
        raise ValueError("Unsupported JointFactors model")
    return ("\n".join(seq) for seq in (decl, edges, eq))


def write_document(doc):
    require(
        set(doc) == {"kind", "spec"} and doc["spec"].get("provenance"),
        "Missing provenance",
    )
    spec = doc["spec"]
    state, edges, eq = project(doc["kind"], spec)
    payload = canonical(dict(profile=PROFILE, **doc))
    # Pin the parameter block as well as the executable edges.
    anchor = int(digest(payload.encode())[:12], 16)
    return f"""# Joint factor model

## GNNSection
ActInfPOMDP

## GNNVersionAndFlags
GNN v1

## ModelName
Joint {doc["kind"]} model

## StateSpaceBlock
{state}

## Connections
{edges}

## InitialParameterization
profile_version=1
parameter_anchor={anchor}

## Equations
{eq}

## Time
Static

## ActInfOntologyAnnotation

## ModelAnnotation
Ordered scopes and parameters are in JointFactors. Time-indexed states are unrolled.

## Footer
Execute with RxInfer.

## JointFactors
{payload}
"""


def has_profile(raw):
    return bool(re.search(rb"(?m)^## JointFactors[ \t]*\r?$", raw))


def read_document(raw):
    prefix, sep, payload = raw.partition(b"\n## JointFactors\n")
    require(prefix and sep and len(payload.splitlines()) == 1, "Invalid joint section")
    doc = json.loads(payload, object_pairs_hook=unique)
    require(
        doc.pop("profile") == PROFILE and write_document(doc).encode() == raw,
        "GNN body, scopes or parameters diverged",
    )
    return doc


def render_document(raw):
    doc = read_document(raw)
    runtime = (ROOT / (doc["kind"] + ".jl")).read_bytes()
    spec = b64encode(canonical(doc["spec"]).encode()).decode()
    entry = f"run_{doc['kind']}"
    return (
        runtime
        + f'''
using Base64, SHA, JSON, RxInfer
let
    spec = JSON.parse(String(base64decode("{spec}")))
    result = {entry}(spec)
    println(JSON.json((;source_sha256="{digest(raw)}", backend_sha256="{digest(runtime)}", julia=string(VERSION), rxinfer=string(Base.pkgversion(RxInfer)), result)))
end
'''.encode()
    )


def execute(raw, output, project=None, inputs=None):
    import os, subprocess

    program = render_document(raw)
    output = Path(output).resolve()
    output.write_bytes(program)
    project = Path(
        project
        or (
            ROOT.parent / "native" if (ROOT.parent / "native").is_dir() else ROOT.parent
        )
    ).resolve()
    env = os.environ | {
        "JULIA_LOAD_PATH": "@:@stdlib",
        "JULIA_PKG_OFFLINE": "true",
        "OPENBLAS_NUM_THREADS": "1",
    }
    argv = ["julia", "--startup-file=no", f"--project={project}", str(output)]
    if inputs:
        argv.append(str(Path(inputs).resolve()))
    receipt = json.loads(subprocess.check_output(argv, env=env, timeout=1800))
    require(
        receipt["source_sha256"] == digest(raw) and receipt["rxinfer"] == "6.1.0",
        "Native identity mismatch",
    )
    return receipt | {
        "julia_sha256": digest(program),
        "manifest_sha256": digest((project / "Manifest.toml").read_bytes()),
    }
