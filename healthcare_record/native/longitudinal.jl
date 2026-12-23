using RxInfer, JSON, SHA, LinearAlgebra

@model function life_chain(y, likelihoods, transitions, prior, steps)
    s[1] ~ Categorical(prior)
    y[1] ~ DiscreteTransition(s[1], likelihoods[1])
    for t in 2:steps
        s[t] ~ DiscreteTransition(s[t-1], transitions[t-1])
        y[t] ~ DiscreteTransition(s[t], likelihoods[t])
    end
end

matrix(rows) = reduce(vcat, [permutedims(Float64.(row)) for row in rows])

function execute_case(spec)
    A = matrix(spec.A)
    D = Float64.(spec.D)
    B = isnothing(spec.B) ? Matrix{Float64}(I, 2, 2) : matrix(spec.B)
    likelihoods = Matrix{Float64}[]
    transitions = Matrix{Float64}[]
    y = Vector{Float64}[]
    ends = Int[]
    for (tick, window) in enumerate(spec.windows)
        # A constant likelihood is neutral under normalization.
        for (k, value) in enumerate(isempty(window) ? [nothing] : window)
            if !isempty(y)
                push!(transitions, k == 1 ? B : Matrix{Float64}(I, 2, 2))
            end
            push!(likelihoods, isnothing(value) ? fill(0.5, 2, 2) : A)
            push!(y, value == 1 ? [0.0, 1.0] : [1.0, 0.0])
        end
        push!(ends, length(y))
    end
    filtered = Vector{Float64}[]
    smoothed = Vector{Float64}[]
    for n in ends
        result = infer(
            model=life_chain(likelihoods=likelihoods, transitions=transitions, prior=D, steps=n),
            data=(y=y[1:n],), iterations=3, returnvars=KeepLast(), free_energy=true
        )
        all(isfinite, result.free_energy) || error("non-finite energy")
        marginals = [collect(probvec(p)) for p in result.posteriors[:s]]
        push!(filtered, last(marginals))
        if n == last(ends)
            smoothed = marginals[ends]
        end
    end
    forecasts = [A * (B * p) for p in filtered]
    return (; id=spec.id, source_sha256=spec.source_sha256, filtered, smoothed,
            forecasts, infer_calls=length(ends), state_sites=length(y))
end

function run_cases(cases)
    pkgversion(RxInfer) == v"6.1.0" || error("RxInfer version mismatch")
    results = map(execute_case, cases)
    println(JSON.json((; julia=string(VERSION), rxinfer=string(pkgversion(RxInfer)), results)))
end

using Base64
run_cases(JSON.parse(String(base64decode("W3siQSI6W1swLjgsMC4yXSxbMC4yLDAuOF1dLCJCIjpbWzAuOSwwLjFdLFswLjEsMC45XV0sIkQiOlswLjUsMC41XSwiaWQiOiJsb25naXR1ZGluYWwiLCJzb3VyY2Vfc2hhMjU2IjoiYzdmOTVjZDkzMDhiYTlkMGQxZTA0N2JkMmRmN2ViNDI4NDgxOWQyY2ZkYzA2MzI3NzBhYjMxMjlmZDUzZDUzNCIsIndpbmRvd3MiOltbMV0sW10sWzBdXX1d"))))
