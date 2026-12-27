import os
import httpx

API = "https://www.googleapis.com/pagespeedonline/v5/runPagespeed"

def issue(url, code, severity, problem, fix):
    return {"url": url, "code": code, "severity": severity, "problem": problem, "fix": fix}

def add_speed(url, result):
    """Add mobile speed issues for the home page. Never fails the scan."""
    key = os.getenv("PAGESPEED_API_KEY")
    if not key or any(i["code"] == "blocked" for i in result.get("issues", [])):
        return result
    if "://" not in url:
        url = "https://" + url
    try:
        r = httpx.get(API, params={"url": url, "strategy": "mobile", "category": "performance",
                                   "key": key}, timeout=90)
        r.raise_for_status()
        report = r.json()["lighthouseResult"]
        score = round(report["categories"]["performance"]["score"] * 100)
        lcp = report["audits"]["largest-contentful-paint"]["numericValue"] / 1000
        cls = report["audits"]["cumulative-layout-shift"]["numericValue"]
    except (httpx.HTTPError, KeyError, TypeError, ValueError) as e:
        print("Speed check failed:", type(e).__name__)  # the error text can contain the key
        return result
    found = []
    if score < 90:
        found.append(issue(url, "speed_score", "high" if score < 50 else "medium",
                           f"Mobile speed score is {score} out of 100",
                           "Compress large images and remove scripts you do not need."))
    if lcp > 2.5:
        found.append(issue(url, "speed_lcp", "medium", f"Main content takes {lcp:.1f}s to appear",
                           "Make the largest image or heading load first and shrink large files."))
    if cls > 0.1:
        found.append(issue(url, "speed_cls", "low", "The layout jumps while loading",
                           "Set width and height on images and reserve space for banners and ads."))
    order = ["high", "medium", "low"]
    result["speed_score"] = score
    result["issues"] = sorted(result["issues"] + found, key=lambda i: order.index(i["severity"]))
    return result
