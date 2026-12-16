import pytest
from itsm_bridge.adapters.profiles import PROFILES
from itsm_bridge.errors import LossyConversion, UnsupportedField, ValidationFailed
from itsm_bridge.mapping import adf_to_plain, denormalise, normalise, plain_to_adf
from itsm_bridge.models import Change, Incident, RichText

SN_RAW = {"sys_id": "abc", "number": "INC001", "short_description": "VPN down", "state": "2",
          "priority": "1", "impact": "1", "urgency": "2", "caller_id": "u1",
          "correlation_id": "ext-1", "u_custom": "x"}


def test_servicenow_normalise_derived_priority_and_extensions():
    rec, ledger = normalise(PROFILES["servicenow"], "incident", SN_RAW,
                            vendor="ServiceNow", product="ITSM", instance="p", tenant="t")
    assert rec.status == "in_progress" and rec.vendor_status == "2" and rec.priority == 1
    assert rec.extensions == {"u_custom": "x"} and rec.urn.endswith(":incident:abc")
    assert any(e.classification == "derived" for e in ledger)


def test_servicenow_denormalise_writes_impact_urgency_not_priority():
    rec = Incident(title="VPN down", status="in_progress", priority=1, impact=1, urgency=2)
    payload, ledger = denormalise(PROFILES["servicenow"], "incident", rec, for_create=True)
    assert payload["impact"] == 1 and payload["urgency"] == 2 and "priority" not in payload
    assert payload["state"] == "2"


def test_roundtrip_writable_projection():
    rec, _ = normalise(PROFILES["servicenow"], "incident", SN_RAW)
    payload, _ = denormalise(PROFILES["servicenow"], "incident", rec, for_create=True)
    rec2, _ = normalise(PROFILES["servicenow"], "incident", {**payload, "sys_id": "abc"})
    for f in ("title", "status", "impact", "urgency", "external_ref"):
        assert getattr(rec, f) == getattr(rec2, f)


def test_put_clobber_protection_glpi():
    rec = Incident(title="new title", status="assigned")
    with pytest.raises(ValidationFailed):
        denormalise(PROFILES["glpi"], "incident", rec)  # PUT without existing -> loud refusal
    existing = {"id": 5, "name": "old", "content": "human notes", "status": 2, "priority": 3}
    payload, _ = denormalise(PROFILES["glpi"], "incident", rec, existing_raw=existing,
                             owned_fields={"title"})
    assert payload["name"] == "new title" and payload["content"] == "human notes"


def test_minimal_patch_unchanged_fields_skipped():
    existing, _ = normalise(PROFILES["servicenow"], "incident", SN_RAW)
    same = Incident(title="VPN down", status="in_progress")
    payload, _ = denormalise(PROFILES["servicenow"], "incident", same, existing_canonical=existing)
    assert payload == {}


def test_acl_hidden_field_refused():
    rec = Incident(title="x", category="network")
    with pytest.raises(UnsupportedField):
        denormalise(PROFILES["servicenow"], "incident", rec,
                    existing_raw={"short_description": "x"})  # category not readable
    _, ledger = normalise(PROFILES["servicenow"], "incident", {"sys_id": "1", "state": "1"},
                          expected_fields={"category"})
    assert any(e.classification == "redacted" for e in ledger)


def test_rich_text_adf_lossy_refused_and_allowed():
    rec = Incident(title="x", description=RichText(format="adf", body=plain_to_adf("hello")))
    with pytest.raises(LossyConversion):
        denormalise(PROFILES["freshservice"], "incident", rec, for_create=True)
    payload, ledger = denormalise(PROFILES["freshservice"], "incident", rec,
                                  for_create=True, allow_lossy=True)
    assert payload["description"] == "hello"
    assert any(e.classification == "lossy" for e in ledger)
    assert adf_to_plain(plain_to_adf("hi")) == "hi"


def test_plain_to_adf_jsm():
    rec = Incident(title="x", description=RichText(format="plain", body="hello"))
    payload, _ = denormalise(PROFILES["jsm_cloud"], "incident", rec, for_create=True)
    assert payload["description"]["type"] == "doc"


def test_custom_field_unmapped_loud_and_mapped():
    rec = Incident(title="x", custom_fields={"site": "pune"})
    with pytest.raises(UnsupportedField):
        denormalise(PROFILES["servicenow"], "incident", rec, for_create=True)
    payload, _ = denormalise(PROFILES["servicenow"], "incident", rec, for_create=True,
                             custom_field_map={"site": "u_site"})
    assert payload["u_site"] == "pune"


def test_zendesk_priority_scale_no_coercion():
    rec = Incident(title="x", priority=5)
    with pytest.raises(LossyConversion):
        denormalise(PROFILES["zendesk_employee"], "incident", rec, for_create=True)
    payload, _ = denormalise(PROFILES["zendesk_employee"], "incident",
                             Incident(title="x", priority=1), for_create=True)
    assert payload["priority"] == "urgent"


def test_freshservice_priority_inverted():
    rec, _ = normalise(PROFILES["freshservice"], "incident",
                       {"id": 1, "subject": "x", "status": 2, "priority": 4})
    assert rec.priority == 1 and rec.status == "new"


def test_change_fields():
    rec = Change(title="upgrade", status="authorize", risk="low", change_type="normal")
    payload, _ = denormalise(PROFILES["servicenow"], "change", rec, for_create=True)
    assert payload["risk"] == "low" and payload["type"] == "normal" and payload["state"] == "-3"


def test_person_unresolvable_loud():
    rec = Incident(title="x", assignee={"display": "Nobody"})
    with pytest.raises(ValidationFailed):
        denormalise(PROFILES["servicenow"], "incident", rec, for_create=True)
