using RxInfer, JSON, Distributions
# All joint tensors use last-axis-fastest order. Hard zeros never acquire epsilon mass.
struct Potential
    scope::Vector{Int}
    logw::Vector{Float64}
end
function lifelogadd(a,b)
    a == -Inf && return b
    b == -Inf && return a
    return max(a,b) + log1p(exp(-abs(a-b)))
end
function normalized(w)
    peak = maximum(w)
    isfinite(peak) || error("Impossible joint evidence")
    a = exp.(w .- peak)
    return a ./ sum(a)
end
function assignment!(x,scope,card,idx)
    for i in Iterators.reverse(scope)
        idx,x[i] = divrem(idx,card[i])
    end
    return x
end
function offset(x,scope,card)
    k=0
    for i in scope
        k=k*card[i]+x[i]
    end
    return 1+k
end
function axeswidth(scope,card)
    w=1
    for i in scope
        w>typemax(Int)÷card[i] && return typemax(Int)
        w*=card[i]
    end
    return w
end
function loadpotential(f)
    weight=log.(Float64.(f.weights))
    if haskey(f,:observation)
        o=f.observation
        for i in eachindex(weight)
            d=Normal(o.means[i],sqrt(o.variances[i]))
            weight[i]+=o.kind=="left" ? logcdf(d,o.value) : o.kind=="right" ? logccdf(d,o.value) : logpdf(d,o.value)
        end
    end
    return Potential(Int.(f.scope).+1,weight)
end

# Deterministic weighted minimum-degree order. Estimate before allocating a clique.
function planfinite(pots,card,query,cap,budget)
    scopes=[p.scope for p in pots]
    live=setdiff(eachindex(card),query)
    order=Int[]
    peak=0
    bytes=sum(length(p.logw)*8 for p in pots)
    while !isempty(live)
        best=first(live)
        width=typemax(Int)
        for v in live
            scope=unique!(reduce(vcat,[s for s in scopes if v in s];init=Int[]))
            w=axeswidth(scope,card)
            if w<width
                best=v; width=w
            end
        end
        peak=max(peak,width)
        if width>cap || bytes>budget-8*width
            return nothing,peak
        end
        bytes+=8*width
        collectearlier=[s for s in scopes if best in s]
        reduced=setdiff(unique!(reduce(vcat,collectearlier;init=Int[])),[best])
        filter!(s->!(best in s),scopes)
        !isempty(reduced) && push!(scopes,reduced)
        filter!(!=(best),live)
        push!(order,best)
    end
    width=axeswidth(query,card)
    return (width>cap || bytes>budget-8*width) ? (nothing,max(peak,width)) : (order,max(peak,width))
end

function contract(pots,scope,keep,card)
    logw=fill(-Inf,axeswidth(keep,card))
    x=zeros(Int,length(card))
    for idx in 0:axeswidth(scope,card)-1
        assignment!(x,scope,card,idx)
        a=0.0
        for p in pots
            a+=p.logw[offset(x,p.scope,card)]
            a == -Inf && break
        end
        a == -Inf && continue
        k=offset(x,keep,card)
        logw[k]=lifelogadd(logw[k],a)
    end
    any(isfinite,logw) || error("Contradictory zero-support factors")
    return Potential(keep,logw)
end

function exactfinite(pots,card,order,query)
    active=copy(pots)
    for v in order
        bucket=filter(p->v in p.scope,active)
        filter!(p->!(v in p.scope),active)
        scope=unique!(reduce(vcat,[p.scope for p in bucket];init=Int[]))
        push!(active,contract(bucket,scope,setdiff(scope,[v]),card))
    end
    return normalized(contract(active,query,query,card).logw)
end

function beliefpass(pots,card,init)
    # Sum-product messages with damping. Never turn excluded outcomes back on.
    msg=Dict{Tuple{Int,Int},Vector{Float64}}()
    incident=[Int[] for _ in card]
    for (j,p) in enumerate(pots),v in p.scope
        push!(incident[v],j)
        msg[j,v]=log.(normalized(init .* collect(1:card[v]) ./ card[v]))
    end
    incoming(j,v)=reduce(+,[msg[k,v] for k in incident[v] if k!=j];init=zeros(card[v]))
    residual=Inf
    for iter in 1:400
        next=empty(msg)
        residual=0.0
        for (j,p) in enumerate(pots),v in p.scope
            bucket=[p; [Potential([u],incoming(j,u)) for u in p.scope if u!=v]]
            new=normalized(contract(bucket,p.scope,[v],card).logw)
            old=exp.(msg[j,v])
            damped=ifelse.(new .== 0, 0.0, 0.5 .* (new .+ old))
            next[j,v]=log.(damped ./ sum(damped))
            residual=max(residual,maximum(abs.(new.-old)))
        end
        msg=next
        residual<1e-10 && return ([normalized(incoming(0,v)) for v in eachindex(card)],iter,residual)
    end
    return nothing,400,residual
