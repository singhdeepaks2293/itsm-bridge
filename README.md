# itsm-bridge

Python vendor ITSM adapter: **normalise ⇄ denormalise** incidents, problems,
changes, requests, approvals and more across ITSM products. Usable three ways:
**library** (`import itsm_bridge`), **API service** (FastAPI `/v1`), and
**CLI** (`itsmctl`), plus a read-only GUI viewer. Apache-2.0.

> **Honest status (v0.1.0):** 57 registry entries, 50 implemented
> adapters/profiles, 7 registry-only (incl. Microsoft SCSM `sdk_only` and
> adjacent MSP-PSA/support). **ServiceNow is live-verified** for the
> operations in the evidence section below (PDI, Brazil, 2026-12-16);
> every other adapter is **docs_synthetic** — built from vendor API
> documentation, contract-tested with synthetic fixtures.
> `production_auth=false` everywhere; a PDI pass is not production
> authorization. Registration ≠ implementation ≠ verification ≠
> production authorization.

## Live verification evidence — ServiceNow (2026-12-16)

Real PDI `dev459280.service-now.com` (Brazil), adapter Basic auth + Table
API. Full record: [docs/live-servicenow-pdi.md](docs/live-servicenow-pdi.md).

- Incident: list normalised (INC0000060 closed p3), dry-run exact payload,
  create **INC0010003** (new, priority 4 derived from impact 3 x urgency 3),
  get, internal work note, transition to `in_progress`, search by
  `external_ref`/correlation_id count=1.
- Change, all types: list (standard/emergency/normal), create
  **CHG0030004 normal**, **CHG0030005 standard**, **CHG0030006 emergency**,
  each read back with correct type/status/risk=low.
- Approval list (requested), problem list (resolved/closed/root_cause).
- Prerequisite: new PDIs need `snc_basic_auth_api_access` role or Basic
  auth returns 401 before password check.
- Bugs found live and fixed: `chg_model` must accompany change `type`,
  numeric risk choice mapping, problem states 101-108, `external_ref`
  search/dedupe, GET timeout retry.
- Server deployment (2026-12-16): Docker on the owner's LAN server,
  GUI/API on port 18090, instance `pdi-servicenow` configured; health ok,
  GUI 200 (ITSM Bridge Viewer, instances + capability matrix,
  ServiceNow `live_verified` shown), API list normalised, created
  INC0010004 + CHG0030007 normal / CHG0030008 standard /
  CHG0030009 emergency from the server deployment.

![ITSM Bridge Viewer GUI, ServiceNow live_verified](docs/assets/gui-servicenow.png)

- Not verified: delete, approval decide, attachments, catalog/request,
  OAuth, and every other vendor. `production_auth=false` everywhere.

## Quick start

```bash
python3 -m venv .venv && .venv/bin/pip install -e ".[api]"
.venv/bin/python -m pytest -q            # 105 tests
.venv/bin/itsmctl vendors                # registry census (JSON)
.venv/bin/itsmctl matrix                 # capability matrix (markdown)
.venv/bin/itsmctl discover --instance mock
ITSM_BRIDGE_API_KEY=dev-key .venv/bin/itsmctl serve --port 8080
# GUI:  http://127.0.0.1:8080/gui     API docs: http://127.0.0.1:8080/docs
curl -H "X-API-Key: dev-key" http://127.0.0.1:8080/v1/vendors
curl -H "X-API-Key: dev-key" -X POST http://127.0.0.1:8080/v1/instances/mock/incident \
  -H 'Content-Type: application/json' -d '{"record":{"title":"VPN down","priority":1}}'
```

Docker: `docker compose up --build` (GUI/API on :8080, mock instance included).

## Library use

```python
from itsm_bridge import ITSMClient, InstanceConfig, Incident
cfg = InstanceConfig(id="prod-sn", vendor_key="servicenow",
                     base_url="https://example.service-now.com",  # operator config, not code
                     auth_type="basic", username_env="SN_USER", secret_env="SN_PASS",
                     allow_write=False)  # read-only default
client = ITSMClient(cfg)
dry = client.create("incident", Incident(title="VPN down", impact=1, urgency=1), dry_run=True)
print(dry.payload)  # exact vendor payload that WOULD be sent; priority is derived on ServiceNow
```

Secrets are always by reference (`secret_env` = env var name), never in config
files, code, logs, or API responses. Instances are operator-provisioned from a
YAML/JSON file (`ITSM_BRIDGE_INSTANCES`, see `examples/instances.yaml`) —
there is deliberately **no create-instance API** (SSRF).

