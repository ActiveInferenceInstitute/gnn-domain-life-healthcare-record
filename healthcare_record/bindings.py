"""Resolve instance paths to FHIR base StructureDefinition elements."""
from dataclasses import dataclass

from .fields import index


@dataclass(frozen=True)
class Binding:
    definition: str
    element: str
    type: str | None = None
    synthetic: bool = False


class BaseBindings:
    def __init__(self, catalog):
        self.definitions = catalog["definitions"]
        self.core = {
            row["type"]: canonical for canonical, row in self.definitions.items()
            if canonical.split("|")[0] == f"http://hl7.org/fhir/StructureDefinition/{row['type']}"
        }
        self.primitives = {
            name for name, canonical in self.core.items()
            if self.definitions[canonical]["kind"] == "primitive-type"
        }

    def from_element(self, canonical, element, property_name):
        fields = self.definitions[canonical]["fields"]
        candidate = f"{element}.{property_name}"
        if candidate in fields:
            types = fields[candidate].get("type", [])
            return Binding(canonical, candidate, types[0]["code"] if len(types) == 1 else None)
        for field_id, field in fields.items():
            if field_id.endswith("[x]") and field_id.startswith(f"{element}."):
                prefix = field_id[:-3]
                for kind in field.get("type", []):
                    type_name = kind["code"]
                    suffix = type_name[:1].upper() + type_name[1:]
                    if candidate == prefix + suffix:
                        return Binding(canonical, field_id, type_name)
        alias = fields[element].get("contentReference")
        if alias and alias.startswith("#") and alias[1:] in fields and alias[1:] != element:
            target = self.definitions[canonical]["fields"][alias[1:]]
            nested = target.get("contentReference")
            if not nested:
                return self.from_element(canonical, alias[1:], property_name)
        return None

    def child(self, parent, binding, property_name):
        resource = parent.get("resourceType")
        if resource in self.core:
            canonical = self.core[resource]
            if property_name == "resourceType":
                return Binding(canonical, resource, synthetic=True)
            binding = Binding(canonical, resource)
        if binding is None:
            return None
        primitive_metadata = property_name.startswith("_")
        name = property_name.removeprefix("_")
        child = self.from_element(binding.definition, binding.element, name)
        if child is None and (canonical := self.core.get(binding.type)):
            child = self.from_element(canonical, binding.type, name)
        if primitive_metadata:
            if child is None or child.type not in self.primitives:
                return None
            return Binding(child.definition, child.element, "Element", synthetic=True)
        return child

    def annotate(self, record):
        bindings = {}
        root = record["resourceType"]
        if root in self.core:
            bindings[()] = Binding(self.core[root], root)
        rows = index(record)
        values = {(): record}
        for row in rows:
            path = tuple(row["path"])
            if path:
                parent = values[path[:-1]]
                key = path[-1]
                values[path] = parent[key]
                binding = bindings.get(path[:-1])
                if isinstance(parent, dict):
                    binding = self.child(parent, binding, key)
                if binding is not None:
                    bindings[path] = binding
            if binding := bindings.get(path):
                row["schema"] = {"definition": binding.definition, "element": binding.element,
                                 "type": binding.type, "json_representation": binding.synthetic}
            else:
                row["schema"] = None
        return rows
