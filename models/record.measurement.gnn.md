# Synthetic scalar measurement

## GNNSection
ActInfPOMDP

## GNNVersionAndFlags
GNN v1

## ModelName
Synthetic scalar measurement

## ModelAnnotation
A synthetic reading in arbitrary units measures a latent scalar with additive Gaussian noise. Both variance parameters use squared units.

## StateSpaceBlock
s[1,type=float]
o[1,type=float]
prior_mean[1,type=float]
prior_variance[1,type=float]
noise_variance[1,type=float]

## Connections
prior_mean>s
prior_variance>s
s>o
noise_variance>o

## InitialParameterization
prior_mean=1.5
prior_variance=2.0
noise_variance=0.5
o=2.75

## Equations
s ~ NormalMeanVariance(prior_mean,prior_variance)
o ~ NormalMeanVariance(s,noise_variance)

## Time
Static

## ActInfOntologyAnnotation
s=HiddenState
o=Observation

## Footer
Use the native measurement renderer for conditioning and verification.
