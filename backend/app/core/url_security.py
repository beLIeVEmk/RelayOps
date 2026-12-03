"""SSRF protection and URL validation for outbound webhook endpoints."""

import asyncio
import ipaddress
import socket
from collections.abc import Awaitable, Callable
from urllib.parse import urlsplit

from app.config import Settings, get_settings
from app.core.exceptions import BadRequestException

IpAddress = ipaddress.IPv4Address | ipaddress.IPv6Address

_CGNAT_NETWORK = ipaddress.ip_network("100.64.0.0/10")
_METADATA_HOSTS = {
    "metadata.google.internal",
    "metadata.goog",
    "169.254.169.254",
    "fd00:ec2::254",
}
_LOCAL_HOSTNAMES = {"localhost", "localhost.localdomain"}
_LOCAL_SUFFIXES = (".localhost", ".local", ".internal")

ResolverFn = Callable[[str, int], Awaitable[list[IpAddress]]]


def is_unsafe_ip(ip: IpAddress) -> bool:
    """Return True if an IP address is private, loopback, link-local, or otherwise restricted."""
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped

    if (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    ):
        return True

    if isinstance(ip, ipaddress.IPv4Address) and ip in _CGNAT_NETWORK:
        return True

    return False


def is_metadata_ip(ip: IpAddress) -> bool:
    """Return True if an IP belongs to cloud metadata link-local space."""
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return str(ip) in {"169.254.169.254", "fd00:ec2::254"} or ip.is_link_local


async def default_dns_resolver(hostname: str, port: int) -> list[IpAddress]:
    """Resolve hostname to unique IP addresses without blocking the event loop."""
    addr_info = await asyncio.to_thread(
        socket.getaddrinfo,
        hostname,
        port,
        type=socket.SOCK_STREAM,
    )
    ips: list[IpAddress] = []
    seen: set[str] = set()
    for _family, _socktype, _proto, _canonname, sockaddr in addr_info:
        raw_ip = sockaddr[0].split("%")[0]
        if raw_ip not in seen:
            seen.add(raw_ip)
            ips.append(ipaddress.ip_address(raw_ip))
    return ips


def _parse_ip_literal(hostname: str) -> IpAddress | None:
    try:
        return ipaddress.ip_address(hostname)
    except ValueError:
        return None


def _invalid_url(message: str) -> BadRequestException:
    return BadRequestException(message=message, code="INVALID_WEBHOOK_URL")


async def validate_webhook_url(
    raw_url: str,
    *,
    settings: Settings | None = None,
    resolver: ResolverFn | None = None,
    require_dns: bool | None = None,
) -> str:
    """Validate a webhook URL against scheme, syntax, and SSRF rules."""
    cfg = settings or get_settings()
    url = raw_url.strip()
    parsed = urlsplit(url)

    allowed_schemes = {"https"} if cfg.app_env == "production" else {"http", "https"}
    scheme = parsed.scheme.lower()
    if scheme not in allowed_schemes:
        expected = "https" if cfg.app_env == "production" else "http or https"
        raise _invalid_url(f"Webhook URL must use {expected}")

    if parsed.username or parsed.password:
        raise _invalid_url("Webhook URL must not contain embedded credentials")

    hostname = (parsed.hostname or "").rstrip(".").lower()
    if not hostname:
        raise _invalid_url("Webhook URL must include a valid hostname")

    try:
        port = parsed.port
    except ValueError as exc:
        raise _invalid_url("Webhook URL contains an invalid port") from exc
    effective_port = port or (443 if scheme == "https" else 80)

    if hostname in _METADATA_HOSTS:
        raise _invalid_url("Cloud metadata addresses are not allowed")

    allow_local = cfg.is_local_webhook_allowed
    if not allow_local and (
        hostname in _LOCAL_HOSTNAMES or hostname.endswith(_LOCAL_SUFFIXES)
    ):
        raise _invalid_url("Local or internal hostnames are not allowed")

    ip_literal = _parse_ip_literal(hostname)
    if ip_literal is not None:
        if is_metadata_ip(ip_literal):
            raise _invalid_url("Cloud metadata or link-local IP addresses are not allowed")
        if not allow_local and is_unsafe_ip(ip_literal):
            raise _invalid_url("Private, loopback, or reserved IP addresses are not allowed")
        return url

    dns_fn = resolver or default_dns_resolver
    must_resolve = (cfg.app_env == "production") if require_dns is None else require_dns
    try:
        resolved_ips = await dns_fn(hostname, effective_port)
    except (socket.gaierror, OSError) as exc:
        if must_resolve:
            raise _invalid_url("Webhook URL hostname could not be resolved") from exc
        return url

    if not resolved_ips and must_resolve:
        raise _invalid_url("Webhook URL hostname did not resolve to any IP address")

    for ip in resolved_ips:
        if is_metadata_ip(ip):
            raise _invalid_url("Webhook URL resolves to a blocked link-local or metadata address")
        if not allow_local and is_unsafe_ip(ip):
            raise _invalid_url("Webhook URL resolves to a blocked private or internal IP address")

    return url
