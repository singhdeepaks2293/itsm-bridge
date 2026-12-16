from ..config import InstanceConfig
from ..errors import UnsupportedOperation
from ..registry import REGISTRY_BY_KEY
from .deep import ADAPTER_CLASSES
from .file_generic import FileAdapter, GenericRestAdapter
from .mock import MockAdapter
from .profiles import PROFILES

ALL_ADAPTERS = {**ADAPTER_CLASSES, "mock": MockAdapter, "file": FileAdapter,
                "generic_rest": GenericRestAdapter}


def make_adapter(config: InstanceConfig, transport=None):
    entry = REGISTRY_BY_KEY.get(config.vendor_key)
    if entry is None:
        raise UnsupportedOperation(f"unknown vendor_key {config.vendor_key!r}; see registry",
                                   vendor=config.vendor_key)
    if entry.implementation_state == "registry_only":
        raise UnsupportedOperation(
            f"{entry.vendor} {entry.product} is registry-only ({entry.api_surface}); no adapter exists",
            vendor=config.vendor_key)
    cls = ALL_ADAPTERS[config.vendor_key]
    if config.vendor_key in ("mock", "file"):
        return cls(config)
    return cls(config, transport=transport)
