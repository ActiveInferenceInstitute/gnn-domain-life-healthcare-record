# Native factor nodes for a binary activation DAG with hard implications.
# One independent gate per term. State_i = gate_i AND all parent states.
# The renderer passes only JSON values; no data identifiers become Julia code.
module PhenotypeTraitFactors
using RxInfer, JSON, Random

const CLIQUE_LIMIT = 65_536
const MEMORY_LIMIT = 2 * 1024^3
struct BudgetExceeded <: Exception
    reason::String
end

struct StateWeight
    logw::Vector{Float64}
end
struct TraitClique end
struct TraitSeparator end
struct TraitAssay end

# DiscreteTransition and ordinary categorical products can floor structural
# zeros. Keep every impossible assignment at -Inf through all message products.
function normalized(w::Vector{Float64})
    m = maximum(w)
    isfinite(m) || error("Trait evidence has empty or non-finite support")
    w .-= m
    w .-= log(sum(exp, w))
    return StateWeight(w)
end
BayesBase.default_prod_rule(::Type{StateWeight}, ::Type{StateWeight}) =
    BayesBase.PreserveTypeProd(StateWeight)
BayesBase.prod(::BayesBase.PreserveTypeProd{StateWeight}, a::StateWeight, b::StateWeight) =
    normalized(a.logw + b.logw)

@define_factor_node(node=TraitClique, type=Stochastic, interfaces=[:out, :weights])
@define_factor_node(node=TraitSeparator, type=Stochastic, interfaces=[:out, :state, :codes])
@define_factor_node(node=TraitAssay, type=Stochastic, interfaces=[:out, :state, :active])
@define_message_update_rule(node=TraitClique, target=:out, args=(q[:weights]::PointMass,),
    body=args -> normalized(copy(mean(args.q[:weights]))))
@define_message_update_rule(node=TraitClique, target=:weights, args=(q[:out]::PointMass,),
    body=args -> normalized(copy(mean(args.q[:out]))))

# A separator potential equals one precisely when the two clique assignments
# agree on every shared variable. Integrate over each sparse preimage in log space.
function transfer(msg, codes, reverse_direction)
    from, to = reverse_direction ? reverse(codes) : codes
    pooled = fill(-Inf, max(maximum(from), maximum(to)))
    for k in eachindex(from)
        i = from[k]
        a, b = pooled[i], msg.logw[k]
        if isfinite(b)
            pooled[i] = max(a, b) + log1p(exp(-abs(a-b)))
        end
    end
    return normalized(pooled[to])
end
@define_message_update_rule(node=TraitSeparator, target=:out,
    args=(m[:state]::StateWeight, q[:codes]::PointMass),
    body=args -> transfer(args.m[:state], mean(args.q[:codes]), false))
@define_message_update_rule(node=TraitSeparator, target=:state,
    args=(m[:out]::StateWeight, q[:codes]::PointMass),
    body=args -> transfer(args.m[:out], mean(args.q[:codes]), true))

@model function clique_model(n, parent, separators, base, potentials)
    state[1] ~ TraitClique(base)
    for i in 2:n
        state[i] ~ TraitSeparator(state[parent[i]], separators[i])
    end
    for j in 1:n
        potentials[j] ~ TraitClique(state[j])
    end
end

struct Node
    id::String
    parents::Vector{Int}
    p::Float64
    likelihood::Vector{Float64}
end
function read_nodes(spec)
    nodes = Node[]
    names = Set{String}()
    for raw in spec["nodes"]
        id = String(raw["id"])
        !isempty(id) && !(id in names) || error("Bad trait identifier")
        push!(names, id)
        all(x -> x isa Integer && !(x isa Bool), raw["parents"]) || error("Noninteger parent")
        parents = Int[x + 1 for x in raw["parents"]]
        allunique(parents) && all(k -> 1 <= k <= length(nodes), parents) ||
            error("Invalid DAG ordering or duplicate parent")
        p = Float64(raw["p"])
        y = Float64.(raw["likelihood"])
        0 <= p <= 1 && length(y) == 2 && all(t -> isfinite(t) && t >= 0, y) &&
            maximum(y) > 0 || error("Invalid gate parameters")
        push!(nodes, Node(id, parents, p, y))
    end
    isempty(nodes) && error("Empty graph")
    return nodes
