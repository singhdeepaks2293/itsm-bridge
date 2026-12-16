# Replication guide (simple steps)

Think of itsm-bridge as a translator. Every ITSM tool speaks its own language.
You speak one simple language (canonical). The bridge translates both ways.

## Run it (5 minutes, mock only, no real ITSM needed)

1. `cd itsm-bridge`
2. `python3 -m venv .venv && .venv/bin/pip install -e ".[api]"`
3. `.venv/bin/python -m pytest -q` — expect `102 passed`.
4. `ITSM_BRIDGE_API_KEY=dev-key .venv/bin/itsmctl serve --port 8080`
5. Open `http://127.0.0.1:8080/gui` — you see all 57 registry entries.
6. Open `http://127.0.0.1:8080/docs` — try the API in the browser.
7. Create a mock ticket:
   `curl -H "X-API-Key: dev-key" -X POST http://127.0.0.1:8080/v1/instances/mock/incident -H 'Content-Type: application/json' -d '{"record":{"title":"VPN down"}}'`

## Translate without any server

```bash
.venv/bin/itsmctl normalise   --vendor servicenow --entity incident --file examples/servicenow-raw.json
.venv/bin/itsmctl denormalise --vendor servicenow --entity incident --file examples/incident.json
.venv/bin/itsmctl vendors   # who is registered
.venv/bin/itsmctl matrix    # capability matrix
```

Normalise = vendor language → simple language. Denormalise = simple → vendor.
The `loss_ledger` tells you exactly what was written, derived, read-only or lossy.

## Connect a real ITSM (when you have an instance)

1. Copy `examples/instances.yaml`, change `base_url`, keep secrets in env vars
   (`secret_env` is the NAME of the env var, never the password itself).
2. Keep `allow_write: false` first. Run discover + list + dry-run creates.
3. Check the dry-run payload against the vendor UI/docs.
4. Only then set `allow_write: true` (and `allow_delete` separately, if ever).
5. Live-test on disposable records first. That is M6 — until then the adapter
   is `docs_synthetic` and `production_auth=false`. Never claim otherwise.

## Add a new vendor

1. Add a registry entry in `src/itsm_bridge/registry.py` (honest api_surface/docs).
2. Add a profile in `src/itsm_bridge/adapters/profiles.py` (endpoint, fields,
   status map, update method). Deep behaviour = subclass in `deep.py`.
3. The parametrized contract smoke test picks it up automatically.
4. Fixtures must be your own synthetic data — never copy GPL/AGPL vendor code
   or real customer tickets.
