"""SSRF base_url policy. Instances are operator-provisioned only, never via API."""
from __future__ import annotations
import ipaddress
import socket
from urllib.parse import urlparse
from .errors import SSRFBlocked

_BLOCKED_NAMES = {"localhost", "metadata.google.internal", "metadata"}


def validate_base_url(base_url: str, *, allow_private: bool = False,
                      allowlist: list[str] | None = None, dns_check: bool = True,
                      resolver=None) -> str:
    if not base_url:
        raise SSRFBlocked("base_url is required")
    p = urlparse(base_url)
    if p.scheme not in ("https", "http"):
        raise SSRFBlocked(f"base_url scheme must be https (http only with allow_private), got {p.scheme!r}")
    if p.scheme == "http" and not allow_private:
        raise SSRFBlocked("plain http base_url requires admin allow_private network policy")
    if p.username or p.password:
        raise SSRFBlocked("credentials must not be embedded in base_url; use secret reference")
    host = (p.hostname or "").lower()
    if not host:
        raise SSRFBlocked("base_url has no host")
    if allowlist and host not in [a.lower() for a in allowlist]:
        raise SSRFBlocked(f"host {host} not in operator allowlist")
    if host in _BLOCKED_NAMES or host.endswith(".local") or host.endswith(".internal"):
        if not allow_private:
            raise SSRFBlocked(f"host {host} blocked (local/metadata name); admin allow_private required")
        return base_url.rstrip("/")
    ips: list[str] = []
    try:
        ipaddress.ip_address(host)
        ips = [host]
    except ValueError:
        if dns_check:
            try:
                infos = (resolver or socket.getaddrinfo)(host, p.port or 443, proto=socket.IPPROTO_TCP)
                ips = sorted({i[4][0] for i in infos})
            except Exception as exc:  # DNS failure is a hard stop when dns_check is on
                raise SSRFBlocked(f"DNS resolution failed for {host}: {exc}") from exc
    for raw in ips:
        ip = ipaddress.ip_address(raw)
        if (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast
                or ip.is_reserved or ip.is_unspecified):
            if not allow_private:
                raise SSRFBlocked(
                    f"host {host} resolves to non-public address {raw}; "
                    "blocked unless admin allow_private network policy (on-prem ITSM)")
    return base_url.rstrip("/")
