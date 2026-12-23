using RxInfer, JSON, LinearAlgebra, SHA

# X contains only predictors. y is never exposed to the graph.
@model function GaussianPrediction(x, beta, predictive_noise, y, count)
    for i in 1:count
        y[i] ~ NormalMeanVariance(dot(beta, x[i]), predictive_noise[i])
    end
end

@model function LogisticPrediction(x, beta, y, count)
    for i in 1:count
        y[i] ~ Bernoulli(1.0 / (1.0 + exp(-dot(beta, x[i]))))
    end
end

function regression_results(m, rows)
    beta = Float64[m.intercept; m.coefficients...]
    gaussian = m.family == "gaussian"
    C = get(m, :covariance, nothing)
    V = isnothing(C) ? zeros(length(beta),length(beta)) : reduce(vcat, [permutedims(Float64.(r)) for r in C])
    isposdef(Symmetric(V + (1e-10 * max(1.0,opnorm(V))) * I)) || error("Invalid covariance")
    μ, σ² = Float64[], Float64[]
    calls = 0
    for group in Iterators.partition(rows,256)
        x = [Float64[1.0; r...] for r in group]
        all(v->length(v)==length(beta) && all(isfinite,v),x) || error("Feature vector mismatch")
        count = length(x)
        if gaussian
            predictive_noise = [m.variance + dot(row,V,row) for row in x]
            model = GaussianPrediction(;x,beta,predictive_noise,count)
        else
            model = LogisticPrediction(;x,beta,count)
        end
        result = infer(;model,data=(y=fill(missing,count),),predictvars=(y=KeepLast(),))
        calls += 1
        append!(μ,mean.(result.predictions[:y]))
        append!(σ²,var.(result.predictions[:y]))
    end
    all(isfinite,μ) && all(isfinite,σ²) && !isempty(μ) || error("Invalid predictions")
    return (;id=m.id,means=μ,variances=σ²,calls)
end

function run_regression(spec)
    bytes = read(only(ARGS))
    data = JSON.parse(String(copy(bytes)))
    length(data)==length(spec.models) || error("Wrong number of model inputs")
    outputs = []
    for (m,d) in zip(spec.models,data)
        m.id==d.id && m.features==d.features || error("Input/model mismatch")
        push!(outputs,regression_results(m,d.x))
    end
    return (;inputs_sha256=bytes2hex(sha256(bytes)), outputs)
end
