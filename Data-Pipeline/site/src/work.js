/* My work: one page per team and level. The team decides what a person sees (the retiring APIs it still calls, the
   files they're in, who waits on whom); the level decides how much: a tech lead sees the whole team's migration and
   who to chase, a senior engineer the files to change and what blocks them, an intern a short list to start with.
   All from the existing views: /api/scopes, /api/owner (each team's status per API), /api/consumer, /api/home. */
import React, { useState, useEffect, useMemo } from "react";
import { html, get, useApi, qs, sec, recs, n, nn, short, Icon, IC, Loading, Failed } from "./lib.js";

export const LEVELS = {
  lead: { label: "Tech lead", nav: ["work", "home", "retirements", "tickets"], sub: "Your team's migration: where it's stuck and who to chase" },
  senior: { label: "Senior engineer", nav: ["work", "home", "push"], sub: "What to change, sized to the time you have, and what's in the way" },
  intern: { label: "Intern", nav: ["work", "push"], sub: "A few good first changes, and where to start reading" },
  migration: { label: "Migration lead", nav: ["retirements", "home", "tickets"], sub: "" },
};
/* who can ask for an API to be retired and start the data pipeline: the two lead roles. GitHub and Google Cloud still
   check access when they open; this only keeps the buttons off pages where they aren't that person's call */
export const LEADS = new Set(["lead", "migration"]);

/* every team that still calls a retiring API, with its status per API. views.py answers one request at a time, so the
   owner views are read one after another, once per visit */
let index = null;
/* f over items, at most n at a time, answers in the items' order. The network waits overlap (the server still answers
   one at a time, under its lock), but never more than views.py's instance takes at once ([services.views]
   concurrency 20): more would start a second instance, and a cold one takes about two minutes */
async function few(items, f, n = 6) {
  const out = new Array(items.length);
  let next = 0;
  await Promise.all(Array.from({ length: Math.min(n, items.length) }, async () => { while (next < items.length) { const k = next++; out[k] = await f(items[k]); } }));
  return out;
}

/* every retiring API with its owner view, read once per visit: My work's teams and Retirements' next steps share it */
let owned = null;
export function loadOwners() {
  if (!owned) owned = (async () => {
    const scopes = recs(sec(await get("/api/scopes"), "Retiring APIs"));
    const owners = await few(scopes, (s) => get(`/api/owner/${encodeURIComponent(s.symbol)}` + qs({ repo: s.repo })));
    return { scopes, owners };
  })().catch((e) => { owned = null; throw e; });
  return owned;
}
export function loadTeams() {
  if (!index) index = (async () => {
    const { scopes, owners } = await loadOwners();
    const teams = {};
    scopes.forEach((s, i) => { for (const t of recs(sec(owners[i], "Per team"))) (teams[t.team] = teams[t.team] || []).push({ symbol: s.symbol, repo: s.repo, ...t }); });
    return teams;
  })().catch((e) => { index = null; throw e; });
  return index;
}
/* the team list, retried every few seconds while it fails: on a cold start the service answers 500 or not at all until
   it has read the block (about two minutes), and a visitor shouldn't have to refresh to get past that. After three
   minutes it's no cold start: the error shows */
const TRIES = 36;
export function useTeams() {
  const [s, setS] = useState({ loading: true });
  useEffect(() => {
    let live = true, timer, tries = 0;
    const tryLoad = () => loadTeams().then((data) => live && setS({ data }), (e) => {
      if (!live) return;
      if (++tries < TRIES) { setS({ loading: true, waking: true }); timer = setTimeout(tryLoad, 5000); } else setS({ error: e.message });
    });
    tryLoad();
    return () => { live = false; clearTimeout(timer); };
  }, []);
  return s;
}
/* busiest first: the team list a picker shows */
export const teamOrder = (teams) => Object.keys(teams).sort((a, b) => left(teams[b]) - left(teams[a]) || a.localeCompare(b));
const left = (apis) => apis.reduce((t, a) => t + (a.left || 0), 0);
/* the picker's groups, busiest first: a team named after its own repository is a whole project ("Projects"); the rest
   are areas inside a repository, and a dotted name is a sub-team (contrib.admin) grouped under its parent
   ("django › contrib", shown as "admin"). [[label, [[team, shown]]]] */
export function teamGroups(teams) {
  const groups = new Map();
  for (const t of teamOrder(teams)) {
    const repo = teams[t][0].repo, dot = t.indexOf(".");
    const [label, shown] = t === repo ? ["Projects", short(t)] : dot > 0 ? [`${short(repo)} › ${t.slice(0, dot)}`, t.slice(dot + 1)] : [short(repo), t];
    if (!groups.has(label)) groups.set(label, []);
    groups.get(label).push([t, shown]);
  }
  return [...groups];
}

