# Longitudinal inference from a synthetic record

## GNNSection
ActInfPOMDP

## GNNVersionAndFlags
GNN v1

## ModelName
Synthetic longitudinal record

## ModelAnnotation
A latent binary state evolves over discrete encounter windows. Documented Boolean measurements have an explicit observation likelihood. Empty windows advance the state without adding evidence. Repeated measurements with the same evidence identity contribute once.

## StateSpaceBlock
s[2,type=int]
o[2,type=int]
A[2,2,type=float]
B[2,2,type=float]
D[2,type=float]

## Connections
D>s
s>o
A>o
B>s

## InitialParameterization
D={0.5,0.5}
A={{0.8,0.2},{0.2,0.8}}
B={{0.9,0.1},{0.1,0.9}}

## Equations
P(o_t|s_t)=A
P(s_t|s_{t-1})=B
P(s_0)=D

## Time
Dynamic
DiscreteTime
ModelTimeHorizon=3

## ActInfOntologyAnnotation
s=HiddenState
o=Observation
A=LikelihoodMatrix
B=TransitionMatrix
D=InitialStatePrior

## Footer
State and observation index zero represent absence. Index one represents presence. Run the exact reference filter with sh run.sh quick.
