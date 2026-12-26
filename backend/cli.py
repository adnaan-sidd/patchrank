import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import httpx
from app.crawler.crawler import crawl
from app.crawler.safety import UnsafeURL
from app.audit.checks import audit

if len(sys.argv) != 2:
    sys.exit("Usage: python cli.py https://example.com")
try:
    pages = crawl(sys.argv[1])
except (httpx.HTTPError, UnsafeURL) as e:
    sys.exit(f"Could not crawl: {e}")
print(json.dumps({"pages_crawled": len(pages), "issues": audit(pages)}, indent=2))
