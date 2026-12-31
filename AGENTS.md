# gnn-domain-life-healthcare-record

Use `main` for integration. Open a focused branch for changes and run `sh run.sh check` on
Python 3.14 and 3.15; it needs only the standard library. Set `PYTHON` to choose the interpreter.
Tests that need Julia are skipped when it is not on `PATH`, so say so when you report a result.
`sh run.sh quick` runs the longitudinal study on `fixtures/sequence.json`.

Keep every fixture synthetic and commit no patient records. The bundled FHIR catalogs and the
compiled `models/record.complete.*`, `models/record.schema.*` and `models/coverage-*.json` files
are generated, so do not edit them by hand. Keep the attributions in `NOTICE` intact. `gnn-life`
carries a copy of this package under `work/gnn-domain-life-healthcare-record/`, so name any change
that has to be made in both. Read [`README.md`](README.md) for the commands and
[`docs/secondary-formats.md`](docs/secondary-formats.md) for the openEHR and OMOP adapters.
