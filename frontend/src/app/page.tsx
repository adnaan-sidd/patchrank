"use client";
import { useEffect, useState } from "react";

const API = "http://127.0.0.1:8000/api/scans";

type Scan = { id: number; url: string; status: string; result?: Result | null };
type Result = {
  error?: string;
  pages?: number;
  issues?: { url: string; severity: string; problem: string; fix: string }[];
  suggestions?: { url: string; title: string; description: string }[];
};

async function api(path = "", init?: RequestInit) {
  const r = await fetch(API + path, init);
  if (!r.ok) throw new Error(`Request failed (${r.status})`);
  return r.json();
}

export default function Home() {
  const [url, setUrl] = useState("");
  const [scans, setScans] = useState<Scan[]>([]);
  const [selected, setSelected] = useState<number | null>(null);
  const [report, setReport] = useState<Scan | null>(null);
  const [error, setError] = useState("");

  // Refresh history and the open report every 3 seconds
  useEffect(() => {
    let active = true;
    const load = async () => {
      try {
        const list = await api();
        const one = selected ? await api(`/${selected}`) : null;
        if (!active) return;
        setScans(list);
        setReport(one);
        setError("");
      } catch {
        if (active) setError("Cannot reach the API. Is the backend running?");
      }
    };
    load();
    const timer = setInterval(load, 3000);
    return () => { active = false; clearInterval(timer); };
  }, [selected]);

  const start = async () => {
    if (url.trim().length < 3) return;
    try {
      const scan = await api("", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url: url.trim() }),
      });
      setSelected(scan.id);
      setUrl("");
    } catch (e) {
      setError(String(e));
    }
  };

  const result = report?.id === selected ? report?.result : null;
  const box = "rounded-lg border border-gray-400/40 p-4 break-words";
  const button = "rounded border border-gray-400/60 px-3 py-1";

  return (
    <main className="mx-auto max-w-3xl space-y-4 p-6">
      <h1 className="text-3xl font-bold">PatchRank</h1>
      <div className="flex gap-2">
        <input className="flex-1 rounded border border-gray-400/60 bg-transparent px-3 py-2"
          placeholder="https://your-site.com" value={url}
          onChange={(e) => setUrl(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && start()} />
        <button className={button} onClick={start}>Scan</button>
      </div>
      {error && <p className="text-red-500">{error}</p>}

      <h2 className="text-xl font-semibold">History</h2>
      <div className="flex flex-wrap gap-2">
        {scans.map((s) => (
          <button key={s.id} onClick={() => setSelected(s.id)}
            className={`${button} ${s.id === selected ? "font-bold" : ""}`}>
            #{s.id} {s.url} ({s.status})
          </button>
        ))}
      </div>

      {report?.status === "running" && <p>Scanning, please wait...</p>}
      {result?.error && <p className="text-red-500">{result.error}</p>}
      {result?.issues && (
        <p>{result.pages} page(s), {result.issues.length} issue(s)</p>
      )}
      {result?.suggestions?.map((s) => (
        <div key={s.url} className={box}>
          <p className="font-semibold">Suggested fix for {s.url}</p>
          <p>Title: {s.title}</p>
          <p>Description: {s.description}</p>
          <div className="mt-2 flex gap-2">
            <button className={button} onClick={() => navigator.clipboard.writeText(s.title)}>Copy title</button>
            <button className={button} onClick={() => navigator.clipboard.writeText(s.description)}>Copy description</button>
          </div>
        </div>
      ))}
      {result?.issues?.map((i, n) => (
        <div key={n} className={box}>
          <p className="font-semibold">[{i.severity}] {i.problem}</p>
          <p className="text-sm opacity-70">{i.url}</p>
          <p>{i.fix}</p>
        </div>
      ))}
    </main>
  );
}