from collections import deque
from urllib.parse import urljoin, urldefrag, urlsplit
from urllib.robotparser import RobotFileParser
import httpx
from bs4 import BeautifulSoup
from .safety import check_url, UnsafeURL

AGENT = "PatchRankBot/0.1"
MAX_BYTES = 2_000_000

def fetch(client, url, checker=check_url):
    """GET with every redirect re-checked and the body size capped."""
    for _ in range(5):
        ip = checker(url)
        target, headers, extensions = httpx.URL(url), {}, {}
        if ip:
            headers = {"Host": target.netloc.decode(), "Connection": "close"}
            extensions = {"sni_hostname": target.host}  # certificate still checked
            target = target.copy_with(host=ip)
        with client.stream("GET", target, headers=headers, extensions=extensions) as r:
            if r.is_redirect:
                url = urljoin(url, r.headers.get("location", ""))
                continue
            body = b""
            for chunk in r.iter_bytes():
                body += chunk
                if len(body) > MAX_BYTES:
                    break
            return url, r.status_code, r.headers.get("content-type", ""), body[:MAX_BYTES]
    raise UnsafeURL(f"Too many redirects: {url}")

def crawl(start, max_pages=25, client=None, checker=check_url):
    client = client or httpx.Client(timeout=10, headers={"User-Agent": AGENT})
    if "://" not in start:
        start = "https://" + start
    start, status, ctype, body = fetch(client, start, checker)
    host = urlsplit(start).netloc
    robots = RobotFileParser()
    try:
        _, code, _, txt = fetch(client, urljoin(start, "/robots.txt"), checker)
        robots.parse(txt.decode("utf-8", "replace").splitlines() if code == 200 else [])
    except (httpx.HTTPError, UnsafeURL):
        robots.parse([])
    queue, seen, pages = deque([start]), {start}, []
    while queue and len(pages) < max_pages:
        url = queue.popleft()
        if not robots.can_fetch(AGENT, url):
            continue
        try:
            final, status, ctype, body = fetch(client, url, checker)
        except (httpx.HTTPError, UnsafeURL) as e:
            pages.append({"url": url, "status": None, "error": str(e), "html": ""})
            continue
        if urlsplit(final).netloc != host:
            continue
        html = body.decode("utf-8", "replace") if "text/html" in ctype else ""
        pages.append({"url": final, "status": status, "html": html})
        for a in BeautifulSoup(html, "html.parser").find_all("a", href=True):
            try:
                link = urldefrag(urljoin(final, a["href"]))[0]
                if urlsplit(link).netloc == host and link not in seen:
                    seen.add(link)
                    queue.append(link)
            except ValueError:
                pass
    return pages
