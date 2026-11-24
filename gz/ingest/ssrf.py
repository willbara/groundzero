"""SSRF guard for user-supplied URLs (feeds, article pages).

Every request, including each redirect hop, is checked: the host is resolved and every address must be
public. Loopback, link-local (incl. 169.254.169.254 cloud metadata), unspecified, multicast and reserved
addresses are always refused. Private LAN ranges are refused unless listed in
`ingest.allow_private_cidrs` (a homelab legitimately has local feeds).

Known limit: the check resolves the name, then httpx resolves it again to connect, so a DNS answer that
changes in between (rebinding) is not caught. Acceptable for a single-user, localhost-bound service.
"""
from __future__ import annotations

import asyncio
import ipaddress
import socket
from collections.abc import Awaitable, Callable, Iterable
from urllib.parse import urlsplit

import httpx

IP = ipaddress.IPv4Address | ipaddress.IPv6Address
Resolver = Callable[[str, int], Awaitable[list[str]]]

ALWAYS_BLOCKED = [ipaddress.ip_network(n) for n in (
    "0.0.0.0/8", "127.0.0.0/8", "169.254.0.0/16", "224.0.0.0/4", "240.0.0.0/4", "255.255.255.255/32",
    "100.100.100.200/32",  # Alibaba metadata
    "::/128", "::1/128", "fe80::/10", "ff00::/8", "fd00:ec2::254/128",  # AWS IPv6 metadata
)]
PRIVATE = [ipaddress.ip_network(n) for n in (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10", "fc00::/7",
)]
METADATA_HOSTS = {"metadata.google.internal", "metadata", "instance-data", "instance-data.ec2.internal"}


class UnsafeURL(ValueError):
    pass


async def system_resolver(host: str, port: int) -> list[str]:
    infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return sorted({i[4][0] for i in infos})


class Guard:
    def __init__(self, allow_cidrs: Iterable[str] = (), resolver: Resolver | None = None):
        self.allow = [ipaddress.ip_network(c, strict=False) for c in allow_cidrs]
        self.resolver = resolver or system_resolver

    def check_ip(self, ip: IP) -> None:
        if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        if any(ip in n for n in ALWAYS_BLOCKED):
            raise UnsafeURL(f"address {ip} is loopback, link-local, metadata or reserved")
        if any(ip in n for n in PRIVATE) and not any(ip in n for n in self.allow):
            raise UnsafeURL(f"address {ip} is a private network (allow it in ingest.allow_private_cidrs)")

    async def check(self, url: str | httpx.URL) -> None:
        parts = urlsplit(str(url))
        if parts.scheme not in ("http", "https"):
            raise UnsafeURL("only http and https URLs are allowed")
        host = (parts.hostname or "").rstrip(".").lower()
        if not host:
            raise UnsafeURL("URL has no host")
        if host in METADATA_HOSTS or host == "localhost" or host.endswith(".localhost"):
            raise UnsafeURL(f"host {host} is not allowed")
        port = parts.port or (443 if parts.scheme == "https" else 80)
        try:
            addrs = [ipaddress.ip_address(host)]
        except ValueError:
            try:
                addrs = [ipaddress.ip_address(a.split("%")[0]) for a in await self.resolver(host, port)]
            except OSError as e:
                raise UnsafeURL(f"cannot resolve {host}: {e}") from e
        if not addrs:
            raise UnsafeURL(f"{host} has no addresses")
        for ip in addrs:
            self.check_ip(ip)

    def client(self, **kw) -> httpx.AsyncClient:
        """An AsyncClient that checks every request (and redirect hop) against this guard."""
        async def hook(request: httpx.Request):
            await self.check(request.url)

        hooks = kw.pop("event_hooks", {})
        hooks.setdefault("request", []).insert(0, hook)
        return httpx.AsyncClient(event_hooks=hooks, **kw)
