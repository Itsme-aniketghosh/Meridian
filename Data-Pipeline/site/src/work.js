/* My work: one page per team and level. The team decides what a person sees (the retiring APIs it still calls, the
   files they're in, who waits on whom); the level decides how much: a tech lead sees the whole team's migration and
   who to chase, a senior engineer the files to change and what blocks them, an intern a short list to start with.
   All from the existing views: /api/scopes, /api/owner (each team's status per API), /api/consumer, /api/home. */
import React, { useState, useEffect, useMemo } from "react";
import { html, get, useApi, qs, sec, recs, n, short, Icon, IC, Status, Loading, Failed } from "./lib.js";

export const LEVELS = {
  lead: { label: "Tech lead", nav: ["work", "home", "retirements", "tickets"], sub: "Your team's migration: where it's stuck and who to chase" },
  senior: { label: "Senior engineer", nav: ["work", "home", "push"], sub: "Your team's code to change, and what's in the way" },
  intern: { label: "Intern", nav: ["work", "push"], sub: "A few good first changes, and where to start reading" },
  migration: { label: "Migration lead", nav: ["retirements", "home", "tickets"], sub: "" },
};

/* every team that still calls a retiring API, with its status per API. views.py answers one request at a time, so the
   owner views are read one after another, once per visit */
let index = null;
export function loadTeams() {
  if (!index) index = (async () => {
    const scopes = recs(sec(await get("/api/scopes"), "Retiring APIs"));
    const teams = {};
    for (const s of scopes) {
      const v = await get(`/api/owner/${encodeURIComponent(s.symbol)}` + qs({ repo: s.repo }));
      for (const t of recs(sec(v, "Per team"))) (teams[t.team] = teams[t.team] || []).push({ symbol: s.symbol, repo: s.repo, ...t });
    }
    return teams;
  })().catch((e) => { index = null; throw e; });
  return index;
}
export function useTeams() {
  const [s, setS] = useState({ loading: true });
  useEffect(() => { let live = true; loadTeams().then((data) => live && setS({ data }), (e) => live && setS({ error: e.message })); return () => { live = false; }; }, []);
  return s;
}
/* busiest first: the team list a picker shows */
export const teamOrder = (teams) => Object.keys(teams).sort((a, b) => left(teams[b]) - left(teams[a]) || a.localeCompare(b));
const left = (apis) => apis.reduce((t, a) => t + (a.left || 0), 0);

const Kpi = ({ v, l, sub }) => html`<div class="kpi"><b>${v}</b><span>${l}</span>${sub ? html`<small>${sub}</small>` : null}</div>`;
const Row = ({ dot, title, detail, act, onClick }) => html`<button class="row att" onClick=${onClick}>
  <span class=${"dot " + dot} aria-hidden="true"></span><span style=${{ minWidth: 0 }}><span class="name">${title}</span>${detail ? html`<span class="sub">${detail}</span>` : null}</span>
  <span class="att-act">${act}<${Icon} d=${IC.arrow} size=${12} /></span></button>`;
const DOT = { STALLED: "held", blocked: "wait", moving: "ok", done: "done" };
const WORD = { STALLED: "stalled", blocked: "blocked", moving: "moving", done: "done" };

