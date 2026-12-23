import argparse
from pathlib import Path
from zipfile import BadZipFile

from .bindings import BaseBindings
from .bridge import attach, extract
from .catalog import RELEASES, compile_catalog, read_catalog
from .field_compiler import compile_fields, verify_fields
from .probability import catalog_cases, case_summary, constraint_cases, record_cases, secondary_cases
from .fields import dump, load, read_record, restore
from .references import audit
from .study import filter_observations


def read(path):
    return load(path.read_text(encoding="utf-8"))


def main(argv=None):
    parser = argparse.ArgumentParser(description="Offline GNN healthcare-record tools")
    commands = parser.add_subparsers(dest="command", required=True)
    inventory = commands.add_parser("catalog", help="read or compile a FHIR field catalog")
    inventory.add_argument("release", choices=RELEASES)
    inventory.add_argument("--archive", type=Path)
    inventory.add_argument("--profile", type=Path, action="append", default=[])
    encode = commands.add_parser("index", help="index every field and bind known base elements")
    encode.add_argument("release", choices=RELEASES)
    encode.add_argument("record", type=Path)
    references = commands.add_parser("references", help="audit supplied local Reference targets")
    references.add_argument("release", choices=RELEASES)
    references.add_argument("record", type=Path)
    decode = commands.add_parser("restore", help="reconstruct the indexed FHIR JSON")
    decode.add_argument("index", type=Path)
    send = commands.add_parser("extract", help="extract explicitly mapped synthetic observations")
    send.add_argument("record", type=Path)
    send.add_argument("mapping", type=Path)
    receive = commands.add_parser("attach", help="produce a derived view linked to source evidence")
    receive.add_argument("packet", type=Path)
    receive.add_argument("record", type=Path)
    study = commands.add_parser("study", help="run the longitudinal model")
    study.add_argument("sequence", type=Path)
    compiler = commands.add_parser("compile-fields", help="compile deterministic GNN and Julia")
    compiler.add_argument("release", choices=RELEASES)
    compiler.add_argument("record", type=Path)
    compiler.add_argument("output", type=Path)
    verifier = commands.add_parser("verify-fields", help="execute Julia and check every binding")
    verifier.add_argument("output", type=Path)
    probability = commands.add_parser(
        "probability-cases", help="emit typed synthetic probability cases as NDJSON"
    )
    probability.add_argument("source", choices=(*RELEASES, "openEHR", "OMOP"))
    probability.add_argument("instance", nargs="?", type=Path)
    probability.add_argument("--catalog", type=Path, help="compiled FHIR catalog JSON")
    probability.add_argument("--summary", action="store_true")
    probability.add_argument("--constraints", action="store_true", help="emit additional schema constraint witnesses")
    args = parser.parse_args(argv)
    try:
        if args.command == "probability-cases":
            if args.constraints and (args.source not in RELEASES or args.instance):
                parser.error("--constraints requires a FHIR release with no instance")
            if args.source in RELEASES:
                catalog = read(args.catalog) if args.catalog else None
                if args.instance:
                    cases = list(record_cases(args.source, read_record(args.instance), catalog))
                else:
                    cases = (constraint_cases if args.constraints else catalog_cases)(args.source, catalog)
            else:
                if args.catalog or not args.instance:
                    parser.error("Secondary adapters require an instance view and no FHIR catalog")
                cases = list(secondary_cases(args.source, read(args.instance)))
            if not args.summary:
                for case in cases:
                    print(dump(case))
                return
            result = case_summary(cases)
        elif args.command == "compile-fields":
            result = compile_fields(args.release, args.record, args.output)
        elif args.command == "verify-fields":
            result = verify_fields(args.output)
        elif args.command == "catalog":
            if args.profile and not args.archive:
                parser.error("--profile requires --archive")
            result = (compile_catalog(args.archive, args.release, args.profile) if args.archive
                      else read_catalog(args.release))
        elif args.command == "index":
            result = BaseBindings(read_catalog(args.release)).annotate(read_record(args.record))
        elif args.command == "references":
            record = read_record(args.record)
            result = audit(record, BaseBindings(read_catalog(args.release)).annotate(record))
        elif args.command == "restore":
            result = restore(read(args.index))
        elif args.command == "extract":
            result = extract(read_record(args.record), read(args.mapping))
        elif args.command == "attach":
            result = attach(read(args.packet), read_record(args.record))
        elif args.command == "study":
            result = filter_observations(read(args.sequence))
        print(dump(result))
    except (BadZipFile, KeyError, TypeError, ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
