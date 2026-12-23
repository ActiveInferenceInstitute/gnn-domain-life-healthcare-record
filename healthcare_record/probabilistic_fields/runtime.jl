using Base64, JSON, RxInfer, SHA

@model function categorical_field(prior, likelihood, obs, count)
    state ~ Categorical(prior)
    for j in 1:count
        obs[j] ~ DiscreteTransition(state, likelihood[j])
    end
end

@model function gaussian_field(mu, variance, noise, obs, count)
    state ~ NormalMeanVariance(mu, variance)
    for j in 1:count
        obs[j] ~ NormalMeanVariance(state, noise)
    end
end

@model function bernoulli_field(alpha, beta, obs, count)
    state ~ Beta(alpha, beta)
    for j in 1:count
        obs[j] ~ Bernoulli(state)
    end
end

@model function count_field(shape, rate, obs, count)
    state ~ GammaShapeRate(shape, rate)
    for j in 1:count
        obs[j] ~ Poisson(state)
    end
end

@model function multinomial_field(concentration, obs, count)
    state ~ Dirichlet(concentration)
    for j in 1:count
        obs[j] ~ Categorical(state)
    end
end

function infer_state(spec, obs)
    result = infer(model=spec, data=(obs=obs,), returnvars=KeepLast())
    return result.posteriors[:state]
end

onehot_data(obs, width) = [[Float64(i == value + 1) for i in 1:width] for value in obs]
as_matrix(rows) = reduce(vcat, [permutedims(Float64.(row)) for row in rows])

function categorical_native(likelihood, prior, obs)
    factors = Matrix{Float64}[]
    encoded = Vector{Float64}[]
    logweights = log.(prior)
    for value in obs
        index = value + 1
        row = likelihood[index, :]
        logweights += log.(row)
        if maximum(row) < 1e-12
            # Rescale observed likelihoods by a state-independent constant.
            # The second outcome absorbs the remaining probability of each column.
            scaled = row / maximum(row)
            push!(factors, vcat(permutedims(scaled), permutedims(1 .- scaled)))
            push!(encoded, [1.0, 0.0])
        else
            push!(factors, likelihood)
            push!(encoded, only(onehot_data([value], size(likelihood, 1))))
        end
    end
    state = infer_state(categorical_field(; prior, likelihood=factors, count=length(obs)), encoded)
    marginal = collect(probvec(state))
    weights = exp.(logweights .- maximum(logweights))
    reference = weights ./ sum(weights)
    maximum(abs.(marginal - reference)) <= 1e-10 ||
        error("RxInfer categorical result fails log-space numerical verification")
    return marginal
end

function evaluate(case)
    obs = case.observations
    n = length(obs)
    family = case.family
    if family == "categorical"
        likelihood = as_matrix(case.likelihood)
        marginal = categorical_native(likelihood, Float64.(case.prior), obs)
        return (; posterior=marginal, predictive=likelihood * marginal)
    elseif family == "gaussian" || family == "lognormal"
        readings = Float64.(obs)
        if family == "lognormal"
            readings = log.(readings)
        end
        state = infer_state(gaussian_field(mu=Float64(case.mean), variance=Float64(case.variance), noise=Float64(case.noise), count=n), readings)
        m, v = mean(state), var(state)
        if family == "lognormal"
            predictive_variance = v + case.noise
            return (; posterior=[m,v], predictive=[exp(m+predictive_variance/2), expm1(predictive_variance)*exp(2m+predictive_variance)])
        end
        return (; posterior=[m,v], predictive=[m,v+case.noise])
    elseif family == "beta_bernoulli"
        state = infer_state(bernoulli_field(alpha=Float64(case.alpha), beta=Float64(case.beta), count=n), Int.(obs))
        return (; posterior=collect(params(state)), predictive=[1-mean(state),mean(state)])
    elseif family == "gamma_poisson"
        state = infer_state(count_field(shape=Float64(case.shape), rate=Float64(case.rate), count=n), Int.(obs))
        m, v = mean(state), var(state)
        return (; posterior=[m*m/v,m/v], predictive=[m,m+v])
    elseif family == "dirichlet_categorical"
        concentration = Float64.(case.concentration)
        state = infer_state(multinomial_field(concentration=concentration, count=n),
                            onehot_data(obs, length(concentration)))
        return (; posterior=collect(first(params(state))), predictive=mean(state))
    end
    error("Unsupported runtime family " * family)
end

function run_gnn_cases(cases, source_sha256, backend_sha256)
    pkgversion(RxInfer) == v"6.1.0" || error("RxInfer version mismatch")
    receipts = []
    for c in cases
        if c.family == "deterministic"
            push!(receipts, (; id=c.id, family=c.family, status="constraint", holds=constraint_holds(c)))
        elseif c.family == "unsupported"
            push!(receipts, (; id=c.id, family=c.family, status="unsupported"))
        else
            try
                value = evaluate(c)
                all(isfinite, value.posterior) && all(isfinite, value.predictive) || error("Nonfinite result")
                push!(receipts, (; id=c.id, family=c.family, status="inferred", value...))
            catch err
                push!(receipts, (; id=c.id, family=c.family, status="error", error=sprint(showerror,err)))
            end
        end
    end
    println(JSON.json((; source_sha256, backend_sha256, rxinfer=string(pkgversion(RxInfer)), julia=string(VERSION), results=receipts)))
end

function same_json(expected, actual; subset=false)
    if expected isa AbstractDict
        actual isa AbstractDict || return false
        subset || length(expected) == length(actual) || return false
        return all(haskey(actual,k) && same_json(v,actual[k]; subset) for (k,v) in pairs(expected))
    elseif expected isa AbstractVector
        actual isa AbstractVector || return false
        return subset ? all(any(same_json(e,a; subset) for a in actual) for e in expected) :
                        (length(expected) == length(actual) && all(same_json(e,a) for (e,a) in zip(expected,actual)))
    elseif expected isa Bool || actual isa Bool
        return expected === actual
    end
    return expected isa Real && actual isa Real ? expected == actual : isequal(expected, actual)
end

function constraint_holds(c)
    kind = c.constraint.kind
    if kind == "equal"
        return same_json(c.constraint.expected, c.constraint.actual)
    elseif kind == "pattern"
        return same_json(c.constraint.expected, c.constraint.actual; subset=true)
    elseif kind == "absent"
        return c.constraint.actual === nothing
    elseif kind == "object"
        return c.constraint.actual isa AbstractDict
    elseif kind == "array"
        return c.constraint.actual isa AbstractVector
    elseif kind == "range"
        lower, upper = c.constraint.expected
        x = c.constraint.actual
        return (lower === nothing || lower <= x) && (upper === nothing || x <= upper)
    elseif kind == "member"
        return any(same_json(e, c.constraint.actual) for e in c.constraint.expected)
    end
    error("Unsupported constraint " * kind)
end