end
function ancestry(nodes)
    classes = Vector{Vector{Int}}()
    total = 0
    for (i, node) in enumerate(nodes)
        ids = Int[i]
        for a in node.parents
            append!(ids, classes[a])
        end
        sort!(unique!(ids))
        total += length(ids)
        32 * total <= MEMORY_LIMIT || throw(BudgetExceeded("ancestry allocation"))
        push!(classes, ids)
    end
    return classes
end

# Minimum-degree triangulation. Every family belongs to the first bag in which
# a family member is eliminated. Reverse elimination gives a rooted tree.
function tree(nodes, subset)
    n = length(subset)
    # Refuse projected high-degree or very large moralized graphs before
    # allocating the pairwise adjacency, including user-supplied DAGs.
    n * 96_000 + 64 * sum((length(nodes[i].parents)+1)^2 for i in subset) <=
        MEMORY_LIMIT || throw(BudgetExceeded("moral graph allocation"))
    neighbors = Dict(i => Set{Int}() for i in subset)
    for i in subset
        family = [nodes[i].parents; i]
        for j in family, k in family
            j != k && push!(neighbors[j], k)
        end
    end
    remaining = sort(subset; by=i -> nodes[i].id)
    bags = Vector{Vector{Int}}(undef, n)
    rank = Dict{Int,Int}()
    pivots = zeros(Int, n)
    for j in n:-1:1
        k = argmin([length(neighbors[i]) for i in remaining])
        x = remaining[k]
        deleteat!(remaining, k)
        adj = neighbors[x]
        length(adj) < 63 || throw(BudgetExceeded("separator mask width"))
        bags[j] = sort!([collect(adj); x])
        rank[x] = j
        pivots[j] = x
        for a in adj
            delete!(neighbors[a], x)
            union!(neighbors[a], adj)
            delete!(neighbors[a], a)
        end
    end
    parent = ones(Int, n)
    families = [Int[] for _ in 1:n]
    for j in eachindex(bags)
        x = pivots[j]
        for a in bags[j]
            if a != x
                parent[j] = max(parent[j], rank[a])
            end
        end
        # Separate connected components get an empty separator to the root.
        if j > 1
            all(a -> a == x || a in bags[parent[j]], bags[j]) || error("Invalid running intersection")
        end
        place = maximum(a -> rank[a], nodes[x].parents; init=rank[x])
        push!(families[place], x)
    end
    return bags, parent, families, pivots
end

bit(bag, x) = UInt64(1) << (searchsortedfirst(bag, x) - 1)
function support(nodes, bag, families)
    rows, logw = UInt64[], Float64[]
    # Enumerate topologically and prune each impossible child before branching.
    parentmasks = [sum((bit(bag, p) for p in nodes[x].parents if p in bag);
                       init=UInt64(0)) for x in bag]
    owners = [x in families for x in bag]
    function visit(j, mask, value)
        if j > length(bag)
            length(rows) < CLIQUE_LIMIT || throw(BudgetExceeded("feasible assignments"))
            push!(rows, mask)
            push!(logw, value)
            return
        end
        x = nodes[bag[j]]
        enabled = mask & parentmasks[j] == parentmasks[j]
        for present in (false, true)
            present && !enabled && continue
            y = x.likelihood[1 + Int(present)]
            y > 0 || continue
            candidate = value
            if owners[j]
                # Each factor is applied exactly once even across diamonds.
                p = enabled ? x.p : 0.0
                q = present ? p : 1 - p
                q > 0 || continue
                candidate += log(q) + log(y)
            end
            visit(j+1, present ? mask | (UInt64(1) << (j-1)) : mask, candidate)
        end
    end
    visit(1, UInt64(0), 0.0)
    isempty(rows) && error("Impossible trait evidence")
    return rows, logw
end

