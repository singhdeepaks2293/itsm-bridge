"""Class-based adapter engine: real httpx client, auth, pagination, 429 backoff,
read-only default, allow_write/allow_delete gates, dry_run exact payload,
at-least-once idempotency with dedupe check, capability-gated search DSL.
"""
from __future__ import annotations
import base64
import os
import time
from dataclasses import dataclass, field
from typing import Any
import httpx
from ..config import InstanceConfig
from ..errors import (DeleteNotAllowed, NotFound, UnsupportedOperation, VendorError,
                      WriteNotAllowed, redact)
from ..lifecycle import validate_transition
from ..mapping import VendorProfile, denormalise, normalise
from ..models import ENTITY_MODELS
from ..registry import REGISTRY_BY_KEY

SEARCH_OPS = {"eq", "ne", "contains", "prefix", "range", "in", "null", "time"}


@dataclass
class Result:
    record: Any = None
    records: list = field(default_factory=list)
    loss_ledger: list = field(default_factory=list)
    dry_run: bool = False
    method: str | None = None
    url: str | None = None
    payload: Any = None
    meta: dict = field(default_factory=dict)

    def to_dict(self):
        def dump(r):
            return r.model_dump(mode="json") if hasattr(r, "model_dump") else r
        return {"record": dump(self.record) if self.record is not None else None,
                "records": [dump(r) for r in self.records],
                "loss_ledger": [e.to_dict() if hasattr(e, "to_dict") else e for e in self.loss_ledger],
                "dry_run": self.dry_run, "method": self.method, "url": self.url,
                "payload": self.payload, "meta": self.meta}


