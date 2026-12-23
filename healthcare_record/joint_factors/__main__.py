import json, argparse
from pathlib import Path
from . import execute, write_document, render_document, unique

p = argparse.ArgumentParser(description="Compile, render or execute JointFactors GNN")
p.add_argument("operation", choices=["compile", "render", "execute"])
p.add_argument("source", type=Path)
p.add_argument("output", type=Path)
p.add_argument("--project", type=Path)
p.add_argument("--inputs", type=Path)
args = p.parse_args()
raw = args.source.read_bytes()
if args.operation == "compile":
    args.output.write_text(write_document(json.loads(raw, object_pairs_hook=unique)))
elif args.operation == "render":
    args.output.write_bytes(render_document(raw))
else:
    print(
        json.dumps(
            execute(raw, args.output, args.project, args.inputs), allow_nan=False
        )
    )
