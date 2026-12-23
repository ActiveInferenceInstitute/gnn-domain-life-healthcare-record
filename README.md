# GNN healthcare records

Part of the GNN Life release: [manuscript and DOI 10.5281/zenodo.25578807](https://doi.org/10.5281/zenodo.25578807) · [gnn-life repository](https://github.com/ActiveInferenceInstitute/gnn-life)

Import a synthetic FHIR JSON resource or Bundle into a reversible field index. Each object,
array, scalar and array occurrence has an RFC 6901 JSON pointer. JSON numbers retain their
lexical form, including trailing zeros. FHIR links, identifiers, primitive metadata, narrative,
inline binary values, custom extensions and unrecognized fields survive reconstruction.
External resources and attachments are represented by their supplied references or URLs.

## Run offline

Use Python 3.14 or 3.15. From the repository root:

```sh
sh run.sh check
sh run.sh quick
python3 -m healthcare_record index R4 fixtures/record.json > fields.json
python3 -m healthcare_record restore fields.json
python3 -m healthcare_record extract fixtures/record.json fixtures/mapping.json > packet.json
python3 -m healthcare_record attach packet.json fixtures/record.json
```

The record and exchange commands work independently of the phenotype package. The bridge
uses an explicit test-code mapping and links derived findings to source observations.
The derived view contains the source digest and never rewrites the original FHIR record.

## Field catalogs and GNN bindings

`catalog R4` and `catalog R5` output the bundled field catalogs. Each catalog records the
upstream archive hash, all supported StructureDefinition snapshots, and each element's id,
path, cardinality, types, applicable bindings and constraints. `catalog R4 --archive
definitions.json.zip --profile local-profile.json` compiles the official archive with supplied
profiles that have snapshots. Profiles are inventoried by canonical URL and version.
The instance index uses base element bindings. A null schema binding indicates a preserved
instance property the binder could not resolve. Use the HL7 validator to validate profiles,
FHIRPath constraints and vocabulary membership.

The upstream sources are [FHIR R4](https://hl7.org/fhir/R4/downloads.html) and
[FHIR R5](https://hl7.org/fhir/R5/downloads.html) definitions. The bundled catalogs contain
649 definitions and 12,927 snapshot elements for R4, and 295 definitions and 15,312 snapshot
elements for R5. This includes everything in the definitions archives' resource, datatype,
other profile and extension-definition bundles that is a StructureDefinition.

The [complete record model](models/record.complete.gnn.md) describes the deterministic
index and reconstruction operators exposed by the CLI.

The [longitudinal model](models/record.longitudinal.gnn.md) declares priors, transitions and
likelihoods for the included synthetic measurement sequence. Its exact reference filter handles
missing windows and duplicate evidence. Structured import preserves the supplied fields and
exposes their paths for model bindings without assigning each field a statistical likelihood.

## Scope

JSON round trips preserve semantics and numeric lexemes. Whitespace may change. Bundle reference
strings remain intact. Phenotype extraction supports one human patient and final Boolean
observations that match the versioned packet contract. It rejects a record carrying modifier
extensions because this example has no rules for their semantics. The included terminology
mapping uses synthetic codes exclusively and does not provide clinical guidance.

Evidence ids include the Bundle entry's full URL when available, the resource type and id,
and the FHIR version id. Relative resource identities are local to their source dataset.
Use consistent full URLs before comparing evidence across datasets. Inference returned by
the phenotype model is attached only when its lineage matches findings for the same term.

See [openEHR indexing and OMOP PERSON projection](docs/secondary-formats.md) for the
secondary standards adapters.

`python3 -m healthcare_record references R4 fixtures/record.json` reports resolved, ambiguous
and unresolved Reference paths without fetching data. The audit matches contained ids, exact
Bundle full URLs and resource type/id pairs. Resolving against a FHIR server's base URL
requires server context.

## Complete record GNN and deterministic Julia execution

Run these commands from the source root with Julia 1.13 and Python 3.14 or 3.15.
Each compilation creates a new directory holding a full copy of the supplied data.
Use a fresh destination for each record. All examples below use synthetic data.

```sh
python3 -m healthcare_record compile-fields R4 fixtures/record.json compiled-R4
python3 -m healthcare_record verify-fields compiled-R4
python3 -m healthcare_record compile-fields R5 fixtures/record.json compiled-R5
python3 -m healthcare_record verify-fields compiled-R5
julia --startup-file=no models/record.complete.jl
```

The field compiler emits a deterministic GNN document for every supplied occurrence
in the record and a second document for the schema. The instance model uses one
integer vector per node, containing ASCII JSON token bytes. This keeps numeric
precision, identifiers, text and binary payloads reversible. Object and array
tokens are opening delimiters. Each child points to its parent. The ordered
bindings map supplies JSON keys, indices, field types and schema links. Unknown
fields retain their own variables and appear in `unresolved_pointers`.

The schema model gives every catalog element its own count variable. The counts
measure actual links to that element, including containers and array occurrences.
Unused profiles have zero counts. These are structural checks. Probability
distributions belong to the separate longitudinal model. The 65-node fixture
exercises 40 distinct base schema bindings in each release.

The domain renderer reads GNN declarations and parameters and checks each graph
against the binding map. The generated Julia program recomputes all occurrence
counts, reconstructs JSON and checks the source digest after JSON normalization.
The verifier independently recompiles the result against the bundled catalog and
requires matching documents and bindings. The deterministic renderer uses
Julia Base64 and SHA. RxInfer is used separately for probabilistic inference.

The packaged R4 demonstration is in `models/record.complete.gnn.md` and
`models/record.complete.jl`. Its sidecars `record.complete.bindings.json.gz`
and `record.schema.gnn.md.gz` contain the binding map and schema document.
Installed wheels place those files under `share/gnn-domain-life-healthcare-record/models`.
The generated schema catalog counts use the domain renderer's deterministic
GNN subset. Native verification requires Julia and reports failures explicitly.

## Schema-wide probability cases

```sh
gnn-healthcare-record probability-cases R4 --summary
gnn-healthcare-record probability-cases R5 fixtures/record.json
gnn-healthcare-record probability-cases openEHR version-index.json
gnn-healthcare-record probability-cases OMOP person-projection.json
```

The probability compiler enumerates each versioned catalog element under a
stable ID and creates element-local synthetic witnesses. It resolves local and
cross-canonical content references, inventories schema metadata and emits each
nonfixed choice branch. Prohibited fields and fixed values have deterministic
constraints. Containers use cardinality and delegate their content to child
fields. The witness scope is a field or factor, so a witness for `Reference`
or a child of a sliced profile can be replayed without inventing an entire
valid resource instance.

For an actual FHIR resource or Bundle, the compiler binds each supplied
JSON node and models optional-member absence within each materialized base
object. It emits resolved, ambiguous or unresolved local reference statuses.
Profile and terminology metadata travel beside the cases. An unresolved
instance binding receives a wire-type projection and appears as
`schema_resolution="wire_only"`. A missing primitive value yields a
documentation observation. A primitive extension companion counts toward a
single logical field occurrence.

| Input | Synthetic research likelihood or constraint |
|---|---|
| Boolean and optional occurrence | Beta-Bernoulli |
| Repetition | Gamma-Poisson on count above the minimum, or bounded categorical |
| Choice, reference form and local linkage status | Dirichlet-categorical |
| Signed integer, ordinal value and time of day | Finite ordered categories with declared projections |
| Decimal and temporal endpoints | Gaussian on declared numeric projections |
| Nonnegative quantity | Shifted log-normal observation with a log-scale noise parameter |
| Opaque text and inline attachment content | Gamma-Poisson on Unicode code-point count or decoded byte count |
| Code token and URI form | Dirichlet-categorical on local token and lexical form |
| Fixed and prohibited fields | Deterministic constraints |

The model cases use synthetic parameters and maintain the original record in
the deterministic GNN binding. Observed text length, code token and reference
form have explicit statistical meanings. Full text semantics, clinical
terminology membership and unit harmonization remain separate tasks.
A quantity retains its supplied unit and comparator as context. Temporal
projections retain declared precision and currently use the lower endpoint.
The population and dependencies modeled in a scientific analysis must be
specified before pooling observations. The default cases represent independent
local witnesses, with parent and choice dependencies recorded as selection
conditions. The secondary probability route covers openEHR's supported
JSON views and the OMOP `PERSON` projection.

Use `gnn-healthcare-record probability-cases R5 --constraints` for extra
constraint witnesses. The companion cohort supplies a negative witness for
each prohibited field and each fixed value, positive and negative recursive
pattern witnesses, and inclusive and outside integer boundaries. The pattern
comparison admits extra object properties and ignores list order while
requiring each listed pattern item to match an instance item. The standalone
case compiler still uses base instance binding. Profile slicing and global
FHIRPath validation require explicit downstream conformance checks.

[HL7 ElementDefinition patterns and bounds](https://hl7.org/fhir/R5/elementdefinition-definitions.html#ElementDefinition.pattern_x_)

### Native field-profile execution

The wheel includes the RxInfer 6.1.0 manifest and a synthetic
`field-sample.gnn.md` model under `healthcare_record/native`. Use Julia 1.13 and
instantiate that project before executing. The package CLI compiles
a JSON array of up to 512 case objects to GNN with `compile`, renders GNN
using `render`, and invokes pinned RxInfer using `execute`.

```sh
python3 -m healthcare_record.probabilistic_fields execute MODEL.gnn.md model.jl
```

`execute` returns a JSON result with source, artifact and manifest hashes.
Use `--project` to select an instantiated compatible environment. Each
deterministic witness declares its expected constraint outcome in source.

## Post3 joint model and validation

The standalone modules expose HL7 whole-resource validation, release-matched
profile snapshots, temporal record graphs and the shared JointFactors renderer.
The release includes the validator setup and evidence; that material is not
committed to this repository.
Use a trusted local validation receipt for every input, including NDJSON rows
in source order. Repeat explicit profiles on both commands.

```sh
python3 -m healthcare_record.conformance validate R4 patient.json --cache profile-cache > receipt.json
python3 -m healthcare_record.joint R4 patient.json mapping.json patient-graphs --dataset study-id --receipt receipt.json
python3 -m healthcare_record.joint_factors execute patient-graphs/patient-0.gnn.md patient.jl
```

The `--synthetic` option explicitly labels fictional inputs. The example
joint mapping is not committed to this repository; it defines fictional
state dynamics and measurement error. Its weights are unsuitable for patient
prediction. The clinical compiler expects an ordered, offset-aware series
of windows and one patient identity per subject partition. `--asof` restricts
observation availability as well as effective time. The compiler blocks
ambiguous identities, cross-patient links, invalid periods and incompatible
quantity units. Unmodeled inputs and skipped assertions remain visible in
the occurrence report. A factor context links a resource or component to a
factor. It does not imply that every child attribute enters that likelihood.

The empirical benchmark estimates six ED vital-sign forecasts, independently
of the synthetic latent-state model. Reference ranges and interpretations are
recorded as context, and the compiler avoids counting an interpretation
derived from a measurement as another independent observation.
