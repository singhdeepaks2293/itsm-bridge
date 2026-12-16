"""FastAPI /v1 service. Instances operator-provisioned only (config file/env),
never creatable via API. API-key auth with tenant/instance/operation scopes,
audit metadata sink, rate cap, kill switch, RFC9457 errors, read-only GUI.
"""
from __future__ import annotations
import html
import os
import time
import uuid
from collections import defaultdict, deque
from typing import Any
from fastapi import FastAPI, Header, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel
from . import __version__
from .adapters import make_adapter
from .adapters.profiles import PROFILES
from .audit import AuditEvent, AuditSink
from .capability import build_matrix, capability_for
from .config import InstanceConfig, load_instances
from .errors import AuthzDenied, ITSMError, ValidationFailed
from .mapping import denormalise, normalise
from .models import ENTITY_MODELS, json_schemas
from .registry import REGISTRY, REGISTRY_BY_KEY, registry_summary


class WriteBody(BaseModel):
    record: dict[str, Any] = {}
    dry_run: bool = False
    allow_lossy: bool = False
    owned_fields: list[str] | None = None
    expected_updated_at: str | None = None


class TransitionBody(BaseModel):
    target_status: str
    record: dict[str, Any] = {}
    dry_run: bool = False


class CommentBody(BaseModel):
    body: str
    visibility: str = "internal"
    dry_run: bool = False


class ApprovalBody(BaseModel):
    decision: str
    comments: str | None = None
    dry_run: bool = False


class NormaliseBody(BaseModel):
    vendor_key: str
    entity: str
    payload: dict[str, Any] = {}
    record: dict[str, Any] = {}
    allow_lossy: bool = False


def _default_keys() -> dict:
    key = os.environ.get("ITSM_BRIDGE_API_KEY")
    if key:
        return {key: {"tenant": "*", "instances": "*", "ops": ["read", "write", "admin"]}}
    return {}


