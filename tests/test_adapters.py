import json
import httpx
import pytest
from itsm_bridge.adapters import make_adapter
from itsm_bridge.adapters.deep import XurrentAdapter
from itsm_bridge.adapters.profiles import PROFILES
from itsm_bridge.config import InstanceConfig
from itsm_bridge.errors import DeleteNotAllowed, UnsupportedOperation, WriteNotAllowed
from itsm_bridge.models import Approval, Incident


def cfg(key, **kw):
    base = dict(id="t", vendor_key=key, base_url="https://itsm.example.test",
                auth_type="bearer", secret_env="ITSM_TEST_SECRET", dns_check=False)
    base.update(kw)
    return InstanceConfig(**base)


@pytest.fixture(autouse=True)
def _secret(monkeypatch):
    monkeypatch.setenv("ITSM_TEST_SECRET", "s3cr3t-value")
    monkeypatch.delenv("ITSM_BRIDGE_KILL_SWITCH", raising=False)


def transport(handler):
    return httpx.MockTransport(handler)


def test_readonly_default_and_dry_run_exact_payload():
    a = make_adapter(cfg("servicenow"), transport=transport(lambda r: httpx.Response(500)))
    with pytest.raises(WriteNotAllowed):
        a.create("incident", Incident(title="x"))
    dry = a.create("incident", Incident(title="x", impact=2, urgency=2), dry_run=True)
    assert dry.dry_run and dry.payload["short_description"] == "x" and "priority" not in dry.payload


def test_servicenow_list_search_and_create_via_mock_transport():
    seen = []

    def handler(request):
        seen.append((request.method, str(request.url)))
        assert request.headers["authorization"] == "Bearer s3cr3t-value"
        if request.method == "GET":
            if "correlation_id" in str(request.url):
                return httpx.Response(200, json={"result": []})
            return httpx.Response(200, json={"result": [
                {"sys_id": "1", "number": "INC1", "short_description": "a", "state": "1"}]})
        body = json.loads(request.content)
        return httpx.Response(201, json={"result": {"sys_id": "2", "number": "INC2",
                                                    "short_description": body["short_description"], "state": "1"}})
    a = make_adapter(cfg("servicenow", allow_write=True), transport=transport(handler))
    lst = a.list("incident", filters=[{"field": "status", "op": "eq", "value": "new"}])
    assert lst.records[0].number == "INC1"
    assert "sysparm_query=state%3D1" in seen[0][1] or "state=1" in seen[0][1]
    created = a.create("incident", Incident(title="b", external_ref="ref-9"))
    assert created.record.number == "INC2"


def test_search_unsupported_predicate_loud():
    a = make_adapter(cfg("servicenow"), transport=transport(lambda r: httpx.Response(200, json={})))
    with pytest.raises(UnsupportedOperation):
        a.list("incident", filters=[{"field": "bogus", "op": "eq", "value": 1}])


def test_delete_separate_gate_and_cascade_meta():
    a = make_adapter(cfg("servicenow", allow_write=True), transport=transport(lambda r: httpx.Response(204)))
    with pytest.raises(DeleteNotAllowed):
        a.delete("incident", "1")
    dry = make_adapter(cfg("zendesk_employee", allow_write=True, allow_delete=True),
                       transport=transport(lambda r: httpx.Response(204))).delete("incident", "1", dry_run=True)
    assert dry.meta["delete_mode"] == "soft" and dry.meta["reversible"] is True


def test_429_backoff_get_only():
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(429, headers={"Retry-After": "0"}, json={})
        return httpx.Response(200, json={"result": []})
    a = make_adapter(cfg("servicenow"), transport=transport(handler))
    a.sleep = lambda s: None
    assert a.list("incident").records == [] and calls["n"] == 2


def test_vendor_error_redacts_secret():
    a = make_adapter(cfg("servicenow", allow_write=True),
                     transport=transport(lambda r: httpx.Response(500, text="fail s3cr3t-value")))
    with pytest.raises(Exception) as e:
        a.create("incident", Incident(title="x"))
    assert "s3cr3t-value" not in str(e.value)


def test_jsm_approval_decide_and_comment_dry():
    a = make_adapter(cfg("jsm_cloud"), transport=transport(lambda r: httpx.Response(500)))
    dry = a.decide_approval("incident", "SD-1", "7", "approved", dry_run=True)
    assert "/approval/7" in dry.url
    c = a.add_comment("incident", "SD-1", "hello", visibility="public", dry_run=True)
    assert c.payload == {"body": "hello", "public": True}
    with pytest.raises(UnsupportedOperation):
        make_adapter(cfg("jsm_cloud", allow_write=True),
                     transport=transport(lambda r: httpx.Response(500))).create(
            "incident", Incident(title="x"))  # missing serviceDeskId/requestTypeId


def test_glpi_put_update_read_modify_write():
    def handler(request):
        if request.method == "GET":
            return httpx.Response(200, json={"id": 5, "name": "old", "content": "human", "status": 2})
        body = json.loads(request.content)
        assert body["content"] == "human"  # not clobbered
        return httpx.Response(200, json=body)
    a = make_adapter(cfg("glpi", allow_write=True, auth_type="session"), transport=transport(handler))
    r = a.update("incident", "5", Incident(title="new"), owned_fields={"title"})
    assert r.record.title == "new"


