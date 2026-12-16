"""Instance-scoped URN identity: urn:itsm:<vendor>:<product>:<instance>:<tenant>:<entity>:<external_id>"""
from __future__ import annotations
from urllib.parse import quote, unquote
from .errors import ValidationFailed

PARTS = ("vendor", "product", "instance", "tenant", "entity", "external_id")


def encode_urn(vendor: str, product: str, instance: str, tenant: str, entity: str, external_id: str) -> str:
    vals = [vendor, product, instance, tenant or "-", entity, str(external_id)]
    if any(not v for v in vals):
        raise ValidationFailed("URN components must be non-empty", extra={"components": PARTS})
    return "urn:itsm:" + ":".join(quote(v, safe="") for v in vals)


def parse_urn(urn: str) -> dict[str, str]:
    if not urn.startswith("urn:itsm:"):
        raise ValidationFailed(f"not an itsm URN: {urn!r}")
    rest = urn[len("urn:itsm:"):]
    parts = rest.split(":")
    if len(parts) != 6:
        raise ValidationFailed(f"URN must have 6 components {PARTS}, got {len(parts)}")
    return dict(zip(PARTS, (unquote(p) for p in parts)))