def create_app(instances: dict[str, InstanceConfig] | None = None,
               api_keys: dict | None = None, audit: AuditSink | None = None,
               transports: dict | None = None) -> FastAPI:
    app = FastAPI(title="itsm-bridge", version=__version__,
                  description="Vendor-neutral ITSM adapter API. docs_synthetic adapters; "
                              "production_auth=false until live-verified (M6).")
    state_instances = instances if instances is not None else load_instances()
    # a mock instance always exists for demo/discover, read-write in memory only
    if "mock" not in state_instances:
        state_instances["mock"] = InstanceConfig(id="mock", vendor_key="mock", allow_write=True,
                                                 allow_delete=True, dns_check=False)
    keys = api_keys if api_keys is not None else _default_keys()
    sink = audit or AuditSink(os.environ.get("ITSM_BRIDGE_AUDIT_LOG") or None)
    adapters: dict[str, Any] = {}
    rate: dict[str, deque] = defaultdict(deque)
    rate_cap = int(os.environ.get("ITSM_BRIDGE_RATE_PER_MINUTE", "600"))

    def adapter_for(instance_id: str):
        if instance_id not in adapters:
            cfg = state_instances.get(instance_id)
            if cfg is None:
                raise ValidationFailed(f"unknown instance {instance_id!r} (operator-provisioned only)")
            adapters[instance_id] = make_adapter(cfg, transport=(transports or {}).get(instance_id))
        return adapters[instance_id]

    def authz(request: Request, instance_id: str | None, op: str) -> dict:
        # GUI/health are handled separately; API requires a key unless none configured (dev)
        presented = request.headers.get("x-api-key")
        if not keys:
            return {"tenant": "*", "instances": "*", "ops": ["read", "write", "admin"], "actor": "dev-no-key"}
        scope = keys.get(presented or "")
        if scope is None:
            raise AuthzDenied("missing or invalid X-API-Key")
        now = time.time()
        bucket = rate[presented]
        while bucket and bucket[0] < now - 60:
            bucket.popleft()
        if len(bucket) >= rate_cap:
            raise ITSMError("rate cap exceeded", extra={"retry_after_seconds": 60})
        bucket.append(now)
        if op not in scope.get("ops", []) and "admin" not in scope.get("ops", []):
            raise AuthzDenied(f"API key lacks {op} operation scope")
        if instance_id:
            cfg = state_instances.get(instance_id)
            if cfg is None:
                raise ValidationFailed(f"unknown instance {instance_id!r}")
            if scope.get("tenant") not in ("*", cfg.tenant):
                raise AuthzDenied("tenant isolation: key tenant does not match instance tenant")
            allowed = scope.get("instances", "*")
            if allowed != "*" and instance_id not in allowed:
                raise AuthzDenied("API key not scoped to this instance")
        return {**scope, "actor": scope.get("actor", "api-key")}

    @app.exception_handler(ITSMError)
    async def itsm_error_handler(request: Request, exc: ITSMError):
        cid = request.headers.get("x-correlation-id") or str(uuid.uuid4())
        return JSONResponse(status_code=exc.status, content=exc.problem(cid),
                            media_type="application/problem+json",
                            headers={"X-Correlation-Id": cid})

    def audit_call(scope, instance_id, operation, entity=None, dry_run=False, result="accepted",
                   field_names=None):
        cfg = state_instances.get(instance_id) if instance_id else None
        sink.record(AuditEvent(actor=scope.get("actor", "api"), tenant=cfg.tenant if cfg else scope.get("tenant", "*"),
                               instance=instance_id or "-", operation=operation, entity=entity,
                               dry_run=dry_run, result=result, field_names=field_names or [],
                               correlation_id=str(uuid.uuid4())))

    def record_of(entity: str, data: dict):
        model = ENTITY_MODELS.get(entity)
        if model is None:
            raise ValidationFailed(f"unknown entity {entity!r}; entities={sorted(ENTITY_MODELS)}")
        return model(**data)

    @app.get("/healthz")
    def healthz():
        return {"status": "ok", "version": __version__}

    @app.get("/readyz")
    def readyz():
        return {"status": "ready", "instances": sorted(state_instances),
                "registry": registry_summary()}

    @app.get("/v1/version")
    def version(request: Request):
        authz(request, None, "read")
        return {"version": __version__, "api": "v1", "schema_version": "1.0"}

    @app.get("/v1/vendors")
    def vendors(request: Request):
        authz(request, None, "read")
        return {"summary": registry_summary(), "vendors": [e.to_dict() for e in REGISTRY]}

    @app.get("/v1/matrix")
    def matrix(request: Request):
        authz(request, None, "read")
        return {"rows": build_matrix(PROFILES)}

    @app.get("/v1/schemas")
    def schemas(request: Request):
        authz(request, None, "read")
        return json_schemas()

    @app.get("/v1/instances")
    def instances(request: Request):
        scope = authz(request, None, "read")
        out = []
        for cfg in state_instances.values():
            if scope.get("tenant") not in ("*", cfg.tenant):
                continue
            entry = REGISTRY_BY_KEY.get(cfg.vendor_key)
            out.append({"id": cfg.id, "vendor_key": cfg.vendor_key, "tenant": cfg.tenant,
                        "allow_write": cfg.allow_write, "allow_delete": cfg.allow_delete,
                        "verification_state": entry.verification_state if entry else "docs_synthetic",
                        "production_auth": False})
        return {"instances": out, "note": "instances are operator-provisioned; no create-via-API endpoint exists"}

    @app.post("/v1/instances/{instance_id}/discover")
    def discover(instance_id: str, request: Request):
        scope = authz(request, instance_id, "read")
        result = adapter_for(instance_id).discover()
        audit_call(scope, instance_id, "discover")
        return result

    @app.get("/v1/instances/{instance_id}/{entity}")
    def list_entity(instance_id: str, entity: str, request: Request, limit: int = 50, offset: int = 0):
        scope = authz(request, instance_id, "read")
        result = adapter_for(instance_id).list(entity, limit=limit, offset=offset)
        audit_call(scope, instance_id, "list", entity)
        return result.to_dict()

    @app.post("/v1/instances/{instance_id}/{entity}")
    def create_entity(instance_id: str, entity: str, body: WriteBody, request: Request):
        scope = authz(request, instance_id, "write")
        result = adapter_for(instance_id).create(entity, record_of(entity, body.record),
                                                 dry_run=body.dry_run, allow_lossy=body.allow_lossy)
        audit_call(scope, instance_id, "create", entity, dry_run=body.dry_run,
                   field_names=sorted(body.record))
        return result.to_dict()

    @app.get("/v1/instances/{instance_id}/{entity}/{external_id}")
    def get_entity(instance_id: str, entity: str, external_id: str, request: Request):
        authz(request, instance_id, "read")
        return adapter_for(instance_id).get(entity, external_id).to_dict()

    @app.patch("/v1/instances/{instance_id}/{entity}/{external_id}")
    def update_entity(instance_id: str, entity: str, external_id: str, body: WriteBody, request: Request):
        scope = authz(request, instance_id, "write")
        result = adapter_for(instance_id).update(
            entity, external_id, record_of(entity, body.record), dry_run=body.dry_run,
            owned_fields=set(body.owned_fields) if body.owned_fields else None,
            allow_lossy=body.allow_lossy, expected_updated_at=body.expected_updated_at)
        audit_call(scope, instance_id, "update", entity, dry_run=body.dry_run,
                   field_names=sorted(body.record))
        return result.to_dict()

    @app.delete("/v1/instances/{instance_id}/{entity}/{external_id}")
    def delete_entity(instance_id: str, entity: str, external_id: str, request: Request, dry_run: bool = False):
        scope = authz(request, instance_id, "write")
        result = adapter_for(instance_id).delete(entity, external_id, dry_run=dry_run)
        audit_call(scope, instance_id, "delete", entity, dry_run=dry_run)
        return result.to_dict()

    @app.post("/v1/instances/{instance_id}/{entity}/{external_id}/transition")
    def transition(instance_id: str, entity: str, external_id: str, body: TransitionBody, request: Request):
        scope = authz(request, instance_id, "write")
        rec = record_of(entity, body.record) if body.record else None
        result = adapter_for(instance_id).transition(entity, external_id, body.target_status, rec,
                                                     dry_run=body.dry_run)
        audit_call(scope, instance_id, "transition", entity, dry_run=body.dry_run)
        return result.to_dict()

    @app.post("/v1/instances/{instance_id}/{entity}/{external_id}/comments")
    def comment(instance_id: str, entity: str, external_id: str, body: CommentBody, request: Request):
        scope = authz(request, instance_id, "write")
        result = adapter_for(instance_id).add_comment(entity, external_id, body.body,
                                                      visibility=body.visibility, dry_run=body.dry_run)
        audit_call(scope, instance_id, "comment", entity, dry_run=body.dry_run)
        return result.to_dict()

    @app.post("/v1/instances/{instance_id}/{entity}/{external_id}/approvals/{approval_id}/decide")
    def decide(instance_id: str, entity: str, external_id: str, approval_id: str,
               body: ApprovalBody, request: Request):
        scope = authz(request, instance_id, "write")
        result = adapter_for(instance_id).decide_approval(entity, external_id, approval_id, body.decision,
                                                          comments=body.comments, dry_run=body.dry_run)
        audit_call(scope, instance_id, "approval_decide", entity, dry_run=body.dry_run)
        return result.to_dict()

    @app.post("/v1/normalise")
    def normalise_ep(body: NormaliseBody, request: Request):
        authz(request, None, "read")
        profile = PROFILES.get(body.vendor_key)
        if profile is None:
            raise ValidationFailed(f"no profile for {body.vendor_key!r} (registry-only or unknown)")
        rec, ledger = normalise(profile, body.entity, body.payload, vendor=body.vendor_key,
                                product=body.vendor_key)
        return {"record": rec.model_dump(mode="json"), "loss_ledger": [e.to_dict() for e in ledger],
                "note": "pure offline, no network"}

    @app.post("/v1/denormalise")
    def denormalise_ep(body: NormaliseBody, request: Request):
        authz(request, None, "read")
        profile = PROFILES.get(body.vendor_key)
        if profile is None:
            raise ValidationFailed(f"no profile for {body.vendor_key!r}")
        payload, ledger = denormalise(profile, body.entity, record_of(body.entity, body.record),
                                      for_create=True, allow_lossy=body.allow_lossy)
        return {"payload": payload, "loss_ledger": [e.to_dict() for e in ledger],
                "note": "exact unsent payload; not a simulation of vendor business rules"}

    @app.get("/v1/audit")
    def audit_list(request: Request, limit: int = 100):
        authz(request, None, "admin")
        return {"events": sink.list(limit)}

    # ---- read-only GUI: everything escaped, ticket bodies never rendered as HTML ----
    @app.get("/", response_class=HTMLResponse)
    @app.get("/gui", response_class=HTMLResponse)
    def gui():
        summary = registry_summary()
        rows = "".join(
            f"<tr><td>{html.escape(e.vendor)}</td><td>{html.escape(e.product)}</td>"
            f"<td>{html.escape(e.category)}</td><td>{html.escape(e.api_surface)}</td>"
            f"<td>{html.escape(e.implementation_state)}</td><td>{html.escape(e.verification_state)}</td>"
            f"<td>no</td></tr>" for e in REGISTRY)
        inst = "".join(f"<li>{html.escape(c.id)} — {html.escape(c.vendor_key)} "
                       f"(tenant {html.escape(c.tenant)}, write={'on' if c.allow_write else 'off'})</li>"
                       for c in state_instances.values())
        return f"""<!doctype html><html><head><meta charset="utf-8"><title>ITSM Bridge Viewer</title>
<style>body{{font-family:system-ui;margin:2rem}}table{{border-collapse:collapse}}td,th{{border:1px solid #ccc;padding:4px 8px}}</style></head>
<body><h1>ITSM Bridge Viewer (read-only)</h1>
<p>Registry: {summary['total']} entries · implemented profiles/adapters: {summary['by_verification'].get('docs_synthetic',0)}
· registry-only: {summary['by_implementation'].get('registry_only',0)} · production-authorized: 0.
All adapters docs_synthetic until live-verified (M6). No writes from this GUI.</p>
<h2>Instances</h2><ul>{inst}</ul>
<h2>Capability matrix</h2><table><tr><th>Vendor</th><th>Product</th><th>Category</th><th>API</th>
<th>Implementation</th><th>Verification</th><th>Prod auth</th></tr>{rows}</table>
<p>API docs: <a href="/docs">/docs</a></p></body></html>"""

    app.state.instances = state_instances
    app.state.audit = sink
    return app


app = create_app()
