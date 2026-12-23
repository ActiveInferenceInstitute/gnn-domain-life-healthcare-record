# openEHR and OMOP interoperability

Run these commands from the healthcare-record repository. Inputs may contain
sensitive information. The examples and tests use invented data.

```sh
python3 -m healthcare_record.secondary openehr-index composition.json > indexed.json
python3 -m healthcare_record.secondary openehr-restore indexed.json
python3 -m healthcare_record.secondary omop-person patient.json --person-id 1 --mapping gender-map.json
```

The openEHR adapter indexes supported typed JSON roots from the
[RM 1.1.0 EHR model](https://specifications.openehr.org/releases/RM/Release-1.1.0/ehr.html).
It preserves every path and numeric lexeme supplied in the input, including
version and audit fields. The caller supplies a complete export for any history
it wishes to index. Archetype and template validation require a separate
implementation. The typed-root check does not establish RM conformance.

The [OMOP CDM 5.4 PERSON](https://ohdsi.github.io/CommonDataModel/cdm54.html#PERSON)
projection derives birth fields, uses the supplied positive integer person ID,
and resolves administrative gender through an explicit mapping object
`{"gender_concepts": {}}`. Supply reviewable concept IDs from the target
vocabulary release. Unknown gender, race and ethnicity use concept ID zero.
The output lists every unmapped non-root path. The adapter rejects missing
birth years and emits a JSON view of a single table, suitable for testing
a larger ETL contract.
