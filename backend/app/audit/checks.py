from bs4 import BeautifulSoup

def issue(url, code, severity, problem, fix):
    return {"url": url, "code": code, "severity": severity, "problem": problem, "fix": fix}

def audit_page(page):
    url, status = page["url"], page["status"]
    if status in (401, 403, 429):
        return [issue(url, "blocked", "medium", f"The website blocked our scanner ({status})",
                      "This page could not be checked. If you own the site, allow PatchRankBot in your firewall or bot settings.")]
    if status is None or status >= 400:
        return [issue(url, "broken_page", "high", f"Page failed to load ({status})",
                      "Restore the page, redirect it, or remove links to it.")]
    if not page["html"]:
        return []
    soup, found = BeautifulSoup(page["html"], "html.parser"), []
    title = soup.title.get_text(strip=True) if soup.title else ""
    if not title:
        found.append(issue(url, "no_title", "high", "Missing page title",
                           "Add a unique <title> describing the page."))
    elif len(title) > 60:
        found.append(issue(url, "long_title", "low", "Title may be cut off in search results",
                           "Shorten it to about 60 characters."))
    meta = soup.find("meta", attrs={"name": "description"})
    if not (meta and meta.get("content", "").strip()):
        found.append(issue(url, "no_description", "medium", "Missing meta description",
                           "Add a one or two sentence summary of the page."))
    if len(soup.find_all("h1")) != 1:
        found.append(issue(url, "h1_count", "medium", "Page should have one clear main heading",
                           "Use a single <h1> for the main topic."))
    missing = [i.get("src", "") for i in soup.find_all("img") if not i.has_attr("alt")]
    if missing:
        found.append(issue(url, "no_alt", "medium", f"{len(missing)} image(s) lack alt text",
                           "Describe each image; use alt=\"\" if decorative."))
    return found

def audit(pages):
    order = {"high": 0, "medium": 1, "low": 2}
    return sorted((i for p in pages for i in audit_page(p)), key=lambda i: order[i["severity"]])
