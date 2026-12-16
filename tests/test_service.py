import pytest
from fastapi.testclient import TestClient
from itsm_bridge.config import InstanceConfig
from itsm_bridge.service import create_app

KEYS = {"admin-key": {"tenant": "*", "instances": "*", "ops": ["read", "write", "admin"], "actor": "admin"},
        "acme-read": {"tenant": "acme", "instances": ["mock"], "ops": ["read"], "actor": "acme-reader"}}


@pytest.fixture()
def client():
    instances = {"mock": InstanceConfig(id="mock", vendor_key="mock", tenant="acme",
                                        allow_write=True, allow_delete=True, dns_check=False),
                 "other": InstanceConfig(id="other", vendor_key="mock", tenant="globex",
                                         allow_write=True, dns_check=False)}
    return TestClient(create_app(instances=instances, api_keys=KEYS), raise_server_exceptions=False)


def H(k="admin-key"):
    return {"X-API-Key": k}


def test_health_and_auth_required(client):
    assert client.get("/healthz").status_code == 200
    assert client.get("/v1/vendors").status_code == 403
    assert client.get("/v1/vendors", headers=H()).json()["summary"]["total"] == 57


def test_mock_crud_transition_comment_approval(client):
    r = client.post("/v1/instances/mock/incident", headers=H(),
                    json={"record": {"title": "VPN <script>alert(1)</script>", "external_ref": "r1"}})
    assert r.status_code == 200, r.text
    ext = r.json()["record"]["external_id"]
    dup = client.post("/v1/instances/mock/incident", headers=H(),
                      json={"record": {"title": "again", "external_ref": "r1"}})
    assert dup.json()["meta"]["deduped"] is True
    t = client.post(f"/v1/instances/mock/incident/{ext}/transition", headers=H(),
                    json={"target_status": "in_progress"})
    assert t.json()["record"]["status"] == "in_progress"
    bad = client.post(f"/v1/instances/mock/incident/{ext}/transition", headers=H(),
                      json={"target_status": "closed"})
    assert bad.status_code in (409, 422)
    assert bad.headers["content-type"].startswith("application/problem+json")
    c = client.post(f"/v1/instances/mock/incident/{ext}/comments", headers=H(),
                    json={"body": "note", "visibility": "internal"})
    assert c.status_code == 200


def test_tenant_isolation_and_read_scope(client):
    assert client.get("/v1/instances/other/incident", headers=H("acme-read")).status_code == 403
    assert client.post("/v1/instances/mock/incident", headers=H("acme-read"),
                       json={"record": {"title": "x"}}).status_code == 403
    inst = client.get("/v1/instances", headers=H("acme-read")).json()["instances"]
    assert [i["id"] for i in inst] == ["mock"]


def test_no_create_instance_endpoint(client):
    assert client.post("/v1/instances", headers=H(), json={"id": "evil"}).status_code in (404, 405)


def test_normalise_denormalise_offline(client):
    n = client.post("/v1/normalise", headers=H(), json={
        "vendor_key": "servicenow", "entity": "incident",
        "payload": {"sys_id": "1", "short_description": "x", "state": "2", "impact": "1", "urgency": "1"}})
    assert n.json()["record"]["status"] == "in_progress"
    d = client.post("/v1/denormalise", headers=H(), json={
        "vendor_key": "servicenow", "entity": "incident",
        "record": {"title": "x", "status": "new", "impact": 1, "urgency": 1, "priority": 1}})
    assert d.json()["payload"]["state"] == "1" and "priority" not in d.json()["payload"]


def test_gui_readonly_and_escaped(client):
    client.post("/v1/instances/mock/incident", headers=H(),
                json={"record": {"title": "<script>alert(1)</script>"}})
    gui = client.get("/gui")
    assert gui.status_code == 200 and "ITSM Bridge Viewer" in gui.text
    assert "<script>alert(1)</script>" not in gui.text  # ticket bodies never rendered


def test_audit_metadata_only(client):
    client.post("/v1/instances/mock/incident", headers=H(), json={"record": {"title": "secret body text"}})
    events = client.get("/v1/audit", headers=H()).json()["events"]
    assert events and "secret body text" not in str(events)
    assert client.get("/v1/audit", headers=H("acme-read")).status_code == 403


def test_kill_switch(client, monkeypatch):
    monkeypatch.setenv("ITSM_BRIDGE_KILL_SWITCH", "1")
    r = client.post("/v1/instances/mock/incident", headers=H(), json={"record": {"title": "x"}})
    assert r.status_code == 403
    dry = client.post("/v1/instances/mock/incident", headers=H(),
                      json={"record": {"title": "x"}, "dry_run": True})
    assert dry.status_code == 200
