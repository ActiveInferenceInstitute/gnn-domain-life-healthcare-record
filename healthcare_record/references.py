"""Local audit of supplied FHIR Reference strings."""
from collections import defaultdict

from .fields import pointer


def audit(record, bound_rows):
    targets = defaultdict(list)
    contexts = {(): record}
    if "id" in record:
        targets[f"{record['resourceType']}/{record['id']}"].append(())
    if record["resourceType"] == "Bundle":
        for position, entry in enumerate(record.get("entry", [])):
            resource = entry.get("resource")
            if not isinstance(resource, dict):
                continue
            path = ("entry", position, "resource")
            contexts[path] = resource
            aliases = {entry.get("fullUrl")}
            if "id" in resource:
                aliases.add(f"{resource['resourceType']}/{resource['id']}")
            for alias in aliases - {None}:
                targets[alias].append(path)
                version = resource.get("meta", {}).get("versionId")
                if version:
                    targets[f"{alias}/_history/{version}"].append(path)
    context_paths = sorted(contexts, key=len, reverse=True)
    reports = []
    for row in bound_rows:
        schema = row.get("schema")
        path = tuple(row["path"])
        reference = row.get("value")
        if (schema is None or schema["element"] != "Reference.reference"
                or row["kind"] != "scalar" or not isinstance(reference, str)):
            continue
        if reference.startswith("#"):
            parent = next(root for root in context_paths if path[:len(root)] == root)
            if reference == "#" and path[len(parent):len(parent)+1] == ("contained",):
                matches = [parent]
            else:
                matches = [(*parent, "contained", position)
                           for position, value in enumerate(contexts[parent].get("contained", []))
                           if value.get("id") == reference[1:] and len(reference) > 1]
        else:
            matches = targets.get(reference, [])
        status = "unresolved" if not matches else "ambiguous" if len(matches) > 1 else "resolved"
        reports.append({"pointer": row["pointer"], "reference": reference, "status": status,
                        "targets": [pointer(match) for match in matches]})
    return reports
