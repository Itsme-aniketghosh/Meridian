/* The sidebar's data line: when the data pipeline (the meridian-refresh job) last ran, when it runs next, and Run now.
   All from GET /api/system (Model-Deployment/views/system.py). The website never starts the job: Run now opens the
   job's page in Google Cloud, which signs the person in and lets only the people allowed to run it do so. Without the
   system panel (the sample data's local server) the line isn't shown */
import { useState, useEffect } from "react";
import { html, useApi, fmt } from "./lib.js";

const ago = (iso, now) => {
  const m = Math.max(0, Math.round((now - Date.parse(iso)) / 6e4));
  return m < 1 ? "just now" : m < 60 ? `${m} min ago` : m < 48 * 60 ? `${Math.round(m / 60)} h ago` : `${Math.round(m / 1440)} days ago`;
};
/* the next run of a daily "M H * * *" cron in UTC (deploy.toml [schedule]); null for anything else, so nothing is guessed */
const nextIn = (s, now) => {
  const c = s && !s.paused && /^(UTC|Etc\/UTC|GMT)$/.test(s.time_zone || "") && /^(\d+) (\d+) \* \* \*$/.exec(s.cron || "");
  if (!c) return null;
  const d = new Date(now); d.setUTCHours(+c[2], +c[1], 0, 0); if (d <= now) d.setUTCDate(d.getUTCDate() + 1);
  const m = Math.round((d - now) / 6e4);
  return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${m % 60} min`;
};

/* the system panel, read again every minute (the server keeps its answer 60 s); null when there is none. Every
   caller (the sidebar, Retirements) shares one request a minute, and a hidden tab asks nothing */
let shared = { at: 0, p: null };
const readSystem = () => {
  if (!shared.p || Date.now() - shared.at > 55e3) {
    shared = { at: Date.now(), p: fetch("/api/system").then((r) => (r.ok ? r.json() : null)).catch(() => null) };
  }
  return shared.p;
};
export function useSystem() {
  const [sys, setSys] = useState(null);
  useEffect(() => {
    let live = true;
    const load = () => { if (!document.hidden) readSystem().then((j) => live && setSys(j)); };
    load();
    const poll = setInterval(load, 60e3);
    return () => { live = false; clearInterval(poll); };
  }, []);
  return sys;
}

export function Pipeline({ canRun }) {
  const sys = useSystem(), [now, setNow] = useState(Date.now());
  const scopes = useApi("/api/scopes");
  useEffect(() => { const t = setInterval(() => setNow(Date.now()), 30e3); return () => clearInterval(t); }, []);
  const r = sys && sys.refresh;
  if (!r) return null;
  const next = nextIn(sys.schedule, new Date(now)), href = canRun && sys.links && sys.links.run_refresh;
  const meta = scopes.data && scopes.data.meta;
  return html`<div class="pipe" aria-live="polite">
    <span class="pipe-h"><span class=${"dot " + (r.running ? "wait" : r.outcome && r.outcome !== "succeeded" ? "held" : "ok")} aria-hidden="true"></span>Data pipeline</span>
    <span>${r.running ? `Running now · started ${ago(r.started, now)}` : r.started ? `Last run ${ago(r.ended || r.started, now)}${r.outcome && r.outcome !== "succeeded" ? ` · ${r.outcome}` : ""}` : "No run yet"}</span>
    ${next ? html`<span>Next nightly run in ${next}</span>` : sys.schedule && sys.schedule.paused ? html`<span>Nightly runs paused</span>` : null}
    ${meta && meta.data === "real" ? html`<span>Pages show code as of ${fmt(meta.snapshot_at)}</span>` : null}
    ${href ? html`<a class="btn ghost sm" href=${href} target="_blank" rel="noopener noreferrer"
        title="Opens the pipeline in Google Cloud. You need access to run it.">Run now ↗</a>` : null}
  </div>`;
}
