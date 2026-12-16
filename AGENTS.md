# AGENTS.md — itsm-bridge

Guidance for any AI agent or contributor. Keep this file under 200 lines.
Detail lives in `README.md`, `docs/vendors.md`, and
`docs/live-servicenow-pdi.md` — read them before changing adapters,
canonical models, or verification claims.

## What itsm-bridge is

Python vendor ITSM adapter: normalise ⇄ denormalise incidents, problems,
changes, requests, approvals and more across ITSM products. Usable as a
library (`import itsm_bridge`), an API service (FastAPI `/v1`), a CLI
(`itsmctl`), plus a read-only GUI viewer. Instances are
operator-provisioned; the consuming project owns workflow and authority.

## Repo map

- `src/itsm_bridge/models.py`, `urn.py` — canonical record models and
  identity/URN handling (raw + custom fields preserved).
- `src/itsm_bridge/registry.py`, `capability.py` — vendor registry and
  per-adapter capability/verification declarations.
- `src/itsm_bridge/adapters/` — deep adapters, profile adapters,
  generic (experimental), file/mock. One class/profile per product.
- `src/itsm_bridge/mapping.py`, `lifecycle.py` — normalise/denormalise
  mapping engine and lifecycle/state translation.
- `src/itsm_bridge/config.py`, `security.py`, `audit.py` — instance
  config (secrets by reference), security, audit.
- `src/itsm_bridge/service.py`, `cli.py` — FastAPI service + read-only
  GUI, and the `itsmctl` CLI.
- `examples/` — instance config and record payload examples.
- `docs/vendors.md` — registry census and provenance;
  `docs/live-servicenow-pdi.md` — live verification evidence;
  `docs/replication-guide.md` — step-by-step replication guide.
- `tests/` — core, adapter contract, mapping, and service tests.

## Build and test

```bash
python3 -m venv .venv && .venv/bin/pip install -e ".[api]"
.venv/bin/python -m pytest -q
.venv/bin/itsmctl vendors     # registry census (JSON)
.venv/bin/itsmctl matrix      # capability matrix (markdown)
docker compose up --build     # GUI/API on :8080, mock instance included
```

Python >= 3.11.

## Non-negotiable rules

1. **Registry ≠ implementation ≠ verification ≠ production
   authorization.** These four states are tracked separately per vendor,
   product, API surface, version, entity, and operation. A verified read
   does not imply verified writes. `production_auth=false` everywhere
   until the owner explicitly grants it per instance.
2. **docs_synthetic is read-only by default.** Adapters built from vendor
   documentation with synthetic fixtures must not write to real systems
   without explicit opt-in (`allow_write=True`) and live verification.
   Dry-run first: dry-run returns the exact vendor payload that would be
   sent.
3. **Real or honestly labelled.** Mock/file behaviour is never presented
   as a live vendor integration. Registry-only and `sdk_only` entries
   expose no fabricated operations.
4. **Capability matrix, loud failure.** Unsupported entity/operation/
   field/state combinations fail loudly — never silently drop, guess a
   state mapping, or fall back to another vendor/profile.
5. **Canonical ⇄ vendor, both directions proven.** Normalise changes
   need denormalise round-trip tests; raw payload and custom fields are
   preserved, unknown fields are not destroyed.
6. **Secrets by reference only.** Config carries env var names
   (`secret_env`), never values. Never hardcode, commit, log, or echo a
   credential; never return secrets in API responses. No hardcoded
   hosts, instance IDs, or choice values — operator config and mapping
   data drive behaviour.
7. **Idempotency on create.** External-reference/correlation search and
   dedupe before creating records, so retries do not duplicate tickets
   or changes.
8. **GUI is read-only.** The viewer never writes; writes go through the
   library/API with the gates above.

## Workflow

- Plan first; separate "verified" from "to verify" in every plan/report.
- Design changes the owner routes to reviewers need unanimous
  three-reviewer agreement before code.
- Parent verifies (full test suite + registry census/matrix) before
  push. Small logical commits; one change per commit.
- Live verification is recorded as evidence (instance type, operations
  exercised, record IDs, bugs found/fixed) in `docs/`, and the README
  honest-status section is updated in the same change.
- Document finished work step-by-step in simple language so the owner
  can replicate it.

## Deterministic hooks

Rules that must never break are enforced by `scripts/hooks/check.py`
(stdlib only, no network), not left to prose:

- `--staged` — blocks staged credential material (private keys, tokens,
  hardcoded password/secret assignments) and forbidden files
  (`.env`, `*.pass`, `*.pem`, `*.key`).
- `--docker-copy` — every Dockerfile COPY source must exist; embedded
  `include_str!` files (if any) must be in the COPY set.
- `--agents` — this file stays ≤200 lines; `CLAUDE.md` imports it.
- `--pretooluse` — Claude Code hook (`.claude/settings.json`): blocks
  commands that echo credentials or write `credential.helper` into
  `.git/config`; after edits it re-runs the COPY/AGENTS checks.

Install the git hook once per clone:
`git config core.hooksPath scripts/hooks`. Run manually any time:
`python3 scripts/hooks/check.py --all`.

## Gotchas

- ServiceNow is live-verified only for the operations listed in the
  README evidence section, on a PDI — that is not production
  authorization, and delete/approval-decide/attachments/catalog/OAuth
  remain unverified.
- ServiceNow: `chg_model` must accompany change `type`; risk is a
  numeric choice; problem states are 101–108; new PDIs need the
  `snc_basic_auth_api_access` role or Basic auth 401s before the
  password check. Priority is derived from impact × urgency.
- GET timeout retry exists for a reason — do not remove it, and do not
  add blind retries to writes (dedupe first, rule 7).
- Keep the registry census honest: counts in README/`docs/vendors.md`
  must match `itsmctl vendors` output after every registry change.
