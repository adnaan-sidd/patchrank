import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from google import genai
from app.crawler.crawler import crawl
from app.crawler.safety import UnsafeURL
from app.audit.checks import audit
from site_checks import site_checks
try:
    from fix_gemini import CODES, page_text, suggest
except ModuleNotFoundError as e:
    if e.name != "fix_gemini":
        raise
    from fix import CODES, page_text, suggest

app = FastAPI()

PAGE = """<!doctype html><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>PatchRank</title>
<style>body{font-family:system-ui;max-width:720px;margin:40px auto;padding:0 16px}
input{width:70%;padding:8px}button{padding:8px 16px}
.card{border:1px solid #ccc;border-radius:8px;padding:12px;margin:12px 0;overflow-wrap:anywhere;white-space:pre-line}</style>
<h1>PatchRank</h1>
<input id="url" placeholder="https://your-site.com"> <button id="go">Audit</button>
<p id="status"></p><div id="out"></div>
<script>
const $ = id => document.getElementById(id);
const card = text => { const d = document.createElement("div"); d.className = "card"; d.textContent = text; $("out").append(d); return d; };
const copyButton = (box, label, text) => {
  const b = document.createElement("button"); b.textContent = label;
  b.onclick = async () => {
    try { await navigator.clipboard.writeText(text); b.textContent = "Copied"; }
    catch { b.textContent = "Copy failed"; }
    setTimeout(() => b.textContent = label, 1500);
  };
  box.append(document.createElement("br"), b);
};
$("go").onclick = async () => {
  $("out").replaceChildren(); $("go").disabled = true; $("status").textContent = "Auditing, please wait...";
  try {
    const r = await fetch("/audit?url=" + encodeURIComponent($("url").value));
    const data = await r.json();
    if (!r.ok) throw new Error(data.detail);
    $("status").textContent = `${data.pages} page(s), ${data.issues.length} issue(s)`;
    data.suggestions.forEach(s => {
      const d = card(`Suggested fix for ${s.url}\\nTitle: ${s.title}\\nDescription: ${s.description}`);
      copyButton(d, "Copy title", s.title); copyButton(d, "Copy description", s.description);
    });
    data.issues.forEach(i => card(`[${i.severity}] ${i.problem}\\n${i.url}\\n${i.fix}`));
  } catch (e) { $("status").textContent = "Error: " + e.message; }
  $("go").disabled = false;
};
</script>"""

@app.get("/", response_class=HTMLResponse)
def home():
    return PAGE

@app.get("/audit")
def run(url: str):
    try:
        pages = crawl(url, max_pages=10)
    except (httpx.HTTPError, UnsafeURL, ValueError) as e:
        raise HTTPException(400, f"Could not crawl: {e}")
    issues = audit(pages) + site_checks(pages)
    issues.sort(key=lambda i: ["high", "medium", "low"].index(i["severity"]))
    wanted = {i["url"] for i in issues if i["code"] in CODES}
    suggestions = []
    targets = [p for p in pages if p["url"] in wanted and p["html"]][:3]
    for p in targets:
        try:
            s = suggest(genai.Client(), p["url"], page_text(p["html"]))
            suggestions.append({"url": p["url"], "title": s.get("title", ""),
                                "description": s.get("description", "")})
        except Exception as e:  # keep audit results if the AI call fails
            print("Suggestion failed:", e)
    return {"pages": len(pages), "issues": issues, "suggestions": suggestions}