const Kpi = ({ v, l, sub }) => html`<div class="kpi"><b>${v}</b><span>${l}</span>${sub ? html`<small>${sub}</small>` : null}</div>`;
/* a row that goes somewhere; without onClick it only reads (a role that has no page to send it to) */
const Row = ({ dot, title, detail, act, onClick }) => onClick ? html`<button class="row att" onClick=${onClick}>
  <span class=${"dot " + dot} aria-hidden="true"></span><span style=${{ minWidth: 0 }}><span class="name">${title}</span>${detail ? html`<span class="sub">${detail}</span>` : null}</span>
  <span class="att-act">${act}<${Icon} d=${IC.arrow} size=${12} /></span></button>`
  : html`<div class="row att still"><span class=${"dot " + dot} aria-hidden="true"></span><span style=${{ minWidth: 0 }}><span class="name">${title}</span>${detail ? html`<span class="sub">${detail}</span>` : null}</span><span></span></div>`;
/* "how much time do you have?": calls a budget holds at about 10 minutes a call; Everything has no limit */
const TIME = [["An hour", 6, "in an hour"], ["An afternoon", 24, "in an afternoon"], ["This week", 150, "this week"], ["Everything", Infinity]];
/* the files that fit, in the list's order, skipping one too big for what's left; never empty, so the smallest file shows */
function fit(list, budget, cap) {
  if (budget === Infinity) return list.slice(0, cap);
  let used = 0;
  const out = list.filter((f) => used + f.calls <= budget && (used += f.calls, true));
  return out.length || !list.length ? out : [list.reduce((m, f) => (f.calls < m.calls ? f : m))];
}
const Time = ({ budget, setBudget, shown }) => {
  const t = TIME.find((x) => x[1] === budget), calls = shown.reduce((s, f) => s + f.calls, 0);
  return html`<div class="card-h"><div class="seg" role="group" aria-label="How much time do you have?">${TIME.map(([l, b]) =>
    html`<button key=${l} aria-pressed=${budget === b} onClick=${() => setBudget(b)}>${l}</button>`)}</div>
    <small>${budget === Infinity || !shown.length ?"How much time do you have? At about 10 minutes a call"
      : calls > budget ? `The smallest file, ${nn(calls, "call")}, takes more than ${t[0].toLowerCase()} at about 10 minutes a call`
      : `${nn(shown.length, "file")} · ${nn(calls, "call")} fit ${t[2]}, at about 10 minutes a call`}</small></div>`;
};
const DOT = { STALLED: "held", blocked: "wait", moving: "ok", done: "done" };
const WORD = { STALLED: "stalled", blocked: "blocked", moving: "moving", done: "done" };

