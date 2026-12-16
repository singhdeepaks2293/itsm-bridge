"""Deep native adapters: ServiceNow, JSM Cloud, Freshservice, GLPI, Znuny, JSM DC.
Plus profile adapters for broad waves and Xurrent GraphQL builder."""
from __future__ import annotations
from ..errors import UnsupportedOperation
from ..mapping import plain_to_adf
from .base import BaseAdapter, Result
from .profiles import PROFILES


def _profile_adapter(key):
    cls = type(f"{key.title().replace('_', '')}Adapter", (BaseAdapter,),
               {"profile": PROFILES[key], "vendor_key": key})
    return cls


class ServiceNowAdapter(BaseAdapter):
    profile, vendor_key = PROFILES["servicenow"], "servicenow"

    def _translate_search(self, entity, filters):
        ep = self._ep(entity)
        clauses = []
        for f in filters:
            vf = ep.fields.get(f["field"], f["field"])
            v = f.get("value")
            if f["field"] == "status":
                v = ep.vendor_status(str(v)) or v
            op = f.get("op", "eq")
            if op == "eq":
                clauses.append(f"{vf}={v}")
            elif op == "ne":
                clauses.append(f"{vf}!={v}")
            elif op == "contains":
                clauses.append(f"{vf}CONTAINS{v}")
            elif op == "prefix":
                clauses.append(f"{vf}STARTSWITH{v}")
            elif op == "in":
                clauses.append(f"{vf}IN{','.join(str(x) for x in v)}")
            elif op in ("range", "time"):
                clauses.append(f"{vf}>={v}")
            elif op == "null":
                clauses.append(f"{vf}ISEMPTY")
        params = {"sysparm_query": "^".join(clauses)} if clauses else {}
        return params

    def list(self, entity, *, limit=50, offset=0, filters=None):
        # ServiceNow pagination params differ from generic offset/limit
        ep = self._ep(entity)
        params = self._search_params(entity, filters or [])
        params.update({"sysparm_limit": max(1, min(limit, 500)), "sysparm_offset": offset,
                       "sysparm_display_value": "false"})
        data = self._request("GET", self._path(ep.endpoint), params=params)
        records, ledger = [], []
        for raw in self._extract_list(entity, data):
            rec, led = self._normalise(entity, raw)
            records.append(rec)
            ledger.extend(led)
        return Result(records=records, loss_ledger=ledger, meta={"count": len(records)})

    # OOB change model sys_ids; type alone is overridden by chg_model default (live-verified)
    CHANGE_MODELS = {"normal": "007c4001c343101035ae3f52c1d3aeb2",
                     "emergency": "62d10fa1c303101035ae3f52c1d3aec1",
                     "standard": "e55d0bfec343101035ae3f52c1d3ae49"}
    RISK_TO_VENDOR = {"very_high": "1", "high": "2", "moderate": "3", "low": "4", "planning": "5"}
    RISK_FROM_VENDOR = {v: k for k, v in RISK_TO_VENDOR.items()}

    def _create_payload_extra(self, entity, record, payload):
        if entity == "change":
            ctype = getattr(record, "change_type", None) or payload.get("type") or "normal"
            models = {**self.CHANGE_MODELS, **self.config.options.get("change_model_ids", {})}
            payload["type"] = ctype
            payload["chg_model"] = models[ctype]
            if payload.get("risk") in self.RISK_TO_VENDOR:
                payload["risk"] = self.RISK_TO_VENDOR[payload["risk"]]
        return payload

    def _normalise(self, entity, raw):
        rec, ledger = super()._normalise(entity, raw)
        if entity == "change" and rec.risk in self.RISK_FROM_VENDOR:
            rec.risk = self.RISK_FROM_VENDOR[rec.risk]
        return rec, ledger

    def _comment_payload(self, entity, external_id, body, visibility):
        table = {"incident": "incident", "change": "change_request", "problem": "problem"}.get(entity, entity)
        field = "comments" if visibility == "public" else "work_notes"
        return {"name": table, "element_id": external_id, "element": field, "value": body}