function sparse_projection(bag, shared, states)
    bits = [bit(bag, x) for x in shared]
    return [1 + sum((Int(mask & b != 0) << (i - 1) for (i, b) in enumerate(bits));
                    init=0) for mask in states]
end

function exact(nodes, subset)
    bags, parent, families, pivots = tree(nodes, subset)
    rows = Vector{UInt64}[]
    potentials = Vector{Float64}[]
    separators = Vector{Vector{Int}}[]
    n = length(subset)
    estimate = n * 96_000
    for j in 1:n
        states, weights = support(nodes, bags[j], families[j])
        push!(rows, states)
        push!(potentials, weights)
        shared = j == 1 ? Int[] : intersect(bags[parent[j]], bags[j])
        left = sparse_projection(bags[parent[j]], shared, rows[parent[j]])
        right = sparse_projection(bags[j], shared, states)
        # Compress separator codes jointly: not every bit pattern is possible.
        ids = Dict(v => k for (k, v) in enumerate(unique([left; right])))
        push!(separators, [[ids[x] for x in left], [ids[x] for x in right]])
        estimate += 256 * (length(left) + length(right))
        estimate <= MEMORY_LIMIT || throw(BudgetExceeded("message allocation"))
    end
    model = clique_model(n=n, parent=parent, separators=separators, base=zeros(length(rows[1])))
    result = infer(model=model, data=(potentials=potentials,), returnvars=KeepLast())
    beliefs = result.posteriors[:state]
    probs = Dict{Int,Float64}()
    mismatch = 0.0
    function marginal(codes, msg, count)
        v = zeros(count)
        for (i, x) in enumerate(codes)
            v[x] += exp(msg.logw[i])
        end
        return v
    end
    for j in 1:n
        flag = bit(bags[j], pivots[j])
        probs[pivots[j]] = sum((exp(beliefs[j].logw[k]) for k in eachindex(rows[j])
                                if rows[j][k] & flag != 0); init=0.0)
        if j != 1
            a, b = separators[j]
            count = max(maximum(a), maximum(b))
            err = maximum(abs, marginal(a, beliefs[parent[j]], count) - marginal(b, beliefs[j], count))
            mismatch = max(mismatch, err)
        end
    end
    mismatch <= 1e-10 || error("Inconsistent clique separator marginals")
    for i in subset
        all(probs[i] <= probs[a]+1e-10 for a in nodes[i].parents) ||
            error("Trait implication violated")
    end
    return probs, (cliques=n, states=maximum(length, rows), width=maximum(length,bags)-1,
                   separator_error=mismatch, estimated_bytes=estimate)
end

# Approximate joint model. Sample only gates that can affect observations.
# All other gates integrate out exactly conditional on these shared gates.
@define_message_update_rule(node=TraitAssay, target=:state,
    args=(q[:out]::PointMass, q[:active]::PointMass),
    body=args -> begin
        status = mean(args.q[:active])
        likelihood = mean(args.q[:out])
        normalized([log(likelihood[1 + Int(x)]) for x in status])
    end)
@model function particle_model(uniform, active, n, reports)
    state ~ TraitClique(uniform)
    for i in 1:n
        reports[i] ~ TraitAssay(state, active[i])
    end
end

function sample_run(nodes, groups, free, observed, gate_ids, paths, n, seed)
    rng = Xoshiro(seed)
    gates = [rand(rng, n) .< nodes[k].p for k in gate_ids]
    function flags(group)
        active = trues(n)
        for i in group
            active .&= gates[i]
        end
        return active
    end
    active = [flags(paths[i]) for i in observed]
    y = [nodes[i].likelihood for i in observed]
    # An empty dataset still has a uniform likelihood over the proposal.
    if isempty(y)
        push!(active, trues(n))
        push!(y, [1.0, 1.0])
    end
    any(k -> all(i -> y[i][1+Int(active[i][k])] > 0, eachindex(y)), 1:n) ||
        return nothing, 0.0
    model = particle_model(uniform=zeros(n), active=active, n=length(y))
    result = infer(model=model, data=(reports=y,), returnvars=KeepLast())
    weights = exp.(result.posteriors[:state].logw)
    estimates = copy(free)
    for (group, targets) in groups
        enabled = flags(group)
        v = sum((weights[i] for i in eachindex(weights) if enabled[i]); init=0.0)
        for k in targets
            estimates[k] *= v
        end
    end
    return estimates, inv(sum(abs2, weights))
