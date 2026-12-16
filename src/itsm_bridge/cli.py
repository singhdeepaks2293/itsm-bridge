"""itsmctl CLI: vendors, matrix, normalise, denormalise, discover, serve."""
from __future__ import annotations
import argparse
import json
import sys
from .adapters import make_adapter
from .adapters.profiles import PROFILES
from .capability import build_matrix, matrix_markdown
from .config import InstanceConfig, load_instances
from .mapping import denormalise, normalise
from .models import ENTITY_MODELS
from .registry import REGISTRY, registry_summary


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="itsmctl", description="itsm-bridge diagnostics CLI")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("vendors")
    sub.add_parser("matrix")
    for name in ("normalise", "denormalise"):
        s = sub.add_parser(name)
        s.add_argument("--vendor", required=True)
        s.add_argument("--entity", required=True)
        s.add_argument("--file", required=True, help="JSON file (vendor payload / canonical record)")
        s.add_argument("--allow-lossy", action="store_true")
    d = sub.add_parser("discover")
    d.add_argument("--instance", default="mock")
    d.add_argument("--instances-file")
    s = sub.add_parser("serve")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8080)
    args = p.parse_args(argv)

    if args.cmd == "vendors":
        print(json.dumps({"summary": registry_summary(),
                          "vendors": [e.to_dict() for e in REGISTRY]}, indent=2))
    elif args.cmd == "matrix":
        print(matrix_markdown(build_matrix(PROFILES)))
    elif args.cmd in ("normalise", "denormalise"):
        profile = PROFILES.get(args.vendor)
        if profile is None:
            print(f"no profile for {args.vendor!r} (registry-only/unknown)", file=sys.stderr)
            return 2
        with open(args.file) as fh:
            data = json.load(fh)
        if args.cmd == "normalise":
            rec, ledger = normalise(profile, args.entity, data, vendor=args.vendor, product=args.vendor)
            print(json.dumps({"record": rec.model_dump(mode="json"),
                              "loss_ledger": [e.to_dict() for e in ledger]}, indent=2))
        else:
            rec = ENTITY_MODELS[args.entity](**data)
            payload, ledger = denormalise(profile, args.entity, rec, for_create=True,
                                          allow_lossy=args.allow_lossy)
            print(json.dumps({"payload": payload, "loss_ledger": [e.to_dict() for e in ledger]}, indent=2))
    elif args.cmd == "discover":
        instances = load_instances(args.instances_file)
        cfg = instances.get(args.instance) or InstanceConfig(
            id="mock", vendor_key="mock", allow_write=True, dns_check=False)
        print(json.dumps(make_adapter(cfg).discover(), indent=2, default=str))
    elif args.cmd == "serve":
        import uvicorn
        uvicorn.run("itsm_bridge.service:app", host=args.host, port=args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