export function MyWork({ go, params, team, level }) {
  const teams = useTeams();
  const apis = teams.data && team ? teams.data[team] || [] : [];
  /* the consumer view per API: files, what blocks the team, who waits on it */
  const [views, setViews] = useState({});
  useEffect(() => {
    let live = true;
    (async () => { const out = {}; for (const a of apis) out[a.symbol + a.repo] = await get(`/api/consumer/${encodeURIComponent(team)}` + qs({ symbol: a.symbol, repo: a.repo })); if (live) setViews(out); })()
      .catch(() => live && setViews({ error: true }));
    return () => { live = false; };
  }, [team, apis.length]);
  if (teams.loading) return html`<${Loading} what="Loading your team" />`;
  if (teams.error) return html`<${Failed} error=${teams.error} />`;
  const L = LEVELS[level];
  const head = html`<div class="page-h"><div><h1>My work</h1><p class="sub">${L.sub}</p></div><span class="who">${short(team)} · ${L.label}</span></div>`;
  if (!apis.length) return html`<div class="home">${head}<section class="card"><p class="empty-note">Your team doesn't call any API that's being retired. Nothing to do here.</p></section></div>`;

  const ready = !views.error && apis.every((a) => views[a.symbol + a.repo]);
  const files = ready ? apis.flatMap((a) => recs(sec(views[a.symbol + a.repo], "Call sites per file")).map((f) => ({ ...f, api: a }))) : [];
  const blockedBy = ready ? apis.flatMap((a) => recs(sec(views[a.symbol + a.repo], "Blocked by")).map((b) => ({ ...b, api: a }))) : [];
  const blocking = ready ? apis.flatMap((a) => recs(sec(views[a.symbol + a.repo], "You are blocking")).map((b) => ({ ...b, api: a }))) : [];
  const swaps = ready ? apis.reduce((t, a) => t + ((sec(views[a.symbol + a.repo], "Diffs") || {}).diffs || []).length, 0) : 0;
  const total = left(apis), stalled = apis.filter((a) => a.status === "STALLED");
  const openTeam = (a) => go("team", { team, symbol: a.symbol, repo: a.repo });
  const openMigration = (a) => go("owner", { symbol: a.symbol, repo: a.repo });
  const wait = !ready ? html`<${Loading} what="Loading your team's files" />` : null;

  if (level === "lead") return html`<div class="home">${head}
    <div class="kpis">
      <${Kpi} v=${n(apis.length)} l=${apis.length === 1 ? "API to migrate off" : "APIs to migrate off"} />
      <${Kpi} v=${n(total)} l="call sites left" />
      <${Kpi} v=${n(stalled.length)} l="stalled" sub=${stalled.length ? "no change in " + n(Math.max(...stalled.map((a) => a["days since a change"] || 0))) + " days" : "all moving"} />
      <${Kpi} v=${ready ? n(blocking.length) : "…"} l="teams waiting on you" sub=${ready && blocking.length ? "unblock these first" : null} />
    </div>
    <section class="card attention"><div class="card-h"><h2>Needs you</h2><small>Most urgent first</small></div>
      <div class="list">
        ${blocking.map((b, k) => html`<${Row} key=${"b" + k} dot="held" title=${html`${b.team} is waiting on you`} detail=${html`${n(b["call sites"])} call sites depend on your <code>${b.api.symbol}</code> work`} act="See what" onClick=${() => openTeam(b.api)} />`)}
        ${[...apis].sort((a, b) => (b.status === "STALLED") - (a.status === "STALLED") || b.left - a.left).map((a) => html`<${Row} key=${a.symbol + a.repo}
          dot=${DOT[a.status] || ""} title=${html`<code>${a.symbol}</code> · ${WORD[a.status] || a.status}${a.status === "STALLED" && a["days since a change"] != null ? ` for ${n(a["days since a change"])} days` : ""}`}
          detail=${`${n(a.left)} call sites left in ${short(a.repo)}${a["waiting on"] ? ` · waiting on ${a["waiting on"]}` : ""}`}
          act=${a.status === "STALLED" ? "See why it's stuck" : "Open the migration"} onClick=${() => openMigration(a)} />`)}
        ${blockedBy.slice(0, 3).map((b, k) => html`<${Row} key=${"w" + k} dot="wait" title=${html`Blocked by ${b["blocker's team"]}`} detail=${html`<code>${b["call site"]}</code> waits on <code>${b["blocker's path"]}</code>`} act="Open the list" onClick=${() => openTeam(b.api)} />`)}
      </div>${wait}</section>
    <section class="card"><div class="card-h"><h2>Track the work</h2><small>Tickets for these call sites</small></div>
      <div class="list"><${Row} dot="" title="Fix vague tickets and draft the missing ones" detail="Rewrites and drafts from what Meridian knows about your code" act="Ticket tools" onClick=${() => go("tickets", { symbol: apis[0].symbol, repo: apis[0].repo })} /></div></section>
  </div>`;

  if (level === "senior") return html`<div class="home">${head}
    <div class="kpis">
      <${Kpi} v=${n(total)} l="call sites to change" />
      <${Kpi} v=${ready ? n(files.length) : "…"} l="files" />
      <${Kpi} v=${ready ? n(swaps) : "…"} l="one-line swaps ready" />
      <${Kpi} v=${ready ? n(blockedBy.length) : "…"} l="blocked by another team" />
    </div>
    <section class="card attention"><div class="card-h"><h2>Files to change</h2><small>Most call sites first · files with past bug fixes need a careful review</small></div>
      <div class="list">${files.sort((a, b) => b["call sites"] - a["call sites"]).slice(0, 10).map((f, k) => html`<${Row} key=${k}
        dot=${f["bug fixes"] ? "wait" : ""} title=${html`<code>${f.path}</code>`}
        detail=${`${n(f["call sites"])} calls to ${f.api.symbol}${f["bug fixes"] ? ` · ${n(f["bug fixes"])} bug fixes this year, review closely` : ""}`}
        act="Open" onClick=${() => openTeam(f.api)} />`)}</div>${wait}
      ${files.length > 10 ? html`<button class="btn ghost more" onClick=${() => openTeam(apis[0])}>All ${n(files.length)} files</button>` : null}</section>
    ${blockedBy.length ? html`<section class="card attention"><div class="card-h"><h2>Blocked by another team</h2><small>Wait for these, or ask the team</small></div>
      <div class="list">${blockedBy.map((b, k) => html`<${Row} key=${k} dot="wait" title=${html`<code>${b["call site"]}</code>`} detail=${html`waits on ${b["blocker's team"]}'s <code>${b["blocker's path"]}</code>`} act="Open" onClick=${() => openTeam(b.api)} />`)}</div></section>` : null}
  </div>`;

  /* intern: the easiest files first (fewest calls, no bug history), and the files the team changes most, to read */
  const easy = files.filter((f) => !f["bug fixes"]).sort((a, b) => a["call sites"] - b["call sites"]).slice(0, 5);
  return html`<div class="home">${head}
    <section class="card attention"><div class="card-h"><h2>Good first changes</h2><small>Small files with no bug history · ask your lead before you start</small></div>
      <div class="list">${easy.map((f, k) => html`<${Row} key=${k} dot="" title=${html`<code>${f.path}</code>`} detail=${`${n(f["call sites"])} ${f["call sites"] === 1 ? "call" : "calls"} to replace`} act="Open" onClick=${() => openTeam(f.api)} />`)}</div>${wait}
      ${ready && !easy.length ? html`<p class="empty-note">Every file here has bug history. Pair with someone on your team for your first change.</p>` : null}</section>
    <${StartHere} repo=${apis[0].repo} files=${files} go=${go} />
  </div>`;
}

/* the files the team's area changes most: what to read before a first change */
function StartHere({ repo, files, go }) {
  const { data: v } = useApi("/api/home" + qs({ repo }));
  const area = useMemo(() => {
    if (!v) return null;
    const areas = recs(sec(v, "Areas")), start = recs(sec(v, "Start here"));
    const hits = (a) => files.filter((f) => a.area === "(root)" ? !f.path.includes("/") : f.path.startsWith(a.area + "/")).length;
    const best = [...areas].sort((a, b) => hits(b) - hits(a))[0];
    return best && { name: best.area, files: start.filter((s) => s.area === best.area).slice(0, 5) };
  }, [v, files.length]);
  if (!area || !area.files.length) return null;
  return html`<section class="card attention"><div class="card-h"><h2>Start here</h2><small>The files your area changes most · read these first</small></div>
    <div class="list">${area.files.map((s, k) => html`<${Row} key=${k} dot="" title=${html`<code>${s.path}</code>`} detail=${`${n(s["changes in the last 90 days"])} changes in the last 90 days`} act="See the area" onClick=${() => go("home", { repo })} />`)}</div></section>`;
}