def test_illegal_transition_via_adapter():
    def handler(request):
        return httpx.Response(200, json={"result": {"sys_id": "1", "state": "7",
                                                    "short_description": "x"}})
    a = make_adapter(cfg("servicenow", allow_write=True), transport=transport(handler))
    with pytest.raises(Exception):
        a.transition("incident", "1", "in_progress")


def test_mock_full_and_idempotency_and_approval_idempotent():
    m = make_adapter(InstanceConfig(id="m", vendor_key="mock", allow_write=True, allow_delete=True))
    r1 = m.create("incident", Incident(title="x", external_ref="r1"))
    r2 = m.create("incident", Incident(title="x", external_ref="r1"))
    assert r1.record.external_id == r2.record.external_id and r2.meta["deduped"]
    ap = m.create("approval", Approval(status="requested"))
    d1 = m.decide_approval("approval", ap.record.external_id, ap.record.external_id, "approved")
    d2 = m.decide_approval("approval", ap.record.external_id, ap.record.external_id, "approved")
    assert d1.record.status == "approved" and d2.meta["already_decided"]
    with pytest.raises(Exception):
        m.decide_approval("approval", ap.record.external_id, ap.record.external_id, "rejected")


def test_generic_rest_refuses_transition_approval():
    g = make_adapter(InstanceConfig(
        id="g", vendor_key="generic_rest", base_url="https://itsm.example.test", dns_check=False,
        allow_write=True, options={"entities": {"incident": {"endpoint": "/tickets",
                                   "fields": {"title": "title", "status": "status"}}}}),
        transport=transport(lambda r: httpx.Response(200, json={"id": 1, "title": "x", "status": "new"})))
    assert g.create("incident", Incident(title="x", status="new")).record.title == "x"
    with pytest.raises(UnsupportedOperation):
        g.transition("incident", "1", "closed")
    with pytest.raises(UnsupportedOperation):
        g.decide_approval("incident", "1", "1", "approved")


def test_file_adapter_roundtrip(tmp_path):
    path = tmp_path / "data.json"
    f = make_adapter(InstanceConfig(id="f", vendor_key="file", allow_write=True, allow_delete=True,
                                    options={"path": str(path)}))
    f.create("incident", Incident(title="persisted"))
    f2 = make_adapter(InstanceConfig(id="f", vendor_key="file", options={"path": str(path)}))
    assert f2.list("incident").records[0].title == "persisted"


def test_osticket_partial_delete_unsupported():
    a = make_adapter(cfg("osticket", allow_write=True, allow_delete=True),
                     transport=transport(lambda r: httpx.Response(200, json={})))
    with pytest.raises(UnsupportedOperation):
        a.delete("incident", "1", dry_run=True)


def test_xurrent_graphql_builder():
    q = XurrentAdapter.graphql_query("incident")
    assert "requests" in q and "subject" in q


@pytest.mark.parametrize("key", sorted(PROFILES))
def test_every_profile_dry_run_create_and_normalise_smoke(key):
    """Broad-wave contract smoke: synthetic fixture per profile, dry-run payload
    built without network, normalise of a synthetic vendor row. docs_synthetic."""
    profile = PROFILES[key]
    entity = "incident" if "incident" in profile.entities else sorted(profile.entities)[0]
    a = make_adapter(cfg(key, options={"service_desk_id": "1", "request_type_id": "2"}),
                     transport=transport(lambda r: httpx.Response(500)))
    from itsm_bridge.models import ENTITY_MODELS
    rec = ENTITY_MODELS[entity](title="smoke", status="new" if entity != "approval" else "requested")
    dry = a.create(entity, rec, dry_run=True)
    assert dry.dry_run and dry.payload is not None
    ep = profile.entities[entity]
    raw = {ep.id_field: "42"}
    if ep.number_field and ep.number_field != ep.id_field:
        raw[ep.number_field] = "NUM42"
    title_field = ep.fields.get("title")
    if title_field:
        raw[title_field] = "smoke"
    status_field = ep.fields.get("status")
    if status_field and ep.status_map:
        raw[status_field] = next(iter(ep.status_map))
    from itsm_bridge.mapping import normalise
    out, _ = normalise(profile, entity, raw)
    assert out.external_id == "42"


def test_servicenow_change_model_and_risk_and_problem_states():
    from itsm_bridge.adapters.deep import ServiceNowAdapter
    from itsm_bridge.adapters.profiles import PROFILES
    from itsm_bridge.config import InstanceConfig
    from itsm_bridge.models import Change
    cfg = InstanceConfig(id="sn", vendor_key="servicenow", base_url="https://example.service-now.com",
                         auth_type="none", allow_write=True, dns_check=False)
    a = ServiceNowAdapter(cfg)
    for ctype in ("normal", "standard", "emergency"):
        dry = a.create("change", Change(title="t", change_type=ctype, risk="low"), dry_run=True)
        assert dry.payload["type"] == ctype
        assert dry.payload["chg_model"] == ServiceNowAdapter.CHANGE_MODELS[ctype]
        assert dry.payload["risk"] == "4"
    assert PROFILES["servicenow"].entities["problem"].status_map["103"] == "root_cause"
    assert "external_ref" in PROFILES["servicenow"].entities["incident"].search_fields
