from urllib.parse import urljoin, urldefrag, urlsplit
from urllib.robotparser import RobotFileParser
import httpx
from bs4 import BeautifulSoup
from app.crawler.crawler import fetch, AGENT
from app.crawler.safety import check_url, UnsafeURL
from app.audit.checks import issue

def site_checks(pages, client=None, checker=check_url, max_links=30):
    if not pages:
        return []
    client = client or httpx.Client(timeout=10, headers={"User-Agent": AGENT})
    root = pages[0]["url"]
    host = urlsplit(root).netloc

    def get(url):
        try:
            return fetch(client, url, checker)
        except (httpx.HTTPError, UnsafeURL, ValueError):
            return None

    found, robots = [], RobotFileParser()
    r = get(urljoin(root, "/robots.txt"))
    lines = r[3].decode("utf-8", "replace").splitlines() if r and r[1] == 200 else []
    robots.parse(lines)
    maps = [l.split(":", 1)[1].strip() for l in lines if l.lower().startswith("sitemap:")]
    maps = maps or [urljoin(root, "/sitemap.xml")]
    ok = False
    for m in maps[:3]:
        r = get(m)
        if r and r[1] == 200 and (m.endswith(".gz") or b"<urlset" in r[3] or b"<sitemapindex" in r[3]):
            ok = True
            break
    if not ok:
        found.append(issue(root, "no_sitemap", "medium", "No readable sitemap found",
                           "Create sitemap.xml and list it in robots.txt."))

    crawled, links = {p["url"] for p in pages}, {}
    for p in pages:
        for a in BeautifulSoup(p["html"], "html.parser").find_all("a", href=True):
            try:
                link = urldefrag(urljoin(p["url"], a["href"]))[0]
                if urlsplit(link).netloc == host:
                    links.setdefault(link, p["url"])
            except ValueError:
                pass
    status = {p["url"]: p["status"] for p in pages}
    todo = [l for l in links if l not in crawled and robots.can_fetch(AGENT, l)]
    for link in todo[:max_links]:
        r = get(link)
        status[link] = r[1] if r else None
    for link, source in links.items():
        if status.get(link) in (404, 410):
            found.append(issue(source, "broken_link", "high", f"Broken link to {link}",
                               "Update or remove this link."))
    return found