## Design rules (Plan v2, 3/3 reviewer agreed)

- Canonical Pydantic model + JSON Schema (`GET /v1/schemas`), instance-scoped
  URN `urn:itsm:<vendor>:<product>:<instance>:<tenant>:<entity>:<external_id>`.
- Per-entity lifecycles, transitions with required fields, terminal flags;
  never a blind status PATCH where the vendor has a transition operation.
- Owned-field minimal patch; PUT vendors (Freshservice/GLPI/TOPdesk) use
  read-modify-write or loud refusal — human edits are never nulled.
- Loss ledger on every normalise/denormalise; field classes
  written/read_only/derived/lossy/unsupported; lossy conversions refused
  unless `allow_lossy=true`. Raw vendor payload preserved for diagnosis,
  never replayed as a write.
- Read-only by default for **all** mutating ops; `allow_write` and
  `allow_delete` are separate opt-ins; `dry_run` on every mutating op returns
  the exact unsent payload (not a simulation of vendor business rules).
- Idempotency: at-least-once + dedupe-on-read via provisioned dedupe field;
  check-before-create is not atomic and the residual duplicate risk is stated.
- Approvals first-class (quorum/stages/delegation fields, idempotent decide
  with pre-state check, no impersonation by default).
- Search DSL capability-gated: unsupported predicate = typed error, never a
  silently broadened result set.
- SSRF: base_url allowlist, private/metadata blocked unless admin
  `allow_private` network policy (on-prem ITSM), DNS-rebinding check, no
  cross-host redirects, TLS verify always.
- Tenant/instance/operation API-key scopes, audit metadata sink (no secrets,
  no ticket bodies), rate cap, kill switch `ITSM_BRIDGE_KILL_SWITCH=1`.
- GUI is read-only and never renders ticket bodies as HTML (XSS).

## Entities

Incident, Problem, KnownError, Change, Release, Task, ServiceCatalog,
CatalogItem (+typed CatalogItemVariable), ServiceRequest (REQ), RequestedItem
(RITM), FulfillmentTask, Approval, JournalEntry (public vs internal),
Attachment (metadata/streaming reference), PersonRef (multi-key), Group,
Category, SLA (read), KnowledgeArticle (read), CIReference (external id only —
CMDB stays in netsot), Link.

## Capability matrix

Generated from registry + profiles (`itsmctl matrix`), not hand-maintained.

