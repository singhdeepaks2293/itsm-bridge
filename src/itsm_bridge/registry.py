"""Census registry: one entry per product/API surface.

Four separate states per entry: registration (in this census) != implementation
(adapter/profile exists) != verification (docs_synthetic/captured/live_verified)
!= production authorization (default False everywhere; only a verified instance
with operator sign-off may flip it, in instance config, never in code).
No live instance was available for v0.1: every implemented adapter is
docs_synthetic, captured=none, production_auth=False.
"""
from __future__ import annotations
from dataclasses import asdict, dataclass, field

RETRIEVED = "2026-12-16"


@dataclass
class RegistryEntry:
    key: str
    vendor: str
    product: str
    category: str  # enterprise|sass|open_source|generic|adjacent
    api_surface: str = "rest"  # rest|graphql|soap|xmlrpc|sdk_only|email_only|none
    docs: str = "docs_public"  # docs_public|docs_restricted
    deployment: str = "cloud"
    auth: str = "api_key"
    api_version: str = ""
    rate_limits: str = "vendor/instance dependent"
    doc_url: str = ""
    retrieved: str = RETRIEVED
    implementation_state: str = "profile"  # deep|profile|partial|experimental|registry_only
    verification_state: str = "docs_synthetic"  # docs_synthetic|captured|live_verified|none
    production_auth: bool = False
    notes: str = ""

    def to_dict(self):
        return asdict(self)


def _e(key, vendor, product, cat, **kw):
    return RegistryEntry(key, vendor, product, cat, **kw)


