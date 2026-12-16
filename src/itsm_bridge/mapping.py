"""Normalise / denormalise engine (M1).

Field classes per vendor/entity/op: written|read_only|derived|lossy|unsupported.
Loss ledger on every conversion. Owned-field minimal patch; PUT-only vendors get
read-modify-write or loud refusal; ACL-hidden absent != unset; derived priority
is never written (impact/urgency are); rich text never silently flattened.
"""
from __future__ import annotations
import copy
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from .errors import LossyConversion, UnsupportedField, ValidationFailed
from .models import ENTITY_MODELS, RichText
from .urn import encode_urn

CANONICAL_FIELDS = ["title", "description", "status", "priority", "impact", "urgency", "category",
                    "subcategory", "closure_code", "closure_notes", "hold_reason", "external_ref",
                    "change_type", "risk", "planned_start", "planned_end", "implementation_plan",
                    "backout_plan", "test_plan", "workaround", "root_cause", "comments"]


@dataclass
class EntityProfile:
    endpoint: str                      # e.g. /api/now/table/incident ; {id} appended for item
    fields: dict[str, str] = field(default_factory=dict)        # canonical -> vendor
    status_map: dict[str, str] = field(default_factory=dict)    # vendor -> canonical
    priority_map: dict[str, int] = field(default_factory=dict)  # vendor value(str) -> canonical 1-5
    id_field: str = "id"
    number_field: str | None = "number"
    key_field: str | None = None
    update_method: str = "PATCH"       # PATCH|PUT
    derived_fields: set[str] = field(default_factory=set)
    read_only_fields: set[str] = field(default_factory=set)
    rich_format: str = "plain"         # vendor description format
    list_key: str | None = None        # key wrapping list results
    item_key: str | None = None        # key wrapping single result
    create_wrap: str | None = None     # wrap create/update payload under this key
    search_fields: set[str] = field(default_factory=lambda: {"status", "priority", "title", "updated_at"})
    dedupe_field: str | None = None
    approval_endpoint: str | None = None
    comment_endpoint: str | None = None  # template with {id}
    transition_endpoint: str | None = None  # template with {id}; else status update via update_method
    delete_mode: str = "hard"          # soft|hard|purge|none
    supports_delete: bool = True
    person_field_style: str = "id"     # id|email|object

    def vendor_status(self, canonical: str) -> str | None:
        for v, c in self.status_map.items():
            if c == canonical:
                return v
        return None

    def vendor_priority(self, canonical: int) -> str | None:
        for v, c in self.priority_map.items():
            if c == canonical:
                return v
        return str(canonical) if not self.priority_map else None


@dataclass
class VendorProfile:
    key: str
    entities: dict[str, EntityProfile] = field(default_factory=dict)
    pagination: str = "offset"  # offset|page|cursor|none
    page_size_param: str = "limit"
    offset_param: str = "offset"
    auth_header: str = "Authorization"
    notes: str = ""


@dataclass
class LossEntry:
    field: str
    classification: str  # written|read_only|derived|lossy|unsupported|redacted|preserved_extension
    reason: str = ""

    def to_dict(self):
        return {"field": self.field, "classification": self.classification, "reason": self.reason}


def _parse_dt(v):
    if v is None or isinstance(v, datetime):
        return v
    if isinstance(v, (int, float)):
        return datetime.fromtimestamp(v, tz=timezone.utc)
    s = str(v).replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
            try:
                dt = datetime.strptime(str(v), fmt)
                break
            except ValueError:
                continue
        else:
            return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def adf_to_plain(adf: Any) -> str:
    parts: list[str] = []

    def walk(node):
        if isinstance(node, dict):
            if node.get("type") == "text":
                parts.append(node.get("text", ""))
            for c in node.get("content", []) or []:
                walk(c)
            if node.get("type") in ("paragraph", "heading"):
                parts.append("\n")
        elif isinstance(node, list):
            for c in node:
                walk(c)
    walk(adf)
    return "".join(parts).strip()


def plain_to_adf(text: str) -> dict:
    return {"type": "doc", "version": 1,
            "content": [{"type": "paragraph", "content": [{"type": "text", "text": text}]}]}


