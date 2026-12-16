"""itsm-bridge: vendor-neutral ITSM adapter. Normalise ⇄ denormalise.

Library + FastAPI service + CLI (itsmctl) + read-only GUI.
All vendor adapters are docs_synthetic in v0.1; production_auth=False.
"""
from .adapters import make_adapter
from .config import InstanceConfig, load_instances
from .mapping import denormalise, normalise
from .models import ENTITY_MODELS, Incident, Change, Problem, Approval
from .registry import REGISTRY, REGISTRY_BY_KEY, registry_summary
from .urn import encode_urn, parse_urn

__version__ = "0.1.0"
__all__ = ["make_adapter", "InstanceConfig", "load_instances", "normalise", "denormalise",
           "ENTITY_MODELS", "Incident", "Change", "Problem", "Approval",
           "REGISTRY", "REGISTRY_BY_KEY", "registry_summary", "encode_urn", "parse_urn", "__version__"]


class ITSMClient:
    """Thin convenience wrapper: one operator-provisioned instance."""

    def __init__(self, config: InstanceConfig, transport=None):
        self.adapter = make_adapter(config, transport=transport)

    def __getattr__(self, name):
        return getattr(self.adapter, name)
