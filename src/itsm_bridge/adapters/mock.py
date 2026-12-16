"""Mock in-memory adapter: full canonical behaviour for tests/demos."""
from __future__ import annotations
import itertools
import os
from ..config import InstanceConfig
from ..errors import DeleteNotAllowed, NotFound, WriteNotAllowed
from ..lifecycle import validate_transition
from ..models import ENTITY_MODELS
from ..urn import encode_urn
from .base import Result


class MockAdapter:
    vendor_key = "mock"
    profile = None

    def __init__(self, config: InstanceConfig | None = None, **_kw):
        self.config = config or InstanceConfig(id="mock", vendor_key="mock", allow_write=True,
                                               allow_delete=True, dns_check=False)
        self.store: dict[str, dict[str, object]] = {}
        self._seq = itertools.count(1)
        self.comments: dict[str, list] = {}

    def _gate(self, dry_run=False):
        if os.environ.get("ITSM_BRIDGE_KILL_SWITCH") == "1" and not dry_run:
            raise WriteNotAllowed("kill switch blocks writes")
        if not dry_run and not self.config.allow_write:
            raise WriteNotAllowed("mock instance read-only")

    def health(self):
        return {"instance": self.config.id, "vendor_key": "mock", "verification_state": "docs_synthetic",
                "production_auth": False, "allow_write": self.config.allow_write}

    def discover(self):
        return {"instance": self.config.id, "entities": sorted(ENTITY_MODELS),
                "verification_state": "docs_synthetic", "production_auth": False}

    def create(self, entity, record, *, dry_run=False, allow_lossy=False):
        self._gate(dry_run)
        if record.external_ref:
            for existing in self.store.get(entity, {}).values():
                if existing.external_ref == record.external_ref:
                    return Result(record=existing, meta={"deduped": True,
                                                         "idempotency": "at_least_once+dedupe_on_read"})
        rec = record.model_copy(deep=True)
        if not rec.external_id:
            rec.external_id = str(next(self._seq))
        if not rec.number:
            prefix = {"incident": "INC", "change": "CHG", "problem": "PRB"}.get(entity, "TKT")
            rec.number = f"{prefix}{int(rec.external_id):07d}" if rec.external_id.isdigit() else rec.external_id
        rec.status = rec.status or "new"
        rec.urn = encode_urn("itsm-bridge", "mock", self.config.id, self.config.tenant, entity, rec.external_id)
        rec.source.vendor, rec.source.product = "itsm-bridge", "mock"
        rec.source.instance, rec.source.tenant = self.config.id, self.config.tenant
        if dry_run:
            return Result(dry_run=True, method="POST", url="mock://", payload=rec.model_dump(mode="json"))
        self.store.setdefault(entity, {})[rec.external_id] = rec
        return Result(record=rec)

    def get(self, entity, external_id):
        rec = self.store.get(entity, {}).get(str(external_id))
        if not rec:
            raise NotFound(f"{entity} {external_id} not found")
        return Result(record=rec)

    def list(self, entity, *, limit=50, offset=0, filters=None):
        recs = list(self.store.get(entity, {}).values())
        for f in filters or []:
            if f.get("op", "eq") != "eq":
                from ..errors import UnsupportedOperation
                raise UnsupportedOperation(f"mock search op {f.get('op')} unsupported")
            recs = [r for r in recs if str(getattr(r, f["field"], "")) == str(f.get("value"))]
        return Result(records=recs[offset:offset + limit], meta={"count": len(recs)})

    def search(self, entity, filters, *, limit=50):
        return self.list(entity, limit=limit, filters=filters)

    def update(self, entity, external_id, record, *, dry_run=False, owned_fields=None, **_kw):
        self._gate(dry_run)
        existing = self.get(entity, external_id).record
        data = record.model_dump(mode="json")
        for k, v in data.items():
            if v is not None and (owned_fields is None or k in owned_fields):
                setattr(existing, k, getattr(record, k))
        if dry_run:
            return Result(dry_run=True, method="PATCH", url="mock://", payload=data)
        return Result(record=existing)

    def delete(self, entity, external_id, *, dry_run=False):
        self._gate(dry_run)
        if not dry_run and not self.config.allow_delete:
            raise DeleteNotAllowed("mock allow_delete=false")
        if dry_run:
            return Result(dry_run=True, method="DELETE", url="mock://",
                          meta={"delete_mode": "hard", "cascade_warning": "mock"})
        self.get(entity, external_id)
        del self.store[entity][str(external_id)]
        return Result(meta={"deleted": str(external_id), "delete_mode": "hard"})

    def transition(self, entity, external_id, target_status, record=None, *, dry_run=False):
        self._gate(dry_run)
        existing = self.get(entity, external_id).record
        merged = existing.model_dump(mode="json")
        if record is not None:
            merged.update({k: v for k, v in record.model_dump(mode="json").items() if v is not None})
        validate_transition(entity, existing.status, target_status, merged)
        if dry_run:
            return Result(dry_run=True, method="POST", url="mock://", payload={"status": target_status})
        for k, v in merged.items():
            if k in ("source", "raw", "extensions", "urn", "schema_version"):
                continue
            if hasattr(existing, k) and v is not None:
                try:
                    setattr(existing, k, v)
                except Exception:
                    pass
        existing.status = target_status
        return Result(record=existing)

    def add_comment(self, entity, external_id, body, *, visibility="internal", dry_run=False):
        self._gate(dry_run)
        self.get(entity, external_id)
        entry = {"body": body, "visibility": visibility}
        if dry_run:
            return Result(dry_run=True, method="POST", url="mock://", payload=entry)
        self.comments.setdefault(f"{entity}:{external_id}", []).append(entry)
        return Result(payload=entry)

    def list_approvals(self, entity, external_id):
        return self.list("approval")

    def decide_approval(self, entity, external_id, approval_id, decision, *, comments=None, dry_run=False):
        self._gate(dry_run)
        current = self.get("approval", approval_id).record
        if current.status in ("approved", "rejected"):
            if current.status == decision:
                return Result(record=current, meta={"already_decided": True, "idempotent": True})
            from ..errors import Conflict
            raise Conflict(f"approval already {current.status}")
        return self.transition("approval", approval_id, decision,
                               ENTITY_MODELS["approval"](comments=comments), dry_run=dry_run)
