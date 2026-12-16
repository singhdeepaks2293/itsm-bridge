"""Structured errors, RFC 9457 problem+json shape."""
from __future__ import annotations
from typing import Any


class ITSMError(Exception):
    code = "itsm_error"
    status = 500
    title = "ITSM bridge error"

    def __init__(self, detail: str, *, field: str | None = None, vendor: str | None = None,
                 entity: str | None = None, retryable: bool = False, extra: dict | None = None):
        super().__init__(detail)
        self.detail, self.field, self.vendor, self.entity = detail, field, vendor, entity
        self.retryable, self.extra = retryable, extra or {}

    def problem(self, correlation_id: str | None = None) -> dict[str, Any]:
        p: dict[str, Any] = {"type": f"urn:itsm-bridge:error:{self.code}", "title": self.title,
                             "status": self.status, "detail": self.detail, "code": self.code,
                             "retryable": self.retryable}
        if self.field:
            p["pointer"] = f"/{self.field.replace('.', '/')}"
        if self.vendor:
            p["vendor"] = self.vendor
        if self.entity:
            p["entity"] = self.entity
        if correlation_id:
            p["correlation_id"] = correlation_id
        p.update(self.extra)
        return p


class ValidationFailed(ITSMError):
    code, status, title = "validation_failed", 422, "Validation failed"


class UnsupportedOperation(ITSMError):
    code, status, title = "unsupported_operation", 501, "Unsupported operation"


class UnsupportedField(ITSMError):
    code, status, title = "unsupported_field", 422, "Unsupported field"


class LossyConversion(ITSMError):
    code, status, title = "lossy_conversion", 422, "Lossy conversion refused"


class IllegalTransition(ITSMError):
    code, status, title = "illegal_transition", 409, "Illegal transition"


class WriteNotAllowed(ITSMError):
    code, status, title = "write_not_allowed", 403, "Write not allowed"


class DeleteNotAllowed(ITSMError):
    code, status, title = "delete_not_allowed", 403, "Delete not allowed"


class SSRFBlocked(ITSMError):
    code, status, title = "ssrf_blocked", 400, "Base URL blocked by SSRF policy"


class VendorError(ITSMError):
    code, status, title = "vendor_error", 502, "Vendor API error"


class NotFound(ITSMError):
    code, status, title = "not_found", 404, "Not found"


class Conflict(ITSMError):
    code, status, title = "conflict", 409, "Conflict"


class AuthzDenied(ITSMError):
    code, status, title = "authz_denied", 403, "Not authorized for this instance/operation"


def redact(text: str, secrets: list[str] | None = None, limit: int = 500) -> str:
    out = text or ""
    for s in secrets or []:
        if s:
            out = out.replace(s, "***")
    return out[:limit]
