# source_sha256=2374c6e7d20a6d3375b31cee42d5399577f236b9421d5bf31c332509b9e00858
cases = [[1.5, 2.0, 0.5, 2.75], [1.87, 2.0, 0.5, 2.75], [1.5, 2.37, 0.5, 2.75], [1.5, 2.0, 0.87, 2.75], [1.5, 2.0, 0.5, 3.12]]
using RxInfer, JSON
pkgversion(RxInfer) == v"6.1.0" || error("RxInfer version mismatch")
@model function measurement(o, prior_mean, prior_variance, noise_variance)
    s ~ NormalMeanVariance(prior_mean, prior_variance)
    o ~ NormalMeanVariance(s, noise_variance)
end
for case in cases
    prior_mean, prior_variance, noise_variance, o = case
    result = infer(model=measurement(prior_mean=prior_mean,prior_variance=prior_variance,
                   noise_variance=noise_variance),data=(o=o,),returnvars=KeepLast())
    state = result.posteriors[:s]
    println(JSON.json((; posterior_mean=mean(state), posterior_variance=var(state),
        rxinfer=string(pkgversion(RxInfer)), julia=string(VERSION))))
end
