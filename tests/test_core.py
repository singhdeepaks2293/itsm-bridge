import pytest
from itsm_bridge import registry_summary
from itsm_bridge.adapters import ALL_ADAPTERS, make_adapter
from itsm_bridge.adapters.profiles import PROFILES
from itsm_bridge.capability import build_matrix, matrix_markdown
from itsm_bridge.config import InstanceConfig
from itsm_bridge.errors import SSRFBlocked, UnsupportedOperation
from itsm_bridge.lifecycle import validate_transition
from itsm_bridge.models import ENTITY_MODELS, Attachment, json_schemas
from itsm_bridge.registry import REGISTRY
from itsm_bridge.security import validate_base_url
from itsm_bridge.urn import encode_urn, parse_urn


def test_registry_counts_and_honesty():
    s = registry_summary()
    assert s["total"] == 57 and s["production_authorized"] == 0
    assert s["by_implementation"]["registry_only"] == 7
    assert all(not e.production_auth for e in REGISTRY)
    implemented = [e for e in REGISTRY if e.implementation_state != "registry_only"]
    assert len(implemented) == 50
    live = [e.key for e in implemented if e.verification_state == "live_verified"]
    assert live == ["servicenow"]  # PDI evidence docs/live-servicenow-pdi.md
    assert all(e.verification_state == "docs_synthetic" for e in implemented if e.key != "servicenow")


def test_every_implemented_has_adapter_and_profile_or_special():
    for e in REGISTRY:
        if e.implementation_state == "registry_only":
            assert e.key not in ALL_ADAPTERS
        else:
            assert e.key in ALL_ADAPTERS
            assert e.key in PROFILES or e.key in ("mock", "file", "generic_rest")


def test_registry_only_adapter_refused():
    with pytest.raises(UnsupportedOperation):
        make_adapter(InstanceConfig(id="x", vendor_key="microsoft_scsm", dns_check=False))


def test_urn_roundtrip_with_special_chars():
    urn = encode_urn("ServiceNow", "ITSM", "prod:1", "acme/eu", "incident", "a/b c")
    parts = parse_urn(urn)
    assert parts == {"vendor": "ServiceNow", "product": "ITSM", "instance": "prod:1",
                     "tenant": "acme/eu", "entity": "incident", "external_id": "a/b c"}


def test_urn_invalid():
    with pytest.raises(Exception):
        parse_urn("urn:itsm:only:two")


def test_all_entities_and_schema():
    for name in ["incident", "problem", "known_error", "change", "release", "task",
                 "service_catalog", "catalog_item", "service_request", "requested_item",
                 "fulfillment_task", "approval", "knowledge_article"]:
        assert name in ENTITY_MODELS
    schemas = json_schemas()
    assert schemas["schema_version"] == "1.0" and "incident" in schemas["entities"]


def test_attachment_filename_sanitised():
    assert Attachment(file_name="../../etc/passwd").file_name == "passwd"


def test_lifecycle_illegal_and_required():
    with pytest.raises(Exception) as e:
        validate_transition("incident", "closed", "in_progress", {})
    assert "terminal" in str(e.value)
    with pytest.raises(Exception) as e:
        validate_transition("incident", "in_progress", "resolved", {})
    assert "closure_code" in str(e.value)
    validate_transition("incident", "in_progress", "resolved",
                        {"closure_code": "solved", "closure_notes": "fixed"})
    with pytest.raises(Exception):
        validate_transition("change", "new", "implement", {})


@pytest.mark.parametrize("url", [
    "https://169.254.169.254/latest/meta-data", "https://10.0.0.5", "https://192.168.1.18",
    "https://127.0.0.1", "https://localhost", "http://example.com",
    "https://user:pass@example.com", "ftp://example.com"])
def test_ssrf_blocked(url):
    with pytest.raises(SSRFBlocked):
        validate_base_url(url, dns_check=False)


def test_ssrf_allow_private_admin_policy():
    assert validate_base_url("http://192.168.1.18:8080", allow_private=True, dns_check=False)


def test_ssrf_allowlist_and_dns_rebinding():
    with pytest.raises(SSRFBlocked):
        validate_base_url("https://evil.example", allowlist=["itsm.example"], dns_check=False)
    def resolver(host, port, proto=None):
        return [(2, 1, 6, "", ("10.1.2.3", port))]
    with pytest.raises(SSRFBlocked):
        validate_base_url("https://itsm.example", resolver=resolver)


def test_matrix_generated():
    rows = build_matrix(PROFILES, evidence={"servicenow": {"incident": {"create": "pass"}}})
    assert len(rows) == 57
    sn = [r for r in rows if r["key"] == "servicenow"][0]
    assert sn["evidence"]["incident"]["create"] == "pass"
    assert sn["production_auth"] is False and "incident" in sn["entities"]
    assert "ServiceNow" in matrix_markdown(rows)


def test_config_secret_literal_refused():
    with pytest.raises(Exception):
        InstanceConfig.from_dict({"id": "a", "vendor_key": "mock", "password": "x"})


def test_richtext_accepts_plain_string():
    from itsm_bridge.models import Incident
    i = Incident(title="x", description="hello")
    assert i.description.format == "plain" and i.description.body == "hello"


def test_trust_env_config_option():
    from itsm_bridge.config import InstanceConfig
    c = InstanceConfig(id="x", vendor_key="mock", trust_env=False)
    assert c.trust_env is False
