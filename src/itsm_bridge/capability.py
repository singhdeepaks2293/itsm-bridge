"""Capability model + evidence-generated matrix. Registration != implementation
!= verification != production authorization, per vendor/product/entity/op."""
from __future__ import annotations
from .registry import REGISTRY

OPS = ["list", "get", "create", "update", "delete", "transition", "comment", "attachment",
       "link", "approval", "search", "discover", "sync"]


def capability_for(entry, profile=None) -> dict:
    entities = sorted(profile.entities) if profile else []
    ops: dict[str, dict] = {}
    for entity in entities:
        ep = profile.entities[entity]
        ops[entity] = {
            "list": True, "get": True, "create": True, "update": True,
            "delete": bool(ep.supports_delete), "delete_mode": ep.delete_mode,
            "transition": True, "comment": bool(ep.comment_endpoint),
            "attachment": False, "link": False,
            "approval": bool(ep.approval_endpoint) or entity == "approval",
            "search_fields": sorted(ep.search_fields),
            "update_method": ep.update_method,
            "derived_fields": sorted(ep.derived_fields),
        }
    return {"key": entry.key, "vendor": entry.vendor, "product": entry.product,
            "category": entry.category, "api_surface": entry.api_surface, "docs": entry.docs,
            "registered": True, "implementation_state": entry.implementation_state,
            "verification_state": entry.verification_state,
            "production_auth": entry.production_auth,
            "entities": entities, "operations": ops}


def build_matrix(profiles: dict, evidence: dict | None = None) -> list[dict]:
    """Matrix rows generated from registry + profiles + test evidence, never hand-maintained.
    evidence: {vendor_key: {entity: {op: 'pass'|'fail'}}} from contract test runs."""
    evidence = evidence or {}
    rows = []
    for entry in REGISTRY:
        cap = capability_for(entry, profiles.get(entry.key))
        cap["evidence"] = evidence.get(entry.key, {})
        rows.append(cap)
    return rows


def matrix_markdown(rows: list[dict]) -> str:
    lines = ["| Vendor | Product | Category | API | Implementation | Verification | Prod auth | Entities |",
             "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r['vendor']} | {r['product']} | {r['category']} | {r['api_surface']} | "
                     f"{r['implementation_state']} | {r['verification_state']} | "
                     f"{'yes' if r['production_auth'] else 'no'} | {len(r['entities'])} |")
    return "\n".join(lines)
