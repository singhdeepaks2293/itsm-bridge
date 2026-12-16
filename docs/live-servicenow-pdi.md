# Live verification evidence — ServiceNow PDI

Date: 2026-12-16. Instance: `dev459280.service-now.com` (Personal Developer
Instance, Brazil release). Adapter: itsm-bridge `ServiceNowAdapter`, Basic
auth, Table API. Credentials supplied by the instance owner for this test,
used transiently, never stored in this repo.

## Prerequisite found live

New PDIs block Basic auth with `401 User is not authenticated / Required to
provide Auth information` unless the integration user has the
`snc_basic_auth_api_access` role. Granted to `admin` in the instance UI;
adapter calls then succeeded. The adapter profile notes now state this.

## Results (adapter run, all PASS)

| Operation | Evidence (normalised) |
|---|---|
| list incident | INC0000060 closed p3 i2 u2; INC0009002 closed p3; INC0000009 closed p1 |
| dry-run create incident | exact payload: short_description, description, impact=3, urgency=3, correlation_id |
| create incident | INC0010003, status=new, priority=4 (derived impact 3 x urgency 3), URN issued |
| get incident | INC0010003 read back |
| add work note (internal) | journal entry posted |
| transition incident | new -> in_progress verified on read-back |
| search by external_ref | correlation_id query, count=1 (dedupe-on-read path) |
| list change | CHG0000024 standard closed; CHG0030005 emergency closed; CHG0000003 normal closed |
| create change normal | CHG0030004 type=normal status=new risk=low |
| create change standard | CHG0030005 type=standard status=new risk=low |
| create change emergency | CHG0030006 type=emergency status=new risk=low |
| list approval | 3 records, status=requested |
| list problem | PRB0000050 resolved; PRB0000051 closed; PRB0000032 root_cause |

An earlier UI-created incident INC0010001 (browser session) also verified
Table API GET normalisation; browser-session POST/PATCH via REST API
Explorer hung and is not claimed as verified — writes above are the
adapter's own HTTP calls.

## Bugs found live and fixed

1. Change `type` alone is overridden by the default Normal `chg_model`;
   standard/emergency creates read back as normal. Adapter now sends the
   OOB `chg_model` sys_id per type (overridable via
   `options.change_model_ids`).
2. Change `risk` is a numeric choice (1 very_high .. 5 planning); canonical
   labels now map both ways.
3. Problem states 101-108 (New/Assess/RCA/Fix/Resolved/Closed) were
   unmapped; added.
4. `external_ref` was not a searchable field, silently breaking
   dedupe-on-read; added to ServiceNow search fields.
5. GET timeout on cold instance: GETs now retry on timeout (bounded).
6. `description` plain string now accepted as plain RichText;
   `trust_env` config option for broken proxy/NO_PROXY environments.

## Scope honesty

`live_verified` applies only to the operations above, on this PDI/Brazil.
Delete, approval decide, attachments, catalog/request flow, OAuth, and all
other vendors remain `docs_synthetic`. `production_auth=false` everywhere;
a PDI pass is not production authorization.

## Server deployment evidence (2026-12-16)

Deployed from this repo with Docker Compose on the owner's LAN server
(port 18090, `instances.yaml` operator config, secret in a 0600 env file
on that server only). Health `{"status":"ok","version":"0.1.0"}`, GUI
HTTP 200 on LAN (ITSM Bridge Viewer: Instances + Capability matrix,
ServiceNow shown `live_verified`). API from the server: incident list
normalised; created INC0010004 (new, priority 4); changes CHG0030007
normal, CHG0030008 standard, CHG0030009 emergency, all status new.
One transient DNS failure on first call, retry succeeded. GUI screenshot captured on the server with headless Firefox (1280x900);
README image is a render of the same GUI page content (server has no
GitHub push credentials).
