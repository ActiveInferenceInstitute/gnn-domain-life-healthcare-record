"""Validation and GNN declarations for sufficient-statistic conjugate models."""

from math import fsum, isfinite

COUNT_LIMIT = (1 << 53) - 1
FAMILIES = {
    "beta-binomial": ("Beta", "Binomial", "BetaBinomial", 2, 2, 1),
    "dirichlet-multinomial": (
        "Dirichlet",
        "Multinomial",
        "DirichletMultinomial",
        None,
        None,
        1,
    ),
    "gamma-poisson": ("Gamma", "Poisson", "NegativeBinomial", 2, 2, 1),
    "normal-normal": ("Normal", "Normal", "Normal", 2, 2, 1),
    "lognormal-normal": ("Normal", "LogNormal", "LogNormal", 2, 2, 1),
}


def ensure(condition, message):
    if not condition:
        raise ValueError(message)


def number(value):
    return (
        type(value) is float
        and isfinite(value)
        or type(value) is int
        and abs(value) <= COUNT_LIMIT
    )


def positive(value):
    return number(value) and value > 0


def count(value):
    return type(value) is int and 0 <= value <= COUNT_LIMIT


def dictionary(value, keys):
    return isinstance(value, dict) and value.keys() == set(keys)


def text(value):
    return isinstance(value, str) and bool(value.strip())


def validate_model(model):
    ensure(isinstance(model, dict), "Invalid conjugate model")
    family = model.get("family")
    ensure(isinstance(family, str) and family in FAMILIES, "Unknown conjugate family")
    required = {"family", "id", "prior", "training", "predict", "provenance"}
    if family == "dirichlet-multinomial":
        required.add("categories")
    if family in ("normal-normal", "lognormal-normal"):
        required.add("observation_variance")
    ensure(
        dictionary(model, required) and text(model["id"]),
        "Invalid conjugate model specification",
    )
    provenance = model["provenance"]
    ensure(
        isinstance(provenance, dict) and provenance,
        "Missing conjugate model provenance",
    )

    prior, training, predict = model["prior"], model["training"], model["predict"]
    if family == "beta-binomial":
        ensure(
            dictionary(prior, ("alpha", "beta")) and all(map(positive, prior.values())),
            "Invalid Beta prior",
        )
        ensure(
            dictionary(training, ("successes", "trials"))
            and all(map(count, training.values()))
            and training["successes"] <= training["trials"],
            "Invalid Binomial sufficient statistics",
        )
        ensure(
            dictionary(predict, ("trials",))
            and count(predict["trials"])
            and predict["trials"] > 0,
            "The predictive Binomial needs a positive trial count",
        )
    elif family == "dirichlet-multinomial":
        categories = model["categories"]
        ensure(
            isinstance(categories, list)
            and 2 <= len(categories) <= 4096
            and all(map(text, categories))
            and len(set(categories)) == len(categories),
            "Invalid or duplicate category",
        )
        ensure(
            dictionary(prior, ("alpha",))
            and isinstance(prior["alpha"], list)
            and len(prior["alpha"]) == len(categories)
            and all(map(positive, prior["alpha"])),
            "Invalid Dirichlet prior",
        )
        ensure(
            dictionary(training, ("counts",))
            and isinstance(training["counts"], list)
            and len(training["counts"]) == len(categories)
            and all(map(count, training["counts"]))
            and count(sum(training["counts"])),
            "Invalid Multinomial sufficient statistics",
        )
        ensure(
            dictionary(predict, ("trials",))
            and count(predict["trials"])
            and predict["trials"] > 0,
            "The predictive Multinomial needs a positive trial count",
        )
    elif family == "gamma-poisson":
        ensure(
            dictionary(prior, ("shape", "rate")) and all(map(positive, prior.values())),
            "Invalid Gamma prior",
        )
        ensure(
            dictionary(training, ("events", "exposure"))
            and count(training["events"])
            and number(training["exposure"])
            and training["exposure"] >= 0
            and (training["exposure"] > 0 or training["events"] == 0),
            "Invalid Poisson sufficient statistics",
        )
        ensure(
            dictionary(predict, ("exposure",)) and positive(predict["exposure"]),
            "The predictive Poisson needs a positive exposure",
        )
    else:
        ensure(
            dictionary(prior, ("mean", "variance"))
            and number(prior["mean"])
            and positive(prior["variance"]),
            "Invalid Normal prior",
        )
        ensure(
            dictionary(training, ("n", "mean"))
            and count(training["n"])
            and number(training["mean"])
            and (training["n"] > 0 or training["mean"] == 0),
            "Invalid Normal sufficient statistics",
        )
        ensure(
            predict == {} and positive(model["observation_variance"]),
            "Invalid observation variance",
        )


def project_conjugate(spec, node, equations):
    ensure(
        dictionary(spec, ("models", "provenance"))
        and isinstance(spec["provenance"], dict)
        and bool(spec["provenance"])
        and isinstance(spec["models"], list)
        and bool(spec["models"]),
        "Invalid conjugate model collection",
    )
    seen = set()
    for i, model in enumerate(spec["models"]):
        validate_model(model)
        ensure(model["id"] not in seen, "Duplicate conjugate model identifier")
        seen.add(model["id"])
        family = model["family"]
        (
            prior,
            likelihood,
            prediction,
            parameter_width,
            statistic_width,
            predictive_width,
        ) = FAMILIES[family]
        if family == "dirichlet-multinomial":
            predictive_width = parameter_width = statistic_width = len(
                model["categories"]
            )
        fit_parents = [f"prior_{i}", f"training_{i}"]
        predict_parents = [f"posterior_{i}"]
        node(f"prior_{i}", parameter_width)
        node(f"training_{i}", statistic_width)
        if family in ("normal-normal", "lognormal-normal"):
            node(f"observation_variance_{i}", 1)
            fit_parents.append(f"observation_variance_{i}")
            predict_parents.append(f"observation_variance_{i}")
        else:
            node(f"design_{i}", 1)
            predict_parents.append(f"design_{i}")
        node(f"posterior_{i}", parameter_width, parents=fit_parents)
        node(f"prediction_{i}", predictive_width, parents=predict_parents)
        equations.append(
            f"posterior_{i} = BayesUpdate({prior}(prior_{i}), {likelihood}({', '.join(fit_parents[1:])}))"
        )
        equations.append(
            f"prediction_{i} = {prediction}(Integrate({', '.join(predict_parents)}))"
        )


def summarize_observations(rows, *, on_log_scale=False):
    """Reduce finite observations without leaking values into a generated model."""

    from math import log

    rows = list(rows)
    ensure(all(map(number, rows)), "Training observations must be finite")
    if on_log_scale:
        ensure(all(map(positive, rows)), "Lognormal observations must be positive")
        rows = [log(x) for x in rows]
    return {"n": len(rows), "mean": fsum(rows) / len(rows) if rows else 0.0}
