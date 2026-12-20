"""Value descriptions from /api/extensions and readings from /api/state."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ExtensionValue:
    module: str
    field: str
    name: str
    kind: str
    unit: str | None
    binary: bool

    @property
    def key(self) -> str:
        return f"extension_{self.module}.{self.field}"

    def enabled(self, data: dict) -> bool:
        return modules(data).get(self.module, {}).get("enabled") is True

    def available(self, data: dict) -> bool:
        module = modules(data).get(self.module, {})
        return self.enabled(data) and module.get("running") is True and (
            not self.binary or self.read(data) is not None
        )

    def read(self, data: dict) -> float | bool | None:
        module = modules(data).get(self.module, {})
        values = module.get("values")
        if not self.enabled(data) or module.get("running") is not True or not isinstance(values, dict):
            return None
        value = values.get(self.field)
        if self.binary:
            return value if isinstance(value, bool) else None
        return value if type(value) in (int, float) else None


def modules(data: dict) -> dict:
    extensions = data.get("extensions")
    if not isinstance(extensions, dict):
        return {}
    return {key: item for key, item in extensions.items() if isinstance(item, dict)}


def parse_extensions(schema: dict) -> dict[str, ExtensionValue]:
    """Ignore malformed entries and never retain the bridge's configuration fields."""
    result = {}
    if not isinstance(schema, dict) or not isinstance(schema.get("extensions"), list):
        return result
    for module in schema["extensions"]:
        if not isinstance(module, dict) or not isinstance(module.get("values"), list):
            continue
        identifier = module.get("id")
        if not isinstance(identifier, str) or not identifier:
            continue
        for item in module["values"]:
            if not isinstance(item, dict) or not isinstance(item.get("is_binary"), bool):
                continue
            field = item.get("key")
            if not isinstance(field, str) or not field:
                continue
            value = ExtensionValue(
                module=identifier,
                field=field,
                name=f"{module.get('name') or identifier} {item.get('label') or field}",
                kind=str(item.get("kind", "generic")),
                unit=(item.get("unit") or None) if isinstance(item.get("unit"), str) else None,
                binary=item["is_binary"],
            )
            result[value.key] = value
    return result
