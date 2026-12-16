"""Audit sink: metadata only. Never secrets, ticket bodies, or attachment content."""
from __future__ import annotations
import json
import threading
import time
from dataclasses import asdict, dataclass, field


@dataclass
class AuditEvent:
    actor: str
    tenant: str
    instance: str
    operation: str
    entity: str | None = None
    urn: str | None = None
    field_names: list[str] = field(default_factory=list)
    dry_run: bool = False
    result: str = "accepted"  # rejected_before|sent_unknown|vendor_rejected|accepted|verify_failed
    correlation_id: str | None = None
    ts: float = field(default_factory=time.time)


class AuditSink:
    def __init__(self, path: str | None = None):
        self.path, self.events, self._lock = path, [], threading.Lock()

    def record(self, event: AuditEvent) -> None:
        with self._lock:
            self.events.append(event)
            if self.path:
                with open(self.path, "a") as fh:
                    fh.write(json.dumps(asdict(event)) + "\n")

    def list(self, limit: int = 100) -> list[dict]:
        return [asdict(e) for e in self.events[-limit:]]
