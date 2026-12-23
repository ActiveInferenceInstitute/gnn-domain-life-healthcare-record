# Probabilistic field model

## GNNSection
ActInfPOMDP

## GNNVersionAndFlags
GNN v1

## ModelName
Probabilistic field model

## StateSpaceBlock
state_1[2,type=float]
likelihood_1[2,2,type=float]
prior_1[2,type=float]
obs_1[1,type=int]
state_2[2,type=float]
likelihood_2[2,2,type=float]
prior_2[2,type=float]
obs_2[1,type=int]
state_3[3,type=float]
likelihood_3[4,3,type=float]
prior_3[3,type=float]
obs_3[3,type=int]
state_4[3,type=float]
likelihood_4[2,3,type=float]
prior_4[3,type=float]
obs_4[1,type=int]
state_5[3,type=float]
likelihood_5[2,3,type=float]
prior_5[3,type=float]
obs_5[1,type=int]
state_6[3,type=float]
likelihood_6[2,3,type=float]
prior_6[3,type=float]
obs_6[1,type=int]
state_7[3,type=float]
likelihood_7[8,3,type=float]
prior_7[3,type=float]
obs_7[1,type=int]
state_8[1,type=float]
rate_8[1,type=float]
shape_8[1,type=float]
obs_8[4,type=int]
constraint_9[1,type=int]
status_9[1,type=int]
constraint_10[1,type=int]
status_10[1,type=int]

## Connections
likelihood_1>obs_1
prior_1>state_1
state_1>obs_1
likelihood_2>obs_2
prior_2>state_2
state_2>obs_2
likelihood_3>obs_3
prior_3>state_3
state_3>obs_3
likelihood_4>obs_4
prior_4>state_4
state_4>obs_4
likelihood_5>obs_5
prior_5>state_5
state_5>obs_5
likelihood_6>obs_6
prior_6>state_6
state_6>obs_6
likelihood_7>obs_7
prior_7>state_7
state_7>obs_7
rate_8>state_8
shape_8>state_8
state_8>obs_8
constraint_9>status_9
constraint_10>status_10

## ModelAnnotation
Independent probabilistic field factors and declared constraints.

## InitialParameterization
profile_version=1

## Time
Static

## ActInfOntologyAnnotation
## Footer
Execute the declared field profile in RxInfer.

## ProbabilisticFields
{"cases":[{"family":"categorical","id":"example:rare-observation","likelihood":[[1e-18,1e-16],[1.0,1.0]],"metadata":{"parameter_provenance":"synthetic","role":"rare_recorded_event"},"observations":[0],"prior":[0.5,0.5]},{"family":"categorical","id":"example:structural-zero","likelihood":[[0.0,1e-16],[1.0,1.0]],"metadata":{"parameter_provenance":"synthetic","role":"structural_zero_measurement"},"observations":[0],"prior":[0.5,0.5]},{"family":"categorical","id":"example:robust-measurement","likelihood":[[0.7852232874772773,0.21477671252272273,0.09858150902809407],[0.11619520349462867,0.46303097196663,0.11619520349462867],[0.04807997057908121,0.23923999785432756,0.6292650267225386],[0.05050153844901285,0.08295231765631968,0.15595826075473862]],"metadata":{"interior_cut_points":[-1.0,0.5,3.0],"mean_grid":[-2.0,0.0,1.5],"method":"Student t with one degree of freedom on a finite mean grid; observed bins use Cauchy CDF differences","parameter_provenance":"synthetic","role":"heavy_tailed_binned_measurement","scale":0.8},"observations":[2,3,2],"prior":[0.25,0.5,0.25]},{"family":"categorical","id":"example:censored-left","likelihood":[[0.22131199999999995,0.578125,0.908875],[0.778688,0.421875,0.09112500000000001]],"metadata":{"event_model":"geometric time to event","hazards":[0.08,0.25,0.55],"outcome_labels":["event duration falls in interval","duration outside interval"],"parameter_provenance":"synthetic","role":"discrete_time_hazard","ticks_since_origin":[0,3]},"observations":[0],"prior":[0.2,0.5,0.3]},{"family":"categorical","id":"example:censored-interval","likelihood":[[0.22084139876351983,0.28839111328125,0.08738830546874997],[0.7791586012364802,0.71160888671875,0.91261169453125]],"metadata":{"event_model":"geometric time to event","hazards":[0.08,0.25,0.55],"outcome_labels":["event duration falls in interval","duration outside interval"],"parameter_provenance":"synthetic","role":"discrete_time_hazard","ticks_since_origin":[3,7]},"observations":[0],"prior":[0.2,0.5,0.3]},{"family":"categorical","id":"example:censored-right","likelihood":[[0.5578466012364802,0.13348388671875,0.0037366945312499976],[0.4421533987635198,0.86651611328125,0.99626330546875]],"metadata":{"event_model":"geometric time to event","hazards":[0.08,0.25,0.55],"outcome_labels":["event duration falls in interval","duration outside interval"],"parameter_provenance":"synthetic","role":"discrete_time_hazard","ticks_since_origin":[7,null]},"observations":[0],"prior":[0.2,0.5,0.3]},{"family":"categorical","id":"example:shared-recording-regime","likelihood":[[0.43200000000000005,0.08250000000000002,0.0022500000000000024],[0.28800000000000003,0.1925,0.04275000000000001],[0.10800000000000001,0.08250000000000002,0.012750000000000011],[0.07200000000000001,0.1925,0.24225],[0.04800000000000001,0.06750000000000002,0.0052500000000000055],[0.03200000000000001,0.1575,0.09975],[0.012000000000000002,0.06750000000000002,0.029750000000000026],[0.008000000000000002,0.1575,0.5652499999999999]],"metadata":{"joint_outcomes":[[0,0,0],[0,0,1],[0,1,0],[0,1,1],[1,0,0],[1,0,1],[1,1,0],[1,1,1]],"outcome_probabilities_given_regime":[[0.1,0.2,0.4],[0.45,0.5,0.7],[0.7,0.85,0.95]],"parameter_provenance":"synthetic","regime_states":["low","medium","high"],"role":"finite_hierarchical_recording_model"},"observations":[5],"prior":[0.2,0.5,0.3]},{"family":"gamma_poisson","id":"example:overdispersed-count","metadata":{"parameter_provenance":"synthetic","predictive_family":"negative binomial","role":"gamma_poisson_overdispersion"},"observations":[0,2,8,3],"rate":0.8,"shape":1.2},{"constraint":{"actual":"prohibited value","kind":"absent"},"family":"deterministic","id":"example:reject-prohibited","metadata":{"expect_constraint":false,"role":"prohibited_field"}},{"constraint":{"actual":5,"expected":[0,3],"kind":"range"},"family":"deterministic","id":"example:reject-invalid-count","metadata":{"expect_constraint":false,"role":"fixed_cardinality"}}],"profile":"probabilistic-fields/v1"}