| Vendor | Product | Category | API | Implementation | Verification | Prod auth | Entities |
|---|---|---|---|---|---|---|---|
| ServiceNow | ITSM | enterprise | rest | deep | docs_synthetic | no | 10 |
| BMC | Helix ITSM | enterprise | rest | profile | docs_synthetic | no | 6 |
| BMC | AR System on-prem (Remedy) | enterprise | rest | profile | docs_synthetic | no | 4 |
| BMC | Remedyforce | enterprise | rest | profile | docs_synthetic | no | 4 |
| BMC | FootPrints | enterprise | rest | profile | docs_synthetic | no | 4 |
| BMC | Track-It! | enterprise | rest | profile | docs_synthetic | no | 2 |
| Ivanti | Neurons for ITSM | enterprise | rest | profile | docs_synthetic | no | 6 |
| Ivanti | Service Manager / HEAT on-prem | enterprise | rest | profile | docs_synthetic | no | 4 |
| Ivanti | Cherwell Service Management | enterprise | rest | profile | docs_synthetic | no | 4 |
| OpenText | SMAX | enterprise | rest | profile | docs_synthetic | no | 5 |
| OpenText | Service Manager | enterprise | rest | profile | docs_synthetic | no | 5 |
| Broadcom | CA Service Desk Manager | enterprise | rest | profile | docs_synthetic | no | 5 |
| IFS | assyst | enterprise | rest | profile | docs_synthetic | no | 4 |
| EasyVista | Service Manager | enterprise | rest | profile | docs_synthetic | no | 3 |
| Alemba | vFire / Service Manager | enterprise | rest | profile | docs_synthetic | no | 3 |
| Hornbill | Service Manager | enterprise | rest | profile | docs_synthetic | no | 3 |
| Agiloft | Service Management | enterprise | rest | profile | docs_synthetic | no | 3 |
| Efecte | Service Management | enterprise | rest | profile | docs_synthetic | no | 3 |
| Marval | MSM | enterprise | rest | profile | docs_synthetic | no | 3 |
| Microsoft | System Center Service Manager | enterprise | sdk_only | registry_only | none | no | 0 |
| IBM | Control Desk (Maximo) | enterprise | rest | profile | docs_synthetic | no | 4 |
| SAP | Cloud ALM / Solution Manager ChaRM | enterprise | rest | profile | docs_synthetic | no | 3 |
| Atlassian | Jira Service Management Cloud | saas | rest | deep | docs_synthetic | no | 6 |
| Atlassian | Jira Service Management Data Center | saas | rest | deep | docs_synthetic | no | 6 |
| Freshworks | Freshservice | saas | rest | deep | docs_synthetic | no | 5 |
| ManageEngine | ServiceDesk Plus Cloud | saas | rest | profile | docs_synthetic | no | 5 |
| ManageEngine | ServiceDesk Plus On-prem | saas | rest | profile | docs_synthetic | no | 4 |
| ManageEngine | ServiceDesk Plus MSP | saas | rest | profile | docs_synthetic | no | 3 |
| Zendesk | Employee Service | saas | rest | profile | docs_synthetic | no | 4 |
| Zendesk | Support | adjacent | rest | profile | docs_synthetic | no | 2 |
| SolarWinds | Service Desk | saas | rest | profile | docs_synthetic | no | 4 |
| SolarWinds | Web Help Desk | saas | rest | profile | docs_synthetic | no | 2 |
| SysAid | ITSM | saas | rest | profile | docs_synthetic | no | 4 |
| Halo | HaloITSM | saas | rest | profile | docs_synthetic | no | 4 |
| TOPdesk | ITSM | saas | rest | profile | docs_synthetic | no | 4 |
| InvGate | Service Management | saas | rest | profile | docs_synthetic | no | 3 |
| TeamDynamix | ITSM | saas | rest | profile | docs_synthetic | no | 4 |
| Xurrent | ITSM (4me) | saas | graphql | profile | docs_synthetic | no | 4 |
| GLPI Project | GLPI REST v2 | open_source | rest | deep | docs_synthetic | no | 6 |
| GLPI Project | GLPI legacy REST | open_source | rest | profile | docs_synthetic | no | 6 |
| Combodo | iTop | open_source | rest | profile | docs_synthetic | no | 4 |
| Zammad Foundation | Zammad | open_source | rest | profile | docs_synthetic | no | 3 |
| Znuny | Znuny | open_source | rest | deep | docs_synthetic | no | 2 |
| OTOBO | OTOBO | open_source | rest | profile | docs_synthetic | no | 2 |
| OTRS AG | OTRS | open_source | rest | profile | docs_synthetic | no | 2 |
| osTicket | osTicket | open_source | rest | partial | docs_synthetic | no | 1 |
| Best Practical | Request Tracker | open_source | rest | profile | docs_synthetic | no | 2 |
| Frappe | Helpdesk | open_source | rest | profile | docs_synthetic | no | 2 |
| itsm-bridge | Generic REST (YAML mapping) | generic | rest | experimental | docs_synthetic | no | 0 |
| itsm-bridge | File JSON/CSV | generic | rest | deep | docs_synthetic | no | 0 |
| itsm-bridge | Mock in-memory | generic | rest | deep | docs_synthetic | no | 0 |
| ConnectWise | Manage (MSP PSA) | adjacent | rest | registry_only | none | no | 0 |
| Datto | Autotask (MSP PSA) | adjacent | rest | registry_only | none | no | 0 |
| Halo | HaloPSA | adjacent | rest | registry_only | none | no | 0 |
| Freshworks | Freshdesk | adjacent | rest | registry_only | none | no | 0 |
| Zoho | Zoho Desk | adjacent | rest | registry_only | none | no | 0 |
| Salesforce | Service Cloud | adjacent | rest | registry_only | none | no | 0 |

## Docs

- `docs/replication-guide.md` — step-by-step simple guide to run and extend.
- `docs/vendors.md` — per-vendor auth/setup notes and honest limits.
- `examples/instances.yaml`, `examples/incident.json`, `examples/servicenow-raw.json`.

## Not in v1

Not an ITSM/workflow/CAB engine, no CMDB, no SLA engine, no notifications, no
AI triage, no migration tool, no OAuth 3LO lifecycle (interface only), no
durable webhook inbox (contract + signature verify is v1.1), no GDPR erasure.
