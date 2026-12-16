# Per-vendor notes (docs_synthetic, retrieved 2026-12-16)

All adapters: read-only default, dry-run preview, loss ledger, loud unsupported.
None is live-verified yet (M6). Production writes need operator sign-off per instance.

## Deep adapters
- **ServiceNow** — Table API (`/api/now/table/{incident,change_request,problem,sysapproval_approver,...}`),
  basic/OAuth client-credentials, `sysparm_query` search, priority **derived**
  from impact×urgency (never written), comments via `sys_journal_field`
  (public `comments` vs internal `work_notes`), dedupe via `correlation_id`.
  Needs `itil`-class roles; ACL-hidden fields are refused on write-back.
- **Jira Service Management Cloud** — `servicedeskapi` request/approval/SLA,
  Jira REST v3 transitions, ADF rich text, `accountId` people. Create requires
  `options.service_desk_id` + `request_type_id` (loud if missing).
- **JSM Data Center** — separate profile: REST v2, plain/wiki text, username people.
- **Freshservice** — REST v2 tickets/problems/changes, API-key basic auth,
  priority scale inverted (4=urgent), PUT-style update → read-modify-write.
- **GLPI** — session-token auth (`initSession`), PUT update → read-modify-write
  clobber protection, soft delete (trash vs purge). Legacy `apirest.php` profile separate.
- **Znuny** — GenericInterface is admin-configured; discover reports the
  configured webservice name. Verify operations on the instance before writes.
- **Xurrent** — GraphQL-first; REST profile + `graphql_query()` builder.

## Profile adapters (shared REST engine + per-vendor profile)
BMC Helix/AR on-prem (AR forms, `z1D_Action` create path is profile-level),
Remedyforce (Salesforce REST), FootPrints, Track-It!, Ivanti Neurons/HEAT
(OData businessobject), Cherwell (business objects), OpenText SMAX (LWSSO
session) / Service Manager (`/SM/9/rest`), Broadcom CA SDM, IFS assyst,
EasyVista, Alemba, Hornbill, Agiloft, Efecte, Marval MSM, IBM Control Desk
(Maximo REST/OSLC), SAP Cloud ALM, ManageEngine SDP Cloud/On-prem/MSP (REST v3),
Zendesk Employee Service/Support (4-level priority, soft delete),
SolarWinds Service Desk (API plan-gated) / Web Help Desk, SysAid, HaloITSM,
TOPdesk (PUT), InvGate, TeamDynamix, iTop (REST/JSON envelope), Zammad,
OTOBO, OTRS AG (GenericInterface), Request Tracker (REST2), Frappe Helpdesk.
Endpoint/field names follow public docs; customised tenants override via
instance `field_mappings`/`custom_field_map`. Verify with dry-run first.

## Partial / experimental / registry-only
- **osTicket** — create-only official API; delete/search/etc loud unsupported.
- **Generic-REST** — experimental flat CRUD from YAML mapping; refuses
  transitions/approvals/journals/attachments inference.
- **File JSON/CSV, Mock** — full canonical behaviour for tests/demos/import.
- **Microsoft SCSM** — `sdk_only`, no native REST: registry only, no adapter.
- **Adjacent** (ConnectWise, Autotask, HaloPSA, Freshdesk, Zoho Desk,
  Salesforce Service Cloud) — registered only in v1, no canonical contamination.

## Auth summary
API key / basic / bearer / OAuth2 client-credentials / session (ephemeral).
OAuth 3LO lifecycle is v1.1. Secrets by env reference only.
