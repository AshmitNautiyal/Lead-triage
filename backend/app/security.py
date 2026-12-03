"""SSRF guard: the server must never be tricked into calling private or internal addresses."""
import asyncio
import ipaddress
import socket
from urllib.parse import urlsplit


class UnsafeURL(ValueError):
    pass


def is_public_ip(ip: str) -> bool:
    addr = ipaddress.ip_address(ip.split("%")[0])
    mapped = getattr(addr, "ipv4_mapped", None)
    addr = mapped or addr
    return addr.is_global and not addr.is_multicast


async def assert_safe_url(url: str) -> None:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise UnsafeURL("only http/https URLs are allowed")
    if parts.username or parts.password:
        raise UnsafeURL("URLs with credentials are not allowed")
    if parts.port not in (None, 80, 443):
        raise UnsafeURL("only ports 80 and 443 are allowed")
    try:
        infos = await asyncio.wait_for(
            asyncio.get_running_loop().getaddrinfo(parts.hostname, None, type=socket.SOCK_STREAM), 5)
    except (OSError, UnicodeError, asyncio.TimeoutError) as e:
        raise UnsafeURL(f"cannot resolve host: {parts.hostname}") from e
    if not infos or not all(is_public_ip(i[4][0]) for i in infos):
        raise UnsafeURL("host resolves to a private or reserved address")