end

# Custom collapsed factor integrates all nuisance variables inside the message.
# Explicitly supplying the requested separator keeps the same graph usable for
# a univariate posterior or a multivariate inter-domain likelihood.
struct FiniteGraph end
@define_factor_node(node=FiniteGraph,type=Stochastic,interfaces=[:out,:potentials,:axes])
@define_message_update_rule(node=FiniteGraph,target=:out,
    args=(q[:potentials]::PointMass,q[:axes]::PointMass),
    body=(args)->begin
        data=mean(args.q[:potentials])
        target=mean(args.q[:axes])
        card,pots,order,initial=data
        prob=if isnothing(order)
            m,_,_=beliefpass(pots,card,initial)
            isnothing(m) && error("Approximation did not converge")
            m[only(target)]
        else
            exactfinite(pots,card,order,target)
        end
        return Categorical(prob)
    end)
@model function FiniteQuery(potentials,axes,answer)
    answer ~ FiniteGraph(potentials,axes)
end
function nativefinite(card,pots,order,target,initial)
    model=FiniteQuery(potentials=Any[card,pots,order,initial],axes=target)
    result=infer(;model,data=(answer=missing,),predictvars=(answer=KeepLast(),))
    return collect(probvec(result.predictions[:answer]))
end
# Support is checked separately. Fixed-point convergence alone cannot certify
# that a cycle of exclusion constraints admits a global assignment.
function feasible_support(pots,card,target,cap,budget)
    hard = [Potential(p.scope, ifelse.(p.logw .== -Inf, -Inf, 0.0))
            for p in pots if any(==(-Inf), p.logw)]
    isempty(hard) && return trues(card[only(target)])
    used=sort!(unique!([target; reduce(vcat,[p.scope for p in hard])]))
    lut=Dict(v=>i for (i,v) in enumerate(used))
    reduced=[Potential([lut[i] for i in p.scope],p.logw) for p in hard]
    q=[lut[only(target)]]
    c=card[used]
    order,_=planfinite(reduced,c,q,cap,budget)
    isnothing(order) && return nothing
    active=copy(reduced)
    try
        for v in order
            bucket=filter(p->v in p.scope,active)
            filter!(p->!(v in p.scope),active)
            scope=unique!(reduce(vcat,[p.scope for p in bucket];init=Int[]))
            push!(active,contract(bucket,scope,setdiff(scope,[v]),c))
        end
        return isfinite.(contract(active,q,q,c).logw)
    catch e
        e isa ErrorException && e.msg=="Contradictory zero-support factors" || rethrow()
        return nothing
    end
end

function run_finite(s)
    card=Int.(s.cardinalities)
    pots=[loadpotential(f) for f in s.factors]
    method=get(s,:method,"auto")
    results=[]
    for q in s.queries
        target=Int.(q).+1
        order,peak=planfinite(pots,card,target,get(s,:cap,65536),get(s,:bytes,2^31))
        isapprox=method=="approximate" || isnothing(order)
        if isapprox
            if method=="exact" || length(q)!=1
                push!(results,(;scope=q,status="withheld",reason="exact budget exceeded or unsupported separator",peak))
                continue
            end
            allowed=feasible_support(pots,card,target,get(s,:cap,65536),get(s,:bytes,2^31))
            if isnothing(allowed)
                push!(results,(;scope=q,status="withheld",reason="empty or uncertified hard support",peak))
                continue
            end
            trials=[beliefpass(pots,card,a) for a in (-1.0,0.0,1.0)]
            if any(t->isnothing(first(t)),trials)
                push!(results,(;scope=q,status="withheld",reason="nonconvergence",peak))
                continue
            end
            gap=maximum(maximum(abs.(first(t)[i].-first(trials[1])[i])) for t in trials for i in eachindex(card))
            if gap>1e-7
                push!(results,(;scope=q,status="withheld",reason="initialization disagreement",gap,peak))
                continue
            end
            p=nativefinite(card,pots,nothing,target,0.0)
            if any(p[.!allowed] .> 0)
                push!(results,(;scope=q,status="withheld",reason="approximation violates structural support",peak))
                continue
            end
            push!(results,(;scope=q,status="approximate",p,peak,gap,iterations=maximum(t[2] for t in trials),residual=maximum(t[3] for t in trials)))
        else
            p=nativefinite(card,pots,order,target,0.0)
            push!(results,(;scope=q,status="exact",p,peak))
        end
    end
    return results
end
