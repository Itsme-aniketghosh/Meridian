/* The sidebar's data line: when the data pipeline (the meridian-refresh job, nightly at 03:00 UTC) last ran, and a
   "Run now" button. Both from /api/system and POST /api/update (Model-Deployment/views/system.py); the server allows
   one run at a time and none within an hour of the last, and says why when it won't start one. Without the system
   panel (the sample data's local server) the line isn't shown */
import { useState, useEffect } from "react";
import { html, useApi, fmt } from "./lib.js";

const ago = (iso, now) => {
  const m = Math.max(0, Math.round((now - Date.parse(iso)) / 6e4));
  return m < 1 ? "just now" : m < 60 ? `${m} min ago` : m < 48 * 60 ? `${Math.round(m / 60)} h ago` : `${Math.round(m / 1440)} days ago`;
};
const NIGHTLY_UTC = 3;   // deploy.toml [schedule] cron "0 3 * * *"
const nextIn = (now) => {
  const d = new Date(now); d.setUTCHours(NIGHTLY_UTC, 0, 0, 0); if (d <= now) d.setUTCDate(d.getUTCDate() + 1);
  const m = Math.round((d - now) / 6e4);
  return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${m % 60} min`;
};

export function Pipeline() {
  const [sys, setSys] = useState(null), [now, setNow] = useState(Date.now()), [msg, setMsg] = useState(""), [busy, setBusy] = useState(false);
  const scopes = useApi("/api/scopes");
  const load = () => fetch("/api/system").then((r) => (r.ok ? r.json() : null)).then(setSys, () => setSys(null));
  useEffect(() => {
    load();
    const tick = setInterval(() => setNow(Date.now()), 30e3), poll = setInterval(load, 60e3);   // the server keeps its answer 60 s
    return () => { clearInterval(tick); clearInterval(poll); };
  }, []);
  const r = sys && sys.refresh;
  if (!r) return null;
  const run = () => {
    setBusy(true); setMsg("");
    fetch("/api/update", { method: "POST" }).then((x) => x.json())
      .then((j) => { setMsg(j.started ? "Started. A run takes about 5 minutes." : j.why); if (j.started) setTimeout(load, 3000); },
        () => setMsg("The update couldn't start. Try again in a few minutes."))
      .finally(() => setBusy(false));
  };
  const meta = scopes.data && scopes.data.meta;
  return html`<div class="pipe" aria-live="polite">
    <span class="pipe-h"><span class=${"dot " + (r.running ? "wait" : r.outcome === "failed" ? "held" : "ok")} aria-hidden="true"></span>Data pipeline</span>
    <span>${r.running ? `Running now · started ${ago(r.started, now)}` : r.started ? `Last run ${ago(r.ended || r.started, now)}${r.outcome && r.outcome !== "succeeded" ? ` · ${r.outcome}` : ""}` : "No run yet"}</span>
    <span>Next nightly run in ${nextIn(new Date(now))}</span>
    ${meta && meta.data === "real" ? html`<span>Pages show code as of ${fmt(meta.snapshot_at)}</span>` : null}
    <button class="btn ghost sm" onClick=${run} disabled=${busy || r.running}>${r.running ? "Running…" : busy ? "Starting…" : "Run now"}</button>
    ${msg ? html`<span role="status">${msg}</span>` : null}
  </div>`;
}