class BaseAdapter:
    profile: VendorProfile | None = None
    vendor_key = "base"

    def __init__(self, config: InstanceConfig, transport: httpx.BaseTransport | None = None,
                 sleep=time.sleep):
        self.config = config.validate()
        self.transport = transport
        self.sleep = sleep
        self._token: str | None = None
        self._token_expiry = 0.0
        self._session: str | None = None
        entry = REGISTRY_BY_KEY.get(config.vendor_key)
        self.entry = entry
        if entry and entry.implementation_state == "registry_only":
            raise UnsupportedOperation(
                f"{entry.vendor} {entry.product} is registry-only ({entry.api_surface}); no adapter",
                vendor=config.vendor_key)

    # ---------- gates ----------
    def _gate_write(self, dry_run: bool):
        if os.environ.get("ITSM_BRIDGE_KILL_SWITCH") == "1" and not dry_run:
            raise WriteNotAllowed("kill switch ITSM_BRIDGE_KILL_SWITCH=1 blocks all writes")
        if not dry_run and not self.config.allow_write:
            raise WriteNotAllowed(
                f"instance {self.config.id} is read-only (allow_write=false); "
                "use dry_run=true to preview exact payload", vendor=self.vendor_key)

    def _gate_delete(self, dry_run: bool):
        self._gate_write(dry_run)
        if not dry_run and not self.config.allow_delete:
            raise DeleteNotAllowed(
                f"instance {self.config.id} allow_delete=false (separate from allow_write)",
                vendor=self.vendor_key)

    # ---------- HTTP ----------
    def _auth_headers(self) -> dict[str, str]:
        cfg, secret = self.config, self.config.secret()
        h = {"Accept": "application/json", "Content-Type": "application/json"}
        if cfg.auth_type == "none" or not secret:
            return h
        if cfg.auth_type == "api_key":
            # vendor-specific header names come from profile notes/config options
            header = cfg.options.get("api_key_header", "Authorization")
            prefix = cfg.options.get("api_key_prefix", "Bearer ")
            h[header] = f"{prefix}{secret}" if header == "Authorization" else secret
        elif cfg.auth_type == "bearer":
            h["Authorization"] = f"Bearer {secret}"
        elif cfg.auth_type == "basic":
            user = cfg.resolved_username() or ""
            h["Authorization"] = "Basic " + base64.b64encode(f"{user}:{secret}".encode()).decode()
        elif cfg.auth_type == "session":
            if self._session:
                h[cfg.options.get("session_header", "Session-Token")] = self._session
        elif cfg.auth_type == "client_credentials":
            h["Authorization"] = f"Bearer {self._client_credentials_token()}"
        return h

    def _client_credentials_token(self) -> str:
        if self._token and time.time() < self._token_expiry - 30:
            return self._token
        cfg = self.config
        if not cfg.token_url:
            raise VendorError("client_credentials requires token_url in instance config", vendor=self.vendor_key)
        client_id = os.environ.get(cfg.client_id_env) if cfg.client_id_env else cfg.resolved_username()
        with httpx.Client(transport=self.transport, timeout=cfg.timeout_seconds,
                          follow_redirects=False, trust_env=cfg.trust_env) as client:
            resp = client.post(cfg.token_url, data={"grant_type": "client_credentials",
                                                    "client_id": client_id or "",
                                                    "client_secret": cfg.secret() or ""})
        if resp.status_code >= 400:
            raise VendorError(f"token endpoint returned {resp.status_code}: "
                              f"{redact(resp.text, [cfg.secret() or ''])}", vendor=self.vendor_key)
        data = resp.json()
        self._token = data["access_token"]
        self._token_expiry = time.time() + int(data.get("expires_in", 3600))
        return self._token

    def _request(self, method: str, path: str, *, params: dict | None = None,
                 json_body: Any = None) -> Any:
        url = path if path.startswith("http") else self.config.base_url.rstrip("/") + path
        # origin pinning: never follow to another host, never send credentials cross-origin
        if not url.startswith(self.config.base_url.rstrip("/")):
            raise VendorError(f"refusing cross-origin request to {url}", vendor=self.vendor_key)
        secrets = [self.config.secret() or ""]
        attempt = 0
        while True:
            attempt += 1
            try:
                with httpx.Client(transport=self.transport, timeout=self.config.timeout_seconds,
                                  follow_redirects=False, trust_env=self.config.trust_env) as client:
                    resp = client.request(method, url, params=params, json=json_body,
                                          headers=self._auth_headers())
            except httpx.TimeoutException:
                if method == "GET" and attempt <= self.config.max_retries:
                    continue
                raise
            if resp.status_code == 429 and method == "GET" and attempt <= self.config.max_retries:
                wait = min(float(resp.headers.get("Retry-After", 1) or 1), 30.0)
                self.sleep(wait)
                continue
            if resp.status_code in (301, 302, 303, 307, 308):
                raise VendorError(f"vendor redirected ({resp.status_code}); redirects not followed "
                                  "(credential stripping / SSRF policy)", vendor=self.vendor_key)
            if resp.status_code == 404:
                raise NotFound(f"{method} {path} -> 404", vendor=self.vendor_key)
            if resp.status_code >= 400:
                raise VendorError(f"{method} {path} -> {resp.status_code}: {redact(resp.text, secrets)}",
                                  vendor=self.vendor_key, retryable=resp.status_code >= 500,
                                  extra={"vendor_status": resp.status_code})
            if resp.status_code == 204 or not resp.content:
                return {}
            try:
                return resp.json()
            except ValueError:
                return {"raw_text": redact(resp.text, secrets, limit=2000)}

    # ---------- profile helpers ----------
    def _ep(self, entity: str):
        if not self.profile or entity not in self.profile.entities:
            raise UnsupportedOperation(f"{self.vendor_key} profile has no entity {entity!r}",
                                       vendor=self.vendor_key, entity=entity)
        return self.profile.entities[entity]

    def _path(self, template: str, **kw) -> str:
        path = template
        for k, v in kw.items():
            path = path.replace("{" + k + "}", str(v))
        path = path.replace("{tenant}", self.config.tenant)
        return path

    def _normalise(self, entity, raw):
        return normalise(self.profile, entity, raw, instance=self.config.id, tenant=self.config.tenant,
                         vendor=self.entry.vendor if self.entry else self.vendor_key,
                         product=self.entry.product if self.entry else self.vendor_key,
                         custom_field_map=self.config.custom_field_map)

    def _extract_list(self, entity, data) -> list[dict]:
        ep = self._ep(entity)
        if isinstance(data, list):
            return data
        if ep.list_key and isinstance(data.get(ep.list_key), list):
            return data[ep.list_key]
        for k in ("values", "result", "items", "records", "data", "entries", "member", "content"):
            if isinstance(data.get(k), list):
                return data[k]
        return [data] if data else []

    def _create_payload_extra(self, entity, record, payload):
        return payload

    # ---------- operations ----------
    def health(self) -> dict:
        return {"instance": self.config.id, "vendor_key": self.vendor_key,
                "verification_state": self.entry.verification_state if self.entry else "docs_synthetic",
                "production_auth": False, "allow_write": self.config.allow_write}

    def discover(self) -> dict:
        from ..capability import capability_for
        from ..lifecycle import LIFECYCLES
        cap = capability_for(self.entry, self.profile) if self.entry else {}
        return {"instance": self.config.id, "capability": cap,
                "lifecycles": {e: LIFECYCLES[e] for e in cap.get("entities", []) if e in LIFECYCLES},
                "dedupe_field": self.config.dedupe_field or
                (self.profile.entities.get("incident").dedupe_field if self.profile and "incident" in self.profile.entities else None),
                "notes": self.profile.notes if self.profile else ""}

    def list(self, entity: str, *, limit: int = 50, offset: int = 0, filters: list[dict] | None = None) -> Result:
        ep = self._ep(entity)
        params = self._search_params(entity, filters or [])
        limit = max(1, min(limit, 500))
        if self.profile.pagination == "page":
            params.update({"page": offset // limit + 1, "per_page": limit})
        elif self.profile.pagination == "start_limit":
            params.update({"start": offset, "limit": limit})
        else:
            params.update({self.profile.page_size_param: limit, self.profile.offset_param: offset})
        data = self._request("GET", self._path(ep.endpoint), params=params)
        records, ledger = [], []
        for raw in self._extract_list(entity, data)[:limit]:
            rec, led = self._normalise(entity, raw)
            records.append(rec)
            ledger.extend(led)
        return Result(records=records, loss_ledger=ledger,
                      meta={"count": len(records), "limit": limit, "offset": offset,
                            "pagination": self.profile.pagination})

    def get(self, entity: str, external_id: str) -> Result:
        ep = self._ep(entity)
        data = self._request("GET", f"{self._path(ep.endpoint)}/{external_id}")
        raw = data.get(ep.item_key, data) if ep.item_key and isinstance(data, dict) else data
        rec, ledger = self._normalise(entity, raw)
        return Result(record=rec, loss_ledger=ledger)

    def create(self, entity: str, record, *, dry_run: bool = False, allow_lossy: bool = False) -> Result:
        self._gate_write(dry_run)
        ep = self._ep(entity)
        # idempotency: at-least-once + dedupe-on-read via provisioned dedupe field
        dedupe_field = self.config.dedupe_field or ep.dedupe_field
        external_ref = record.external_ref if hasattr(record, "external_ref") else None
        if external_ref and dedupe_field and not dry_run:
            try:
                found = self.list(entity, limit=5, filters=[{"field": "external_ref", "op": "eq",
                                                             "value": external_ref}])
                if found.records:
                    return Result(record=found.records[0],
                                  meta={"deduped": True, "idempotency": "at_least_once+dedupe_on_read",
                                        "residual_duplicate_risk": "check-before-create is not atomic"})
            except Exception:
                pass  # dedupe check failure must not block create; risk stated in meta
        payload, ledger = denormalise(self.profile, entity, record, for_create=True,
                                      custom_field_map=self.config.custom_field_map, allow_lossy=allow_lossy)
        payload = self._create_payload_extra(entity, record, payload)
        if external_ref and dedupe_field and dedupe_field not in payload:
            payload[dedupe_field] = external_ref
        body = {ep.create_wrap: payload} if ep.create_wrap else payload
        path = self._path(ep.endpoint)
        if dry_run:
            return Result(dry_run=True, method="POST", url=self.config.base_url + path, payload=body,
                          loss_ledger=ledger, meta={"note": "exact unsent payload; not a simulation of "
                                                            "business rules/notifications/SLA/child creation"})
        data = self._request("POST", path, json_body=body)
        raw = data.get(ep.item_key, data) if ep.item_key and isinstance(data, dict) else data
        rec, led = self._normalise(entity, raw if isinstance(raw, dict) and raw else
                                   {ep.id_field: "unknown", **payload})
        return Result(record=rec, loss_ledger=ledger + led,
                      meta={"idempotency": "at_least_once+dedupe_on_read"})

    def update(self, entity: str, external_id: str, record, *, dry_run: bool = False,
               owned_fields: set[str] | None = None, allow_lossy: bool = False,
               expected_updated_at: str | None = None) -> Result:
        self._gate_write(dry_run)
        ep = self._ep(entity)
        existing_raw, existing_rec = None, None
        if ep.update_method == "PUT" or expected_updated_at:
            got = self.get(entity, external_id)
            existing_rec, existing_raw = got.record, got.record.raw
            if expected_updated_at and existing_rec.updated_at and \
                    existing_rec.updated_at.isoformat() != expected_updated_at:
                from ..errors import Conflict
                raise Conflict(f"expected_updated_at {expected_updated_at} != current "
                               f"{existing_rec.updated_at.isoformat()}; lost-update refused "
                               "(non-atomic best-effort where vendor has no CAS)", entity=entity)
        payload, ledger = denormalise(self.profile, entity, record, owned_fields=owned_fields,
                                      existing_raw=existing_raw, existing_canonical=existing_rec,
                                      custom_field_map=self.config.custom_field_map, allow_lossy=allow_lossy)
        path = f"{self._path(ep.endpoint)}/{external_id}"
        if dry_run:
            return Result(dry_run=True, method=ep.update_method, url=self.config.base_url + path,
                          payload=payload, loss_ledger=ledger)
        data = self._request(ep.update_method, path, json_body=payload)
        raw = data.get(ep.item_key, data) if ep.item_key and isinstance(data, dict) else data
        if not raw:
            raw = {**(existing_raw or {}), **payload, ep.id_field: external_id}
        rec, led = self._normalise(entity, raw)
        return Result(record=rec, loss_ledger=ledger + led)

    def delete(self, entity: str, external_id: str, *, dry_run: bool = False) -> Result:
        ep = self._ep(entity)
        if not ep.supports_delete:
            raise UnsupportedOperation(f"{self.vendor_key} {entity} delete unsupported; "
                                       "close/cancel is a separate explicit transition, never auto-substituted",
                                       vendor=self.vendor_key, entity=entity)
        self._gate_delete(dry_run)
        path = f"{self._path(ep.endpoint)}/{external_id}"
        meta = {"delete_mode": ep.delete_mode, "reversible": ep.delete_mode == "soft",
                "cascade_warning": "children/attachments/approvals/links may cascade on vendor side"}
        if dry_run:
            return Result(dry_run=True, method="DELETE", url=self.config.base_url + path, meta=meta)
        self._request("DELETE", path)
        return Result(meta={**meta, "deleted": external_id})

    def transition(self, entity: str, external_id: str, target_status: str, record=None,
                   *, dry_run: bool = False) -> Result:
        self._gate_write(dry_run)
        ep = self._ep(entity)
        current = None
        merged: dict[str, Any] = {}
        if not dry_run or record is None:
            try:
                got = self.get(entity, external_id)
                current = got.record.status
                merged = got.record.model_dump(mode="json")
            except Exception:
                if not dry_run:
                    raise
        if record is not None:
            merged.update({k: v for k, v in record.model_dump(mode="json").items() if v is not None})
        validate_transition(entity, current, target_status, merged)
        if ep.transition_endpoint:
            path = self._path(ep.transition_endpoint, id=external_id)
            vendor_status = ep.vendor_status(target_status) or target_status
            body = {"transition": {"id": vendor_status}}
            if dry_run:
                return Result(dry_run=True, method="POST", url=self.config.base_url + path, payload=body)
            self._request("POST", path, json_body=body)
            return self.get(entity, external_id)
        # status via update path (interface-form vendors override this)
        model = ENTITY_MODELS[entity]
        rec = model(**{k: v for k, v in merged.items() if k in model.model_fields})
        rec.status = target_status
        return self.update(entity, external_id, rec, dry_run=dry_run,
                           owned_fields={"status", "closure_code", "closure_notes", "hold_reason",
                                         "risk", "planned_start", "planned_end",
                                         "implementation_plan", "backout_plan", "workaround"})

    def add_comment(self, entity: str, external_id: str, body: str, *, visibility: str = "internal",
                    dry_run: bool = False) -> Result:
        self._gate_write(dry_run)
        ep = self._ep(entity)
        if not ep.comment_endpoint:
            raise UnsupportedOperation(f"{self.vendor_key} comment endpoint not in profile",
                                       vendor=self.vendor_key, entity=entity)
        path = self._path(ep.comment_endpoint, id=external_id)
        payload = self._comment_payload(entity, external_id, body, visibility)
        if dry_run:
            return Result(dry_run=True, method="POST", url=self.config.base_url + path, payload=payload)
        data = self._request("POST", path, json_body=payload)
        return Result(payload=data, meta={"visibility": visibility})

    def _comment_payload(self, entity, external_id, body, visibility):
        return {"body": body, "public": visibility == "public", "visibility": visibility}

    def list_approvals(self, entity: str, external_id: str) -> Result:
        ep = self._ep(entity)
        if entity == "approval":
            return self.list("approval")
        if not ep.approval_endpoint:
            raise UnsupportedOperation(f"{self.vendor_key} approvals not in profile for {entity}",
                                       vendor=self.vendor_key, entity=entity)
        path = self._path(ep.approval_endpoint, id=external_id, approval_id="")
        data = self._request("GET", path.rstrip("/"))
        return Result(payload=data)

    def decide_approval(self, entity: str, external_id: str, approval_id: str, decision: str,
                        *, comments: str | None = None, dry_run: bool = False) -> Result:
        self._gate_write(dry_run)
        if decision not in ("approved", "rejected"):
            from ..errors import ValidationFailed
            raise ValidationFailed("decision must be approved|rejected")
        if entity == "approval":
            # idempotent decision with pre-state check
            if not dry_run:
                current = self.get("approval", approval_id).record
                if current.status in ("approved", "rejected"):
                    if current.status == decision:
                        return Result(record=current, meta={"already_decided": True, "idempotent": True})
                    from ..errors import Conflict
                    raise Conflict(f"approval already {current.status}; cannot flip to {decision}")
            model = ENTITY_MODELS["approval"]
            rec = model(status=decision, comments=comments)
            return self.update("approval", approval_id, rec, dry_run=dry_run,
                               owned_fields={"status", "comments"})
        ep = self._ep(entity)
        if not ep.approval_endpoint:
            raise UnsupportedOperation(f"{self.vendor_key} approval decide not in profile for {entity}",
                                       vendor=self.vendor_key, entity=entity)
        path = self._path(ep.approval_endpoint, id=external_id, approval_id=approval_id)
        payload = {"decision": decision, "comments": comments}
        if dry_run:
            return Result(dry_run=True, method="POST", url=self.config.base_url + path, payload=payload)
        data = self._request("POST", path, json_body=payload)
        return Result(payload=data, meta={"decision": decision})

    # ---------- search DSL ----------
    def _search_params(self, entity: str, filters: list[dict]) -> dict:
        ep = self._ep(entity)
        unsupported = []
        for f in filters:
            if f.get("field") not in ep.search_fields or f.get("op", "eq") not in SEARCH_OPS:
                unsupported.append(f)
        if unsupported:
            raise UnsupportedOperation(
                f"unsupported search predicates {unsupported}; supported fields={sorted(ep.search_fields)} "
                f"ops={sorted(SEARCH_OPS)}. Refusing to silently broaden the result set.",
                vendor=self.vendor_key, entity=entity, extra={"unsupported_predicates": unsupported})
        return self._translate_search(entity, filters)

    def _translate_search(self, entity: str, filters: list[dict]) -> dict:
        ep = self._ep(entity)
        params = {}
        for f in filters:
            vendor_field = ep.fields.get(f["field"], f["field"])
            value = f.get("value")
            if f["field"] == "status":
                value = ep.vendor_status(str(value)) or value
            params[vendor_field] = value
        return params

    def search(self, entity: str, filters: list[dict], *, limit: int = 50) -> Result:
        return self.list(entity, limit=limit, filters=filters)