REGISTRY: list[RegistryEntry] = [
    # ---- Enterprise ----
    _e("servicenow", "ServiceNow", "ITSM", "enterprise", auth="basic|oauth2_client_credentials",
       api_version="Table API /api/now", doc_url="https://developer.servicenow.com", implementation_state="deep",
       verification_state="live_verified",
       notes="live-verified 2026-12-16 on PDI Brazil (docs/live-servicenow-pdi.md): incident list/create/get/worknote/transition/search, change list + create normal/standard/emergency, approval/problem list; delete/approval-decide/catalog still docs_synthetic; priority derived"),
    _e("bmc_helix", "BMC", "Helix ITSM", "enterprise", auth="bearer_ar_jwt", api_version="AR System REST v1",
       doc_url="https://docs.bmc.com", notes="interface forms HPD:IncidentInterface_Create, z1D_Action"),
    _e("bmc_ar_onprem", "BMC", "AR System on-prem (Remedy)", "enterprise", deployment="onprem",
       auth="bearer_ar_jwt", api_version="AR System REST v1", doc_url="https://docs.bmc.com"),
    _e("bmc_remedyforce", "BMC", "Remedyforce", "enterprise", auth="oauth2_client_credentials",
       api_version="Salesforce REST", doc_url="https://docs.bmc.com", notes="Salesforce-based, not Helix/AR"),
    _e("bmc_footprints", "BMC", "FootPrints", "enterprise", deployment="cloud|onprem", auth="api_key",
       doc_url="https://docs.bmc.com"),
    _e("bmc_trackit", "BMC", "Track-It!", "enterprise", deployment="onprem", auth="api_key", doc_url="https://docs.bmc.com"),
    _e("ivanti_neurons", "Ivanti", "Neurons for ITSM", "enterprise", auth="api_key|session",
       api_version="OData /api/odata/businessobject", doc_url="https://help.ivanti.com"),
    _e("ivanti_heat", "Ivanti", "Service Manager / HEAT on-prem", "enterprise", deployment="onprem",
       auth="api_key|session", api_version="OData businessobject", doc_url="https://help.ivanti.com"),
    _e("cherwell", "Ivanti", "Cherwell Service Management", "enterprise", deployment="cloud|onprem",
       auth="oauth2_client_credentials", api_version="Cherwell REST v1", doc_url="https://help.ivanti.com",
       notes="legacy; business objects"),
    _e("opentext_smax", "OpenText", "SMAX", "enterprise", auth="session_lwsso", api_version="SMAX REST",
       doc_url="https://docs.microfocus.com"),
    _e("opentext_sm", "OpenText", "Service Manager", "enterprise", deployment="onprem", auth="basic",
       api_version="SM REST /SM/9/rest", doc_url="https://docs.microfocus.com"),
    _e("broadcom_ca_sdm", "Broadcom", "CA Service Desk Manager", "enterprise", deployment="onprem",
       auth="basic|api_key", api_version="CA SDM REST", doc_url="https://techdocs.broadcom.com"),
    _e("ifs_assyst", "IFS", "assyst", "enterprise", deployment="cloud|onprem", auth="basic|oauth2_client_credentials",
       api_version="assyst REST", doc_url="https://wiki.axiossystems.com"),
    _e("easyvista", "EasyVista", "Service Manager", "enterprise", auth="api_key", doc_url="https://doc.easyvista.com"),
    _e("alemba", "Alemba", "vFire / Service Manager", "enterprise", deployment="cloud|onprem", auth="api_key",
       doc_url="https://alemba.com"),
    _e("hornbill", "Hornbill", "Service Manager", "enterprise", auth="api_key", api_version="Hornbill XMLMC/REST",
       doc_url="https://wiki.hornbill.com"),
    _e("agiloft", "Agiloft", "Service Management", "enterprise", auth="oauth2_client_credentials",
       api_version="Agiloft REST", doc_url="https://wiki.agiloft.com"),
    _e("efecte", "Efecte", "Service Management", "enterprise", auth="api_key", doc_url="https://docs.efecte.com"),
    _e("marval_msm", "Marval", "MSM", "enterprise", deployment="cloud|onprem", auth="api_key", doc_url="https://marval.co.uk"),
    _e("microsoft_scsm", "Microsoft", "System Center Service Manager", "enterprise", deployment="onprem",
       api_surface="sdk_only", auth="windows|sdk", implementation_state="registry_only", verification_state="none",
       notes="no native REST; .NET SDK/PowerShell only. Registry only, no adapter."),
    _e("ibm_control_desk", "IBM", "Control Desk (Maximo)", "enterprise", deployment="cloud|onprem",
       auth="api_key|basic", api_version="Maximo REST/OSLC", doc_url="https://www.ibm.com/docs"),
    _e("sap_cloud_alm", "SAP", "Cloud ALM / Solution Manager ChaRM", "enterprise", auth="oauth2_client_credentials",
       api_version="SAP Cloud ALM REST", doc_url="https://help.sap.com"),
    # ---- SaaS ----
    _e("jsm_cloud", "Atlassian", "Jira Service Management Cloud", "saas", auth="basic_api_token|oauth2",
       api_version="servicedeskapi + Jira REST v3 (ADF)", doc_url="https://developer.atlassian.com",
       implementation_state="deep", notes="request/approval/SLA; accountId people; ADF rich text"),
    _e("jsm_dc", "Atlassian", "Jira Service Management Data Center", "saas", deployment="onprem",
       auth="bearer_pat|basic", api_version="servicedeskapi + Jira REST v2", doc_url="https://developer.atlassian.com",
       implementation_state="deep", notes="separate profile: v2, wiki/plain text, username people"),
    _e("freshservice", "Freshworks", "Freshservice", "saas", auth="basic_api_key", api_version="REST v2",
       doc_url="https://api.freshservice.com", implementation_state="deep",
       notes="tickets/problems/changes; PUT-style update, clobber protection applies"),
    _e("manageengine_sdp_cloud", "ManageEngine", "ServiceDesk Plus Cloud", "saas", auth="api_key",
       api_version="REST v3", doc_url="https://www.manageengine.com/products/service-desk/api"),
    _e("manageengine_sdp_onprem", "ManageEngine", "ServiceDesk Plus On-prem", "saas", deployment="onprem",
       auth="api_key", api_version="REST v3", doc_url="https://www.manageengine.com/products/service-desk/api"),
    _e("manageengine_sdp_msp", "ManageEngine", "ServiceDesk Plus MSP", "saas", deployment="cloud|onprem",
       auth="api_key", api_version="REST v3", doc_url="https://www.manageengine.com/products/service-desk/api"),
    _e("zendesk_employee", "Zendesk", "Employee Service", "saas", auth="basic_api_token|oauth2",
       api_version="Support REST v2", doc_url="https://developer.zendesk.com", notes="4-level priority"),
    _e("zendesk_support", "Zendesk", "Support", "adjacent", auth="basic_api_token|oauth2",
       api_version="Support REST v2", doc_url="https://developer.zendesk.com",
       notes="customer support adjacent; profile exists, canonical ITSM use is operator decision"),
    _e("solarwinds_service_desk", "SolarWinds", "Service Desk", "saas", auth="bearer", api_version="REST v1",
       doc_url="https://apidocs.solarwinds.com", notes="API access plan-gated on vendor side"),
    _e("solarwinds_whd", "SolarWinds", "Web Help Desk", "saas", deployment="onprem", auth="api_key",
       api_version="WHD REST", doc_url="https://documentation.solarwinds.com"),
    _e("sysaid", "SysAid", "ITSM", "saas", deployment="cloud|onprem", auth="basic|api_key",
       api_version="SysAid REST", doc_url="https://documentation.sysaid.com"),
    _e("halo_itsm", "Halo", "HaloITSM", "saas", auth="oauth2_client_credentials", api_version="Halo REST",
       doc_url="https://haloitsm.com"),
    _e("topdesk", "TOPdesk", "ITSM", "saas", deployment="cloud|onprem", auth="basic_app_password",
       api_version="TOPdesk REST v1", doc_url="https://developers.topdesk.com", notes="PUT-style partial updates"),
    _e("invgate", "InvGate", "Service Management", "saas", deployment="cloud|onprem", auth="api_key",
       doc_url="https://invgate.com"),
    _e("teamdynamix", "TeamDynamix", "ITSM", "saas", auth="bearer", api_version="TDX Web API",
       doc_url="https://solutions.teamdynamix.com"),
    _e("xurrent", "Xurrent", "ITSM (4me)", "saas", api_surface="graphql", auth="oauth2_client_credentials|bearer",
       api_version="GraphQL + REST", doc_url="https://developer.xurrent.com",
       notes="GraphQL-first; REST profile + GraphQL query builder"),
    # ---- Open source ----
    _e("glpi", "GLPI Project", "GLPI REST v2", "open_source", deployment="onprem|cloud", auth="session_token|oauth2",
       api_version="High-level REST API v2", doc_url="https://glpi-project.org", implementation_state="deep",
       notes="session auth + PUT update: read-modify-write clobber protection is the awkward case"),
    _e("glpi_legacy", "GLPI Project", "GLPI legacy REST", "open_source", deployment="onprem", auth="session_token",
       api_version="apirest.php", doc_url="https://glpi-project.org", implementation_state="profile"),
    _e("itop", "Combodo", "iTop", "open_source", deployment="onprem|cloud", auth="basic|token",
       api_version="REST/JSON services", doc_url="https://www.itophub.io"),
    _e("zammad", "Zammad Foundation", "Zammad", "open_source", deployment="onprem|cloud", auth="bearer|basic",
       api_version="REST v1", doc_url="https://docs.zammad.org"),
    _e("znuny", "Znuny", "Znuny", "open_source", deployment="onprem", auth="basic|session",
       api_version="GenericInterface (admin-configured ops)", doc_url="https://doc.znuny.org",
       implementation_state="deep", notes="no fixed REST surface; discover detects configured operations"),
    _e("otobo", "OTOBO", "OTOBO", "open_source", deployment="onprem", auth="basic|session",
       api_version="GenericInterface", doc_url="https://doc.otobo.org"),
    _e("otrs", "OTRS AG", "OTRS", "open_source", deployment="onprem|cloud", auth="basic|session",
       api_version="GenericInterface", doc_url="https://doc.otrs.com"),
    _e("osticket", "osTicket", "osTicket", "open_source", deployment="onprem", auth="api_key",
       api_version="ticket-create API only", doc_url="https://docs.osticket.com", implementation_state="partial",
       notes="no general official REST API; create-only partial, everything else loud unsupported"),
    _e("request_tracker", "Best Practical", "Request Tracker", "open_source", deployment="onprem",
       auth="bearer|basic", api_version="REST2", doc_url="https://docs.bestpractical.com"),
    _e("frappe_helpdesk", "Frappe", "Helpdesk", "open_source", deployment="onprem|cloud", auth="api_key_secret",
       api_version="Frappe REST", doc_url="https://docs.frappe.io"),
    # ---- Generic ----
    _e("generic_rest", "itsm-bridge", "Generic REST (YAML mapping)", "generic", auth="configurable",
       implementation_state="experimental", notes="flat CRUD only; refuses transitions/approvals/journals/attachments"),
    _e("file", "itsm-bridge", "File JSON/CSV", "generic", deployment="local", auth="none",
       implementation_state="deep"),
    _e("mock", "itsm-bridge", "Mock in-memory", "generic", deployment="local", auth="none",
       implementation_state="deep", verification_state="docs_synthetic"),
    # ---- Adjacent, registered only ----
    _e("connectwise_manage", "ConnectWise", "Manage (MSP PSA)", "adjacent", implementation_state="registry_only",
       verification_state="none", notes="MSP PSA adjacent, registered only v1"),
    _e("datto_autotask", "Datto", "Autotask (MSP PSA)", "adjacent", implementation_state="registry_only",
       verification_state="none"),
    _e("halo_psa", "Halo", "HaloPSA", "adjacent", implementation_state="registry_only", verification_state="none"),
    _e("freshdesk", "Freshworks", "Freshdesk", "adjacent", implementation_state="registry_only",
       verification_state="none", notes="customer support adjacent"),
    _e("zoho_desk", "Zoho", "Zoho Desk", "adjacent", implementation_state="registry_only", verification_state="none"),
    _e("salesforce_service_cloud", "Salesforce", "Service Cloud", "adjacent",
       implementation_state="registry_only", verification_state="none"),
]

REGISTRY_BY_KEY = {e.key: e for e in REGISTRY}


def registry_summary() -> dict:
    from collections import Counter
    return {"total": len(REGISTRY),
            "by_category": dict(Counter(e.category for e in REGISTRY)),
            "by_implementation": dict(Counter(e.implementation_state for e in REGISTRY)),
            "by_verification": dict(Counter(e.verification_state for e in REGISTRY)),
            "production_authorized": sum(1 for e in REGISTRY if e.production_auth)}