class JSMCloudAdapter(BaseAdapter):
    profile, vendor_key = PROFILES["jsm_cloud"], "jsm_cloud"

    def _comment_payload(self, entity, external_id, body, visibility):
        return {"body": body, "public": visibility == "public"}

    def create(self, entity, record, *, dry_run=False, allow_lossy=False):
        # JSM create needs serviceDeskId + requestTypeId from instance options; loud if missing
        if entity in ("incident", "service_request", "change", "problem"):
            opts = self.config.options
            if not dry_run and not (opts.get("service_desk_id") and opts.get("request_type_id")):
                raise UnsupportedOperation(
                    "JSM create requires options.service_desk_id and options.request_type_id "
                    "(discover request types first); refusing to guess", vendor=self.vendor_key, entity=entity)
            if dry_run:
                from ..mapping import denormalise
                self._gate_write(dry_run)
                payload, ledger = denormalise(self.profile, entity, record, for_create=True,
                                              custom_field_map=self.config.custom_field_map,
                                              allow_lossy=allow_lossy)
                body = {"serviceDeskId": opts.get("service_desk_id", "<serviceDeskId>"),
                        "requestTypeId": opts.get("request_type_id", "<requestTypeId>"),
                        "requestFieldValues": payload}
                return Result(dry_run=True, method="POST",
                              url=self.config.base_url + "/rest/servicedeskapi/request",
                              payload=body, loss_ledger=ledger)
        return super().create(entity, record, dry_run=dry_run, allow_lossy=allow_lossy)

    def sla(self, issue_key: str):
        """Read SLA cycles for a request (business/elapsed/paused/breach semantics preserved raw)."""
        data = self._request("GET", f"/rest/servicedeskapi/request/{issue_key}/sla")
        return Result(payload=data)


class JSMDataCenterAdapter(JSMCloudAdapter):
    profile, vendor_key = PROFILES["jsm_dc"], "jsm_dc"


class FreshserviceAdapter(BaseAdapter):
    profile, vendor_key = PROFILES["freshservice"], "freshservice"

    def _comment_payload(self, entity, external_id, body, visibility):
        return {"body": body, "private": visibility != "public"}


class GLPIAdapter(BaseAdapter):
    profile, vendor_key = PROFILES["glpi"], "glpi"

    def _auth_headers(self):
        h = super()._auth_headers()
        if self._session:
            h["Session-Token"] = self._session
        if self.config.options.get("app_token_env"):
            import os
            tok = os.environ.get(self.config.options["app_token_env"])
            if tok:
                h["App-Token"] = tok
        return h

    def init_session(self):
        data = self._request("GET", "/api.php/v2/initSession")
        self._session = data.get("session_token") if isinstance(data, dict) else None
        return {"session": bool(self._session)}


class ZnunyAdapter(BaseAdapter):
    profile, vendor_key = PROFILES["znuny"], "znuny"

    def discover(self):
        d = super().discover()
        d["generic_interface"] = ("admin-configured operations; verify configured webservice name/operations "
                                  "on the instance before writes")
        d["configured_webservice"] = self.config.options.get("webservice", "Ticket")
        return d


class XurrentAdapter(BaseAdapter):
    profile, vendor_key = PROFILES["xurrent"], "xurrent"

    @staticmethod
    def graphql_query(entity: str, fields: list[str] | None = None) -> str:
        root = {"incident": "requests", "problem": "problems", "change": "changes", "task": "tasks"}.get(entity)
        if not root:
            raise UnsupportedOperation(f"Xurrent GraphQL root unknown for {entity}", entity=entity)
        cols = fields or ["id", "subject", "status", "createdAt", "updatedAt"]
        return "query { " + root + "(first: 50) { nodes { " + " ".join(cols) + " } } }"


DEEP = {"servicenow": ServiceNowAdapter, "jsm_cloud": JSMCloudAdapter, "jsm_dc": JSMDataCenterAdapter,
        "freshservice": FreshserviceAdapter, "glpi": GLPIAdapter, "znuny": ZnunyAdapter,
        "xurrent": XurrentAdapter}
PROFILE_ADAPTERS = {k: _profile_adapter(k) for k in PROFILES if k not in DEEP}
ADAPTER_CLASSES = {**PROFILE_ADAPTERS, **DEEP}