end

function approximate(nodes, paths; reason="requested")
    observed = [k for (k, x) in enumerate(nodes) if x.likelihood[1] != x.likelihood[2]]
    gate_ids = sort!(unique!([a for i in observed for a in paths[i]]))
    gate_index = Dict(a => i for (i, a) in enumerate(gate_ids))
    free = ones(length(nodes))
    shared = Vector{Int}[]
    groups = Dict{Vector{Int},Vector{Int}}()
    for (i, path) in enumerate(paths)
        ids = Int[]
        for k in path
            if haskey(gate_index, k)
                push!(ids, gate_index[k])
            else
                free[i] *= nodes[k].p
            end
        end
        push!(shared, ids)
        push!(get!(groups, ids, Int[]), i)
    end
    n = 65_536
    required = n * (length(gate_ids) + 128 * max(length(observed),1))
    required <= MEMORY_LIMIT || throw(BudgetExceeded("particle memory"))
    seeds = [501, 502, 503, 504]
    replicates, effective = Vector{Float64}[], Float64[]
    for seed in seeds
        probs, ess = sample_run(nodes, groups, free, observed, gate_ids, shared, n, seed)
        if isnothing(probs)
            return (;status="withheld", posterior=nothing,
                     diagnostics=(reason="no sampled evidence support", seed=seed))
        end
        push!(replicates, probs)
        push!(effective, ess)
    end
    estimates = hcat(replicates...)
    spread = maximum(maximum(estimates; dims=2) - minimum(estimates; dims=2))
    means = vec(mean(estimates; dims=2))
    implications = all(all(means[i] <= means[a]+1e-10 for a in nodes[i].parents)
                       for i in eachindex(nodes))
    stable = spread <= 0.025 && minimum(effective) >= 0.2*n && implications
    return (;status=stable ? "ok" : "withheld",
             posterior=stable ? means : nothing,
             diagnostics=(method="RxInfer weighted ancestral particles", particles=n,
                trigger=reason, seeds, effective, spread, observed=length(observed),
                sampled_gates=length(gate_ids), integrated_gates=length(nodes)-length(gate_ids),
                estimated_bytes=required, ess_min_fraction=0.2, spread_max=0.025))
end

function solve(spec)
    nodes = read_nodes(spec)
    mode = spec["mode"]
    paths = ancestry(nodes)
    if mode == "approximate"
        return approximate(nodes, paths)
    elseif mode == "joint"
        try
            p, diagnostics = exact(nodes, collect(eachindex(nodes)))
            return (;status="ok", posterior=[p[i] for i in eachindex(nodes)], diagnostics)
        catch e
            e isa BudgetExceeded || rethrow()
            return approximate(nodes, paths; reason=e.reason)
        end
    elseif mode == "closures"
        p = Float64[]
        cliques = states = width = estimate = 0
        mismatch = 0.0
        for (i, subset) in enumerate(paths)
            marginals, d = exact(nodes, subset)
            push!(p, marginals[i])
            cliques += d.cliques
            states = max(states, d.states)
            width = max(width, d.width)
            estimate = max(estimate, d.estimated_bytes)
            mismatch = max(mismatch, d.separator_error)
        end
        return (;status="ok", posterior=p, diagnostics=(models=length(p), cliques, states, width,
                 estimated_bytes=estimate, separator_error=mismatch))
    end
    error("Unsupported trait solver mode")
end
function run(spec)
    try
        solve(spec)
    catch e
        e isa BudgetExceeded || rethrow()
        return (;status="withheld", posterior=nothing, diagnostics=(reason=e.reason,))
    end
end
end
run_traits(spec) = PhenotypeTraitFactors.run(spec)
