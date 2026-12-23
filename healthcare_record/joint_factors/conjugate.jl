using RxInfer, Distributions, JSON

# The sufficient-statistic factor sends the exact normalized posterior.
# One missing output asks RxInfer to return that full distribution.
struct ConjugateUpdate end
@define_factor_node(node=ConjugateUpdate,type=Stochastic,interfaces=[:out,:family,:prior,:training,:noise])

function posterior_update(family, prior, training, noise)
    if family == "beta-binomial"
        successes, trials = training
        return Beta(prior[1] + successes, prior[2] + (trials - successes))
    elseif family == "dirichlet-multinomial"
        return Dirichlet(prior .+ training)
    elseif family == "gamma-poisson"
        events, exposure = training
        return Gamma(prior[1] + events, inv(prior[2] + exposure))
    elseif family in ("normal-normal", "lognormal-normal")
        count, sample_mean = training
        prior_mean, prior_variance = prior
        count == 0 && return Normal(prior_mean, sqrt(prior_variance))
        prior_precision = inv(prior_variance)
        likelihood_precision = count / noise
        total_precision = prior_precision + likelihood_precision
        mean = prior_mean * (prior_precision / total_precision) +
               sample_mean * (likelihood_precision / total_precision)
        return Normal(mean, sqrt(inv(total_precision)))
    end
    error("Unsupported conjugate family")
end

@define_message_update_rule(
    node=ConjugateUpdate, target=:out,
    args=(q[:family]::PointMass, q[:prior]::PointMass, q[:training]::PointMass, q[:noise]::PointMass),
    body=(args)->posterior_update(mean(args.q[:family]), mean(args.q[:prior]), mean(args.q[:training]), mean(args.q[:noise])),
)

@model function FitConjugate(family, prior, training, noise, posterior)
    posterior ~ ConjugateUpdate(family, prior, training, noise)
end

# The predictive factor integrates over the posterior rather than substituting
# a fitted point estimate. Each distribution preserves the specified support.
struct ConjugatePredictive end
@define_factor_node(node=ConjugatePredictive,type=Stochastic,interfaces=[:out,:family,:fitted,:design])

function prediction_distribution(family, fitted, design)
    if family == "beta-binomial"
        α, β = params(fitted)
        trials = Int(design)
        return trials == 1 ? Bernoulli(mean(fitted)) : BetaBinomial(trials, α, β)
    elseif family == "dirichlet-multinomial"
        α = only(params(fitted))
        return DirichletMultinomial(Int(design), α)
    elseif family == "gamma-poisson"
        shape, scale = params(fitted)
        return NegativeBinomial(shape, inv(1 + scale * design))
    elseif family == "normal-normal"
        return Normal(mean(fitted), sqrt(var(fitted) + design))
    elseif family == "lognormal-normal"
        return LogNormal(mean(fitted), sqrt(var(fitted) + design))
    end
    error("Unsupported conjugate family")
end

@define_message_update_rule(
    node=ConjugatePredictive, target=:out,
    args=(q[:family]::PointMass, q[:fitted]::PointMass, q[:design]::PointMass),
    body=(args)->prediction_distribution(mean(args.q[:family]), mean(args.q[:fitted]), mean(args.q[:design])),
)

@model function PredictConjugate(family, fitted, design, replicate)
    replicate ~ ConjugatePredictive(family, fitted, design)
end

function conjugate_inputs(model)
    prior = model.prior
    training = model.training
    predict = model.predict
    family = model.family
    if family == "beta-binomial"
        return (;prior=[prior.alpha, prior.beta], training=[training.successes, training.trials],
                noise=0.0, design=predict.trials)
    elseif family == "dirichlet-multinomial"
        return (;prior=Float64.(prior.alpha), training=Int.(training.counts),
                noise=0.0, design=predict.trials)
    elseif family == "gamma-poisson"
        return (;prior=[prior.shape, prior.rate], training=[training.events, training.exposure],
                noise=0.0, design=predict.exposure)
    end
    return (;prior=[prior.mean, prior.variance], training=[training.n, training.mean],
            noise=model.observation_variance, design=model.observation_variance)
end

conjugate_parameters(fitted::Beta) = (;alpha=first(params(fitted)), beta=last(params(fitted)))
conjugate_parameters(fitted::Dirichlet) = (;alpha=only(params(fitted)))
conjugate_parameters(fitted::Gamma) = (;shape=shape(fitted), rate=rate(fitted))
conjugate_parameters(fitted::Normal) = (;mean=mean(fitted), variance=var(fitted))

function prediction_summary(d, model)
    family = model.family
    μ, v = mean(d), var(d)
    finite(x::Real) = isfinite(x)
    finite(x::AbstractArray) = all(isfinite, x)
    finite(μ) && finite(v) || error("Predictive moments outside finite precision")
    summary = (;distribution=string(nameof(typeof(d))), mean=μ, variance=v)
    if family == "dirichlet-multinomial"
        return merge(summary, (;categories=collect(model.categories), alpha=last(params(d)),
            trials=model.predict.trials))
    elseif family == "beta-binomial"
        return model.predict.trials == 1 ? merge(summary, (;p=μ)) :
            merge(summary, (;trials=model.predict.trials, alpha=params(d)[2], beta=params(d)[3]))
    elseif family == "gamma-poisson"
        return merge(summary, (;shape=first(params(d)), p=last(params(d))))
    elseif family == "normal-normal"
        return summary
    else
        return merge(summary, (;meanlog=first(params(d)), varlog=last(params(d))^2))
    end
end

function run_conjugate(spec)
    outputs = []
    for item in spec.models
        cfg = conjugate_inputs(item)
        model = FitConjugate(family=item.family, prior=cfg.prior, training=cfg.training, noise=cfg.noise)
        training = infer(;model, data=(posterior=missing,), predictvars=(posterior=KeepLast(),))
        fitted = training.predictions[:posterior]
        predictive = PredictConjugate(family=item.family, fitted=fitted, design=cfg.design)
        result = infer(;model=predictive, data=(replicate=missing,), predictvars=(replicate=KeepLast(),))
        push!(outputs, (;id=item.id, family=item.family, posterior=conjugate_parameters(fitted),
            predictive=prediction_summary(result.predictions[:replicate], item), calls=2))
    end
    return (;outputs)
end