def normalise(profile: VendorProfile, entity: str, raw_in: dict, *, instance: str = "default",
              tenant: str = "default", vendor: str = "", product: str = "",
              custom_field_map: dict[str, str] | None = None,
              expected_fields: set[str] | None = None):
    """Vendor payload -> (canonical record, loss ledger)."""
    ep = profile.entities.get(entity)
    if ep is None:
        raise UnsupportedField(f"entity {entity} not in profile {profile.key}", entity=entity)
    raw = raw_in.get(ep.item_key, raw_in) if ep.item_key and isinstance(raw_in.get(ep.item_key), dict) else raw_in
    ledger: list[LossEntry] = []
    data: dict[str, Any] = {}
    ext_id = raw.get(ep.id_field)
    data["external_id"] = str(ext_id) if ext_id is not None else None
    if ep.number_field and raw.get(ep.number_field) is not None:
        data["number"] = str(raw[ep.number_field])
    if ep.key_field and raw.get(ep.key_field) is not None:
        data["key"] = str(raw[ep.key_field])
    consumed = {ep.id_field, ep.number_field, ep.key_field}
    rev_custom = {v: k for k, v in (custom_field_map or {}).items()}
    custom: dict[str, Any] = {}
    for canon, vendor_field in ep.fields.items():
        consumed.add(vendor_field)
        if vendor_field not in raw:
            if expected_fields and canon in expected_fields:
                ledger.append(LossEntry(canon, "redacted",
                                        "field absent in vendor payload (ACL-hidden?); absent != unset"))
            continue
        v = raw[vendor_field]
        if v is None:
            continue
        if canon == "status":
            data["vendor_status"] = str(v)
            data["status"] = ep.status_map.get(str(v), str(v))
            if str(v) not in ep.status_map and ep.status_map:
                ledger.append(LossEntry("status", "lossy", f"unmapped vendor status {v!r} kept verbatim"))
        elif canon == "priority":
            data["priority"] = ep.priority_map.get(str(v), int(v) if str(v).isdigit() else None)
            if canon in ep.derived_fields:
                ledger.append(LossEntry("priority", "derived", "vendor derives priority; read-only here"))
        elif canon in ("impact", "urgency"):
            data[canon] = int(v) if str(v).isdigit() else v
        elif canon == "description":
            if isinstance(v, dict) and ep.rich_format == "adf":
                data["description"] = {"format": "adf", "body": v}
            else:
                data["description"] = {"format": ep.rich_format, "body": str(v)}
        elif canon in ("opened_at", "updated_at", "resolved_at", "closed_at", "due_at",
                       "planned_start", "planned_end", "decided_at"):
            data[canon] = _parse_dt(v)
        elif canon in ("requester", "assignee", "approver"):
            if isinstance(v, dict):
                data[canon] = {"account_id": v.get("accountId"), "sys_id": v.get("value") or v.get("sys_id"),
                               "email": v.get("emailAddress") or v.get("email"),
                               "username": v.get("name") or v.get("username"),
                               "display": v.get("displayName") or v.get("display_value") or v.get("display")}
            elif "@" in str(v):
                data[canon] = {"email": str(v)}
            else:
                data[canon] = {"sys_id": str(v)}
        elif canon == "assignment_group":
            data[canon] = {"name": str(v.get("display_value") or v.get("name") or v)} if isinstance(v, dict) \
                else {"name": str(v)}
        else:
            data[canon] = v
    extensions = {}
    for k, v in raw.items():
        if k in consumed or v is None:
            continue
        if k in rev_custom:
            custom[rev_custom[k]] = v
        else:
            extensions[k] = v
    if extensions:
        ledger.append(LossEntry("*", "preserved_extension",
                                f"{len(extensions)} unmapped vendor fields preserved in extensions, never auto-writable"))
    data["custom_fields"] = custom
    data["extensions"] = extensions
    data["raw"] = copy.deepcopy(raw)
    model = ENTITY_MODELS[entity]
    # drop keys the model does not know into extensions (extra=allow keeps them, but be explicit)
    rec = model(**{k: v for k, v in data.items() if v is not None})
    rec.source.vendor, rec.source.product = vendor or profile.key, product or profile.key
    rec.source.instance, rec.source.tenant = instance, tenant
    if rec.external_id:
        rec.urn = encode_urn(vendor or profile.key, product or profile.key, instance, tenant, entity, rec.external_id)
    return rec, ledger


