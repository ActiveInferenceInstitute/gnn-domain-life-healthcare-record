using RxInfer, JSON, LinearAlgebra, SHA, Distributions
# Condition a binary history variable on a new measurement. Its two Gaussian
# emissions integrate over a normal posterior on the regression coefficients.
struct MeasurementGivenHistory end
@define_factor_node(node=MeasurementGivenHistory,type=Stochastic,interfaces=[:out,:history,:moments])
@define_message_update_rule(node=MeasurementGivenHistory,target=:history,
    args=(q[:out]::PointMass,q[:moments]::PointMass),
    body=args -> begin
        y=mean(args.q[:out])
        m=mean(args.q[:moments])
        Δ=logpdf(Normal(m[3],sqrt(m[4])),y)-logpdf(Normal(m[1],sqrt(m[2])),y)
        return Bernoulli(1/(1+exp(-Δ)))
    end)
struct RelativeEvidence end
@define_factor_node(node=RelativeEvidence,type=Stochastic,interfaces=[:out,:history])
@define_message_update_rule(node=RelativeEvidence,target=:history,
    args=(q[:out]::PointMass,),
    body=args -> begin
        w=mean(args.q[:out])
        0.0<=w<=1.0 || error("Invalid relative likelihood")
        return Bernoulli(w)
    end)
@model function combine_history(prior,moments,count,y)
    for i in 1:count
        history[i] ~ Bernoulli(prior[i])
        y[i] ~ MeasurementGivenHistory(history[i],moments[i])
    end
end
@model function history_from_message(prior,count,y)
    for i in 1:count
        history[i] ~ Bernoulli(prior[i])
        y[i] ~ RelativeEvidence(history[i])
    end
end
function run_mixture(spec)
    bytes=read(only(ARGS))
    data=JSON.parse(String(copy(bytes)))
    length(spec.models)==length(data) || error("Unexpected fold count")
    outputs=[]
    for (m,d) in zip(spec.models,data)
        m.id==d.id && d.features==m.features || error("Incorrect fold inputs")
        answers=Float64[]
        if spec.mode!="update"
            V=reduce(vcat,[permutedims(Float64.(row)) for row in m.covariance])
            isposdef(Symmetric(V)) || error("Invalid Gaussian covariance")
        end
        calls=0
        for rows in Iterators.partition(d.x,128)
            count=length(rows)
            x=[Float64[1.;row[1:end-1]...] for row in rows]
            all(v->length(v)==length(m.features)+1 && all(isfinite,v),x) || error("Invalid inputs")
            y=[Float64(r[end]) for r in rows]
            prior=spec.mode=="likelihood" ? fill(0.5,count) : [1/(1+exp(-dot(v,Float64.(m.history)))) for v in x]
            if spec.mode=="update"
                model=history_from_message(;prior,count)
            else
                moments=map(x) do v
                    a=[v;0.]; b=[v;1.]
                    beta=Float64.(m.response)
                    [dot(a,beta), m.noise+dot(a,V,a), dot(b,beta),m.noise+dot(b,V,b)]
                end
                model=combine_history(;prior,moments,count)
            end
            result=infer(;model,data=(y=y,),returnvars=(history=KeepLast(),))
            append!(answers,mean.(result.posteriors[:history]))
            calls+=1
        end
        push!(outputs,(;id=m.id,posterior=answers,calls))
    end
    return (;inputs_sha256=bytes2hex(sha256(bytes)),outputs)
end
