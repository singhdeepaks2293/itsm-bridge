"""Instance config: operator-provisioned (file/env), secrets by reference only."""
from __future__ import annotations
import os
from dataclasses import dataclass, field
from typing import Any
from .errors import ValidationFailed
from .security import validate_base_url


@dataclass
class InstanceConfig:
    id: str
    vendor_key: str
    base_url: str = ""
    tenant: str = "default"
    auth_type: str = "api_key"  # api_key|basic|bearer|client_credentials|session|none
    secret_env: str | None = None       # env var NAME holding the secret, never the value in config files
    username_env: str | None = None
    username: str | None = None         # non-secret username may be literal
    token_url: str | None = None        # client_credentials
    client_id_env: str | None = None
    allow_write: bool = False
    allow_delete: bool = False
    allow_private: bool = False         # admin network policy for on-prem ITSM
    allowlist: list[str] = field(default_factory=list)
    dns_check: bool = True
    timeout_seconds: float = 30.0
    max_retries: int = 2
    write_rate_per_minute: int = 60
    concurrency_cap: int = 8
    trust_env: bool = True  # httpx proxy env; set false behind broken NO_PROXY/proxy envs
    field_mappings: dict[str, Any] = field(default_factory=dict)   # canonical->vendor overrides per entity
    custom_field_map: dict[str, str] = field(default_factory=dict)  # canonical custom -> vendor field
    dedupe_field: str | None = None     # provisioned vendor field for external_ref
    options: dict[str, Any] = field(default_factory=dict)          # adapter-specific (file path, generic endpoints...)

    def secret(self) -> str | None:
        return os.environ.get(self.secret_env) if self.secret_env else None

    def resolved_username(self) -> str | None:
        if self.username_env:
            return os.environ.get(self.username_env)
        return self.username

    def validate(self) -> "InstanceConfig":
        if not self.id or not self.vendor_key:
            raise ValidationFailed("instance id and vendor_key are required")
        if self.vendor_key not in ("mock", "file") :
            validate_base_url(self.base_url, allow_private=self.allow_private,
                              allowlist=self.allowlist or None, dns_check=self.dns_check)
        if self.allow_delete and not self.allow_write:
            raise ValidationFailed("allow_delete requires allow_write")
        return self

    @classmethod
    def from_dict(cls, d: dict) -> "InstanceConfig":
        known = {f for f in cls.__dataclass_fields__}
        unknown = set(d) - known
        if unknown:
            raise ValidationFailed(f"unknown instance config keys: {sorted(unknown)}")
        if any(k in d for k in ("password", "api_key", "secret", "token")):
            raise ValidationFailed("secrets must be by reference (secret_env), never literal in config")
        return cls(**d)


def load_instances(path: str | None = None) -> dict[str, InstanceConfig]:
    """Load operator instances from YAML/JSON file. Never from API callers."""
    import json
    path = path or os.environ.get("ITSM_BRIDGE_INSTANCES")
    if not path:
        return {}
    with open(path) as fh:
        text = fh.read()
    if path.endswith((".yaml", ".yml")):
        import yaml
        data = yaml.safe_load(text) or {}
    else:
        data = json.loads(text)
    items = data.get("instances", data) if isinstance(data, dict) else data
    out = {}
    for item in items:
        cfg = InstanceConfig.from_dict(item).validate()
        out[cfg.id] = cfg
    return out
