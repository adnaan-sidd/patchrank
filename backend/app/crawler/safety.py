import ipaddress, socket
from urllib.parse import urlsplit

class UnsafeURL(ValueError):
    pass

def check_url(url: str) -> str:
    """Allow only http(s) URLs that resolve to public addresses.
    Before public deployment also block private ranges at the network level,
    because DNS can change between this check and the request."""
    p = urlsplit(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise UnsafeURL(f"Unsupported URL: {url}")
    try:
        infos = socket.getaddrinfo(p.hostname, p.port or 443)
    except OSError:
        raise UnsafeURL(f"Cannot resolve: {p.hostname}")
    for info in infos:
        if not ipaddress.ip_address(info[4][0]).is_global:
            raise UnsafeURL(f"Non-public address: {p.hostname}")
    ips = [info[4][0] for info in infos]
    return next((ip for ip in ips if ":" not in ip), ips[0])  # prefer IPv4