def denormalise(profile: VendorProfile, entity: str, record, *, owned_fields: set[str] | None = None,
                existing_raw: dict | None = None, existing_canonical=None,
                custom_field_map: dict[str, str] | None = None, allow_lossy: bool = False,
                for_create: bool = False):
    """Canonical record -> (vendor payload, loss ledger). Minimal patch only.

    PUT vendors: existing_raw is required (read-modify-write) unless for_create;
    the returned payload merges the patch over existing_raw so omitted human
    fields are never nulled. Fields absent from existing_raw (ACL-hidden) are
    refused. Derived/read-only fields are ledgered, never written.
    """
    ep = profile.entities.get(entity)
    if ep is None:
        raise UnsupportedField(f"entity {entity} not in profile {profile.key}", entity=entity)
    data = record.model_dump(mode="json") if hasattr(record, "model_dump") else dict(record)
    ledger: list[LossEntry] = []
    patch: dict[str, Any] = {}
    owned = owned_fields if owned_fields is not None else set(ep.fields) | {"custom_fields"}
    for canon, vendor_field in ep.fields.items():
        if canon not in owned:
            continue
        v = data.get(canon)
        if v is None:
            continue
        if existing_canonical is not None and not for_create:
            prev = existing_canonical.model_dump(mode="json").get(canon) \
                if hasattr(existing_canonical, "model_dump") else existing_canonical.get(canon)
            if prev == v:
                continue  # minimal diff: unchanged owned field not sent
        if canon in ep.derived_fields:
            ledger.append(LossEntry(canon, "derived", "vendor derives this field; not written"))
            continue
        if canon in ep.read_only_fields:
            ledger.append(LossEntry(canon, "read_only", "read-only on vendor; not written"))
            continue
        if existing_raw is not None and vendor_field not in existing_raw and not for_create:
            raise UnsupportedField(
                f"field {canon} ({vendor_field}) was not readable on existing record "
                "(ACL-hidden?); refusing to write a field we could not read", field=canon, entity=entity)
        if canon == "status":
            vs = ep.vendor_status(str(v))
            if vs is None and ep.status_map:
                raise UnsupportedField(f"canonical status {v!r} has no vendor mapping for {profile.key}",
                                       field="status", entity=entity)
            patch[vendor_field] = vs if vs is not None else v
        elif canon == "priority":
            vp = ep.vendor_priority(int(v))
            if vp is None:
                ledger.append(LossEntry("priority", "lossy",
                                        f"priority {v} not representable in vendor scale; not coerced"))
                if not allow_lossy:
                    raise LossyConversion("priority not representable in vendor scale; refusing silent coercion",
                                          field="priority", entity=entity)
                continue
            patch[vendor_field] = int(vp) if vp.isdigit() else vp
        elif canon == "description":
            rt = v if isinstance(v, dict) else {"format": "plain", "body": str(v)}
            fmt, body = rt.get("format", "plain"), rt.get("body", "")
            if fmt == ep.rich_format:
                patch[vendor_field] = body
            elif fmt == "plain" and ep.rich_format == "adf":
                patch[vendor_field] = plain_to_adf(str(body))
            elif fmt == "adf" and ep.rich_format in ("plain", "markdown"):
                if not allow_lossy:
                    raise LossyConversion("ADF -> plain would flatten formatting; pass allow_lossy to accept",
                                          field="description", entity=entity)
                ledger.append(LossEntry("description", "lossy", "ADF flattened to plain (allow_lossy)"))
                patch[vendor_field] = adf_to_plain(body)
            elif fmt in ("html", "markdown") and ep.rich_format == "plain":
                if not allow_lossy:
                    raise LossyConversion(f"{fmt} -> plain would lose formatting; pass allow_lossy",
                                          field="description", entity=entity)
                ledger.append(LossEntry("description", "lossy", f"{fmt} sent as plain (allow_lossy)"))
                patch[vendor_field] = str(body)
            else:
                patch[vendor_field] = body
                ledger.append(LossEntry("description", "lossy", f"{fmt} -> {ep.rich_format} unconverted"))
        elif canon in ("requester", "assignee", "approver"):
            person = v if isinstance(v, dict) else {}
            key = person.get("account_id") or person.get("sys_id") or person.get("email") or person.get("username")
            if not key:
                raise ValidationFailed(f"{canon} has no resolvable key; refusing to guess", field=canon)
            patch[vendor_field] = {"accountId": key} if ep.person_field_style == "object" else key
        elif canon == "assignment_group":
            patch[vendor_field] = v.get("external_id") or v.get("name") if isinstance(v, dict) else v
        else:
            patch[vendor_field] = v
        ledger.append(LossEntry(canon, "written"))
    # custom fields via typed map; unmapped custom fields are loud, not dropped
    for name, val in (data.get("custom_fields") or {}).items():
        vendor_field = (custom_field_map or {}).get(name)
        if not vendor_field:
            raise UnsupportedField(f"custom field {name!r} has no vendor mapping in instance config",
                                   field=f"custom_fields.{name}", entity=entity)
        patch[vendor_field] = val
        ledger.append(LossEntry(f"custom_fields.{name}", "written"))
    if ep.update_method == "PUT" and not for_create:
        if existing_raw is None:
            raise ValidationFailed(
                f"{profile.key} uses PUT updates: existing record required for read-modify-write; "
                "refusing blind PUT that could null omitted human fields", entity=entity)
        merged = {k: v for k, v in existing_raw.items()}
        merged.update(patch)
        return merged, ledger
    return patch, ledger
