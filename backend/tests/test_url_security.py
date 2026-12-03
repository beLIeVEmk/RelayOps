"""Unit tests for SSRF protection and webhook URL validation."""

import ipaddress

import pytest

from app.config import Settings
from app.core.exceptions import BadRequestException
from app.core.url_security import validate_webhook_url


async def _public_dns(_host: str, _port: int) -> list[ipaddress.IPv4Address | ipaddress.IPv6Address]:
    return [ipaddress.ip_address("93.184.216.34")]


async def _private_dns(_host: str, _port: int) -> list[ipaddress.IPv4Address | ipaddress.IPv6Address]:
    return [ipaddress.ip_address("10.0.0.12")]


async def _metadata_dns(_host: str, _port: int) -> list[ipaddress.IPv4Address | ipaddress.IPv6Address]:
    return [ipaddress.ip_address("169.254.169.254")]


@pytest.mark.asyncio
async def test_accepts_valid_public_https_url() -> None:
    """Valid public HTTPS URLs resolving to public IPs pass validation."""
    cfg = Settings(app_env="development", allow_local_webhook_urls=False)
    result = await validate_webhook_url(
        "  https://inventory.example.com/webhooks/orders  ",
        settings=cfg,
        resolver=_public_dns,
    )
    assert result == "https://inventory.example.com/webhooks/orders"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "bad_url",
    [
        "ftp://inventory.example.com/hook",
        "file:///etc/passwd",
        "https://user:pass@inventory.example.com/hook",
        "https:///missing-host",
        "http://localhost:9000/hook",
        "http://sub.localhost/hook",
        "https://service.internal/hook",
        "https://printer.local/hook",
        "http://127.0.0.1:8000/hook",
        "http://[::1]:8000/hook",
        "http://10.0.0.1/hook",
        "http://172.16.0.10/hook",
        "http://192.168.1.50/hook",
        "http://100.64.0.1/hook",
        "http://169.254.169.254/latest/meta-data/",
        "http://metadata.google.internal/computeMetadata/v1/",
    ],
)
async def test_rejects_unsafe_or_ssrf_urls(bad_url: str) -> None:
    """SSRF validator rejects private, loopback, metadata, local, and non-HTTP URLs."""
    cfg = Settings(app_env="development", allow_local_webhook_urls=False)
    with pytest.raises(BadRequestException) as exc_info:
        await validate_webhook_url(bad_url, settings=cfg, resolver=_public_dns)
    assert exc_info.value.code == "INVALID_WEBHOOK_URL"


@pytest.mark.asyncio
async def test_rejects_domain_resolving_to_private_or_metadata_ip() -> None:
    """Domains resolving via DNS to private or metadata IPs are blocked."""
    cfg = Settings(app_env="development", allow_local_webhook_urls=False)

    with pytest.raises(BadRequestException):
        await validate_webhook_url(
            "https://rebind.example.com/hook",
            settings=cfg,
            resolver=_private_dns,
        )

    with pytest.raises(BadRequestException):
        await validate_webhook_url(
            "https://rebind.example.com/hook",
            settings=cfg,
            resolver=_metadata_dns,
        )


@pytest.mark.asyncio
async def test_dev_local_bypass_allows_localhost_but_never_in_production() -> None:
    """Local bypass works only outside production and still blocks cloud metadata."""
    dev_cfg = Settings(app_env="development", allow_local_webhook_urls=True)
    allowed = await validate_webhook_url(
        "http://127.0.0.1:9000/webhooks",
        settings=dev_cfg,
        resolver=_public_dns,
    )
    assert allowed == "http://127.0.0.1:9000/webhooks"

    with pytest.raises(BadRequestException):
        await validate_webhook_url(
            "http://169.254.169.254/latest/meta-data/",
            settings=dev_cfg,
            resolver=_public_dns,
        )

    prod_cfg = Settings(app_env="production", allow_local_webhook_urls=True)
    assert prod_cfg.is_local_webhook_allowed is False
    with pytest.raises(BadRequestException):
        await validate_webhook_url(
            "http://127.0.0.1:9000/webhooks",
            settings=prod_cfg,
            resolver=_public_dns,
        )
    with pytest.raises(BadRequestException):
        await validate_webhook_url(
            "http://inventory.example.com/webhooks",
            settings=prod_cfg,
            resolver=_public_dns,
        )