export function MyWork({ go, params, team, level }) {
  const teams = useTeams();
  const apis = teams.data && team ? teams.data[team] || [] : [];
  /* the consumer view per API: files, what blocks the team, who waits on it */
  const [views, setViews] = useState({});
  const [budget, setBudget] = useState(Infinity);
  useEffect(() => {
    let live = true;
    few(apis, (a) => get(`/api/consumer/${encodeURIComponent(team)}` + qs({ symbol: a.symbol, repo: a.repo })))
      .then((vs) => { if (live) setViews(Object.fromEntries(apis.map((a, i) => [a.symbol + a.repo, vs[i]]))); })
      .catch(() => live && setViews({ error: true }));
    return () => { live = false; };
  }, [team, apis.length]);
  if (teams.loading) return html`<${Loading} what=${teams.waking ? "Starting up, one moment" : "Loading your team"} />`;
  if (teams.error) return html`<${Failed} error=${teams.error} />`;
  const L = LEVELS[level];
  const head = html`<div class="page-h"><div><h1>My work</h1><p class="sub">${L.sub}</p></div><span class="who">${team ? short(team) + " · " : ""}${L.label}</span></div>`;
  if (!apis.length) return html`<div class="home">${head}<section class="card"><p class="empty-note">Your team doesn't call any API that's being retired. Nothing to do here.</p></section></div>`;

  if (views.error) return html`<div class="home">${head}<${Failed} error="Your team's files didn't load" /></div>`;
  const ready = apis.every((a) => views[a.symbol + a.repo]);
  /* one row per file: a file can call several of the APIs (Django's own i18n tests call four), so its calls are summed
     across them, its bug history is the file's, and it opens on the API it calls most */
  const byPath = new Map();
  if (ready) for (const a of apis) for (const f of recs(sec(views[a.symbol + a.repo], "Call sites per file"))) {
    const x = byPath.get(f.path) || { path: f.path, calls: 0, bug: 0, uses: [] };
    x.calls += f["call sites"]; x.bug = Math.max(x.bug, f["bug fixes"] || 0); x.uses.push({ api: a, calls: f["call sites"] });
    byPath.set(f.path, x);
  }
  const files = [...byPath.values()].map((x) => ({ ...x, api: x.uses.reduce((m, u) => (u.calls > m.calls ? u : m)).api,
    what: x.uses.sort((p, q) => q.calls - p.calls).map((u) => `${n(u.calls)} to ${u.api.symbol}`).join(", ") }));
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
      <div class="list"><${Row} dot="" title="Raise the tickets your team is missing" detail="Written from the code, with every file and line; copy one into Jira or Slack" act="Raise a ticket" onClick=${() => go("tickets", { symbol: apis[0].symbol, repo: apis[0].repo })} /></div></section>
  </div>`;

  const most = fit(files.sort((a, b) => b.calls - a.calls), budget, 10);
  if (level === "senior") return html`<div class="home">${head}
    <div class="kpis">
      <${Kpi} v=${n(total)} l="call sites to change" />
      <${Kpi} v=${ready ? n(files.length) : "…"} l="files" />
      <${Kpi} v=${ready ? n(swaps) : "…"} l="one-line swaps ready" />
      <${Kpi} v=${ready ? n(blockedBy.length) : "…"} l="blocked by another team" />
    </div>
    <section class="card attention"><div class="card-h"><h2>Files to change</h2><small>Most call sites first · files with past bug fixes need a careful review</small></div>
      <${Time} budget=${budget} setBudget=${setBudget} shown=${most} />
      <div class="list">${most.map((f, k) => html`<${Row} key=${k}
        dot=${f.bug ? "wait" : ""} title=${html`<code>${f.path}</code>`}
        detail=${`${n(f.calls)} ${f.calls === 1 ? "call" : "calls"}${f.uses.length > 1 ? ` (${f.what})` : ` to ${f.api.symbol}`}${f.bug ? ` · ${n(f.bug)} bug fixes this year, review closely` : ""}`}
        act="Open" onClick=${() => openTeam(f.api)} />`)}</div>${wait}
      ${files.length > most.length ? html`<button class="btn ghost more" onClick=${() => openTeam(apis[0])}>All ${n(files.length)} files</button>` : null}</section>
    ${blockedBy.length ? html`<section class="card attention"><div class="card-h"><h2>Blocked by another team</h2><small>Wait for these, or ask the team</small></div>
      <div class="list">${blockedBy.map((b, k) => html`<${Row} key=${k} dot="wait" title=${html`<code>${b["call site"]}</code>`} detail=${html`waits on ${b["blocker's team"]}'s <code>${b["blocker's path"]}</code>`} act="Open" onClick=${() => openTeam(b.api)} />`)}</div></section>` : null}
  </div>`;

  /* intern: the easiest files first (fewest calls, no bug history), and the files the team changes most, to read */
  const easy = fit(files.filter((f) => !f.bug).sort((a, b) => a.calls - b.calls), budget, 5);
  return html`<div class="home">${head}
    <section class="card attention"><div class="card-h"><h2>Good first changes</h2><small>Small files with no bug history · ask your lead before you start</small></div>
      <${Time} budget=${budget} setBudget=${setBudget} shown=${easy} />
      <div class="list">${easy.map((f, k) => html`<${Row} key=${k} dot="" title=${html`<code>${f.path}</code>`} detail=${`${n(f.calls)} ${f.calls === 1 ? "call" : "calls"} to replace`} act="Open" onClick=${() => openTeam(f.api)} />`)}</div>${wait}
      ${ready && !easy.length ? html`<p class="empty-note">Every file here has bug history. Pair with someone on your team for your first change.</p>` : null}</section>
    <${StartHere} repo=${apis[0].repo} files=${files} go=${LEVELS[level] && LEVELS[level].nav.includes("home") ? go : null} />
  </div>`;
}

/* the files the team's area changes most: what to read before a first change. go is null for a role without the
   Overview page (an intern): the files are a reading list, with no way into the whole repository's map */
function StartHere({ repo, files, go }) {
  const { data: v } = useApi("/api/home" + qs({ repo }));
  const area = useMemo(() => {
    if (!v) return null;
    const areas = recs(sec(v, "Areas")), start = recs(sec(v, "Start here"));
    const hits = (a) => files.filter((f) => a.area === "(root)" ? !f.path.includes("/") : f.path.startsWith(a.area + "/")).length;
    const best = [...areas].sort((a, b) => hits(b) - hits(a))[0];
    const own = best ? start.filter((s) => s.area === best.area) : [];
    /* the team's own area had no changes lately: the repository's busiest files are still the place to start */
    return own.length ? { mine: true, files: own.slice(0, 5) }
      : { mine: false, files: [...start].sort((a, b) => b["changes in the last 90 days"] - a["changes in the last 90 days"]).slice(0, 5) };
  }, [v, files.length]);
  if (!area || !area.files.length) return null;
  return html`<section class="card attention"><div class="card-h"><h2>Start here</h2><small>${area.mine ? "The files your area changes most" : "Your area is quiet: the files this repository changes most"} · read these first</small></div>
    <div class="list">${area.files.map((s, k) => html`<${Row} key=${k} dot="" title=${html`<code>${s.path}</code>`} detail=${`${n(s["changes in the last 90 days"])} changes in the last 90 days`} act="See the area" onClick=${go ? () => go("home", { repo }) : null} />`)}</div></section>`;
}
