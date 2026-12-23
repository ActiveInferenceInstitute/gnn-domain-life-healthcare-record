"""Exact reference filtering with parameters read from the longitudinal GNN."""

from fractions import Fraction
from importlib.metadata import distribution
import json
from pathlib import Path
import re


def source_path():
    local = (
        Path(__file__).resolve().parents[1] / "models" / "record.longitudinal.gnn.md"
    )
    if local.is_file():
        return local
    package = distribution("gnn-domain-life-healthcare-record")
    return next(
        Path(package.locate_file(item))
        for item in package.files
        if item.name == "record.longitudinal.gnn.md"
    )


def parameters(path=None):
    source = (path or source_path()).read_text()
    parts = re.split(r"(?m)^## ([^\n]+)\n", source)
    sections = dict(zip(parts[1::2], parts[2::2], strict=True))
    if len(sections) != len(parts[1::2]):
        raise ValueError("Duplicate GNN section")
    expected = {
        "StateSpaceBlock": [
            "s[2,type=int]",
            "o[2,type=int]",
            "A[2,2,type=float]",
            "B[2,2,type=float]",
            "D[2,type=float]",
        ],
        "Connections": ["D>s", "s>o", "A>o", "B>s"],
        "Equations": ["P(o_t|s_t)=A", "P(s_t|s_{t-1})=B", "P(s_0)=D"],
    }
    for name, lines in expected.items():
        if sorted(sections[name].strip().splitlines()) != sorted(lines):
            raise ValueError(f"Unsupported longitudinal {name}")
    block = sections["InitialParameterization"]
    tables = {}
    for line in block.strip().splitlines():
        name, _, value = line.partition("=")
        if name not in {"A", "B", "D"} or name in tables:
            raise ValueError("Invalid parameter declaration")
        tables[name] = json.loads(
            value.replace("{", "[").replace("}", "]"),
            parse_float=Fraction,
            parse_int=Fraction,
        )
    timing = re.fullmatch(
        r"Dynamic\nDiscreteTime\nModelTimeHorizon=(\d+)", sections["Time"].strip()
    )
    if not timing:
        raise ValueError("Invalid timing")
    horizon = int(timing[1])
    if set(tables) != {"A", "B", "D"} or horizon < 1:
        raise ValueError("Incomplete binary model")
    for name, table in tables.items():
        if len(table) != 2 or (name != "D" and any(len(row) != 2 for row in table)):
            raise ValueError("Expected binary axes")
        for column in [table] if name == "D" else zip(*table):
            if (
                any(type(p) is not Fraction or not 0 <= p <= 1 for p in column)
                or sum(column) != 1
            ):
                raise ValueError("Expected normalized probability columns")
    return tables, horizon


def observations(episodes, horizon):
    if len(episodes) != horizon:
        raise ValueError("Episode length differs from ModelTimeHorizon")
    seen = {}
    windows = []
    for episode in episodes:
        window = []
        for observation in episode:
            identifier, present = observation["id"], observation["value"]
            if (
                not isinstance(identifier, str)
                or not identifier
                or type(present) is not bool
            ):
                raise ValueError("Expected an evidence ID and a Boolean observation")
            if identifier in seen:
                if present != seen[identifier]:
                    raise ValueError("Conflicting duplicate observation")
                continue
            seen[identifier] = present
            window.append(int(present))
        windows.append(window)
    return windows


def filter_observations(episodes, path=None):
    tables, horizon = parameters(path)
    belief = tables["D"][1]
    transition = tables["B"][1]
    trajectory = []
    for step, window in enumerate(observations(episodes, horizon)):
        if step:
            belief = belief * transition[1] + (1 - belief) * transition[0]
        for outcome in window:
            negative, positive = tables["A"][outcome]
            mass = belief * positive
            total = mass + (1 - belief) * negative
            if not total:
                raise ValueError("Impossible observation")
            belief = mass / total
        trajectory.append(
            {"step": step, "posterior": float(belief), "exact": str(belief)}
        )
    return trajectory
