/* The four doors of 02-product, each one views.py endpoint: staff, owner, consumer, push, plus the ticket tools. */
import React, { useState, useEffect } from "react";
import { html, useApi, qs, sec, recs, n, nn, fmt, short, Status, useCopy, CopyBtn, useListKeys, Loading, Failed, DataLine, Section, RISK, Icon, IC, FORMATS, bySite, ghFile, FileLink } from "./lib.js";
import { BuildPush, PasteChange } from "./build.js";
import { useSystem } from "./pipeline.js";
import { LEADS, loadOwners, useTeams } from "./work.js";

const Head = ({ title, sub, children }) => html`<div class="head"><div><h1>${title}</h1>${sub ? html`<p>${sub}</p>` : null}</div>${children}</div>`;
const Fig = ({ v, l, cls }) => html`<div class="fig"><b class=${cls || ""}>${v}</b><span>${l}</span></div>`;

const STATUS_WORD = { STALLED: "Stalled", blocked: "Blocked", moving: "Moving", done: "Done" };
/* ---------- Retirements (staff engineer): every retiring API, and the cross-team work it hides ---------- */
/* Retire an API (leads only): a lead asks for an API their company is retiring to be tracked. The website writes
   nothing: the form opens a GitHub issue, so GitHub signs the person in. The issue carries the request in a hidden
   comment; .github/workflows/retire.yml turns it into a meridian.toml PR for a teammate to approve. Once it's merged,
   the next full pipeline run finds the call sites; the site shows them once that run's data is deployed. It names the
   API and the repository, never a person */
const IDENT = /^[A-Za-z_]\w*$/, DOTTED = /^[A-Za-z_]\w*(\.[A-Za-z_]\w*)*$/;
function RetireForm({ repos, all, newIssue, onTracked, onCancel }) {
  const [f, setF] = useState({ repo: "", name: "", module: "", replacement: "", due: "" });
  const [why, setWhy] = useState(""), [sent, setSent] = useState(null);
  const repo = f.repo || repos[0] || "";   // the repositories can arrive after the form opens
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const F = (k, l, props) => html`<label htmlFor=${"rt-" + k}>${l}<input id=${"rt-" + k} class="field" value=${f[k]} onInput=${set(k)} ...${props} /></label>`;
  const v = Object.fromEntries(Object.entries({ ...f, repo }).map(([k, x]) => [k, x.trim()]));
  const line = `{ name = "${v.name}", module = "${v.module}" }`;
  const submit = (e) => {
    e.preventDefault();
    const have = all.find((r) => r.repo === v.repo && r.symbol === v.name);
    // already tracked: only its plan can change (retirements.toml), so it needs a removal date or a replacement
    if (have && !v.due && !v.replacement) { setWhy(`Already tracked: ${v.name} in ${v.repo} is selected in the list below. Add a removal date or a replacement to set its plan.`); return onTracked(have); }
    if (!IDENT.test(v.name)) return setWhy("The API name is one Python name, like url or ugettext.");
    if (!DOTTED.test(v.module)) return setWhy("The module is a dotted Python path, like django.conf.urls.");
    if (v.replacement && !DOTTED.test(v.replacement)) return setWhy("The replacement is a dotted Python path, like django.urls.re_path.");
    const req = { repo: v.repo, name: v.name, module: v.module, replacement: v.replacement, due: v.due };
    const body = [
      have ? `Please set this API's retirement plan in Meridian.` : `Please track this API in Meridian.`, ``,
      `- Repository: ${v.repo}`, `- API: \`${v.name}\` from \`${v.module}\``,
      v.replacement ? `- Replacement: \`${v.replacement}\`` : null, v.due ? `- Removal date: ${v.due}` : null, ``,
      ...(have ? [`Meridian replies here with a change to \`Data-Pipeline/retirements.toml\` for a teammate to approve. Once it's merged, the website shows it after its next deploy.`, ``]
        : [`Meridian replies here with a config change for a teammate to approve (\`${line}\` in \`Data-Pipeline/meridian.toml\`).`,
          `Once it's merged, the next full pipeline run finds every call site, by team. The website shows it once that run's data is deployed.`, ``]),
      `<!-- meridian-retire ${JSON.stringify(req)} -->`,
    ].filter((x) => x !== null).join("\n");
    const url = `${newIssue}?${new URLSearchParams({ title: `${have ? "Plan the retirement of" : "Retire"} ${v.module}.${v.name} in ${v.repo}`, body })}`;
    setWhy(""); setSent(url);
    window.open(url, "_blank", "noopener,noreferrer");
  };
  return html`<form id="retire-form" class="retire" onSubmit=${submit} aria-labelledby="retire-h">
    <div><h2 id="retire-h">Retire an API</h2><p class="sub" style=${{ whiteSpace: "normal" }}>Submit the GitHub issue this opens, and Meridian replies with a config change for a teammate to approve.
      Once it's merged, the next full pipeline run finds every call site, by team, and the site shows it once that run's data is deployed.
      For an API already tracked, pick it and add a removal date or a replacement to set its plan.</p></div>
    <div class="retire-f">
      <label htmlFor="rt-repo">Repository<select id="rt-repo" class="field" required autoFocus value=${repo} onChange=${set("repo")}>
        ${repos.map((r) => html`<option key=${r} value=${r}>${r}</option>`)}</select></label>
      ${F("name", "API name", { required: true, placeholder: "url", spellCheck: false })}
      ${F("module", "Module", { required: true, placeholder: "django.conf.urls", spellCheck: false })}
      ${F("replacement", "Replacement (optional)", { placeholder: "django.urls.re_path", spellCheck: false })}
      ${F("due", "Removal date (optional)", { type: "date" })}
    </div>
    ${why ? html`<div class="state err" role="alert">${why}</div>` : null}
    ${sent ? html`<p class="sub" role="status" style=${{ whiteSpace: "normal" }}>The issue opened in a new tab. Submit it there, and Meridian replies on it with the config change. If it didn't open, <a href=${sent} target="_blank" rel="noopener noreferrer">open it here</a>.</p>` : null}
    <div class="retire-acts"><button class="btn" type="submit">Open the GitHub issue ↗</button>
      <button class="btn ghost" type="button" onClick=${onCancel}>Cancel</button></div>
  </form>`;
}
export function Retirements({ go, params, level, team }) {
  const { data: sc, error, loading } = useApi("/api/scopes");
  const RANK = { STALLED: 0, blocked: 1, moving: 2, done: 3 };   // stalled first, then the most call sites (the API's order)
  const all = sc ? recs(sec(sc, "Retiring APIs")).sort((a, b) => (RANK[a.status] ?? 4) - (RANK[b.status] ?? 4)) : [];
  const [only, setOnly] = useState(""), [q, setQ] = useState("");
  const teams = useTeams(), [mineOnly, setMineOnly] = useState(false);   // All teams by default; one click narrows to yours
  const ours = team && teams.data && teams.data[team] ? new Set(teams.data[team].map((a) => a.repo + " " + a.symbol)) : null;
  const rows = all.filter((r) => (!only || r.status === only) && (!mineOnly || !ours || ours.has(r.repo + " " + r.symbol))
    && (r.symbol + " " + r.repo).toLowerCase().includes(q.trim().toLowerCase()));
  const kinds = Object.keys(RANK).filter((k) => all.some((r) => r.status === k));
  const start = Math.max(0, rows.findIndex((r) => r.repo === params.repo && r.symbol === params.symbol));
  const [i, setI] = useState(start);
  useEffect(() => setI(start), [sc]);
  const m = rows[Math.min(i, rows.length - 1)];
  const open = (idx) => rows[idx] && go("owner", { symbol: rows[idx].symbol, repo: rows[idx].repo });
  useListKeys(rows.length, setI, open, i);
  const sys = useSystem(), [adding, setAdding] = useState(false);
  const newIssue = LEADS.has(level) && sys && sys.links && sys.links.new_issue;
  const [owners, setOwners] = useState(null);   // each API's owner view, for its next step; the rows show without it
  useEffect(() => { let live = true; loadOwners().then((o) => live && setOwners(o), () => {}); return () => { live = false; }; }, []);
  const ownerOf = (r) => { if (!owners) return null; const k = owners.scopes.findIndex((x) => x.repo === r.repo && x.symbol === r.symbol); return k < 0 ? null : owners.owners[k]; };
  if (loading) return html`<${Loading} />`;
  if (error) return html`<${Failed} error=${error} />`;
  const total = all.reduce((a, r) => a + r["call sites"], 0), stalled = all.filter((r) => r.status === "STALLED").length;
  const repos = [...new Set(all.map((r) => r.repo))].sort();   // the repositories Meridian tracks retiring APIs in
  return html`<div class="content">
    <div class="list-col">
      <${DataLine} meta=${sc.meta} />
      <${Head} title="Retirements" sub="Which retirements need you, and what to do next. Pick one to see why it's stuck.">
        ${newIssue ? html`<button class="btn" style=${{ alignSelf: "center" }} aria-expanded=${adding} aria-controls="retire-form" onClick=${() => setAdding(!adding)}>Retire an API</button>` : null}</${Head}>
      <p class="brief"><b>${nn(all.length, "API")} ${all.length === 1 ? "is" : "are"} being retired, with ${nn(total, "call")} left to change.</b>
        ${stalled ? ` ${n(stalled)} ${stalled === 1 ? "is" : "are"} stalled: nobody has changed ${stalled === 1 ? "its" : "their"} calls lately.` : " None is stalled."}</p>
      ${adding && newIssue ? html`<${RetireForm} repos=${repos} all=${all} newIssue=${newIssue} onCancel=${() => setAdding(false)}
        onTracked=${(r) => { setOnly(""); setQ(""); setI(all.indexOf(r)); }} />` : null}
      <div class="filters">${ours ? html`<${TeamSeg} team=${team} mine=${mineOnly} set=${(x) => { setMineOnly(x); setI(0); }} count=${ours.size} total=${all.length} />` : null}
        <input class="field" type="search" placeholder="Find an API or repository" aria-label="Find an API or repository" value=${q}
          onInput=${(e) => { setQ(e.target.value); setI(0); }} onKeyDown=${(e) => e.key === "Escape" && (setQ(""), setI(0))} />
        ${kinds.length > 1 ? html`<div class="seg" role="group" aria-label="Status">${[["", "All", all.length], ...kinds.map((k) => [k, STATUS_WORD[k], all.filter((r) => r.status === k).length])].map(([k, l, c]) =>
          html`<button key=${k} aria-pressed=${only === k} onClick=${() => { setOnly(k); setI(0); }}>${l} <span class="muted">${n(c)}</span></button>`)}</div>` : null}</div>
      <div class="section"><div class="section-h"><h2>APIs</h2><small>Most calls first · J / K to move · Enter opens the migration</small></div>
        <div class="list">
          <div class="cols c-scope" aria-hidden="true"><span>API</span><span>Status</span><span>Next step</span><span class="r">Calls left</span></div>
          ${rows.length ? rows.map((r, idx) => html`<${React.Fragment} key=${r.repo + r.symbol}>
            ${idx === 0 || GROUP[rows[idx - 1].status] !== GROUP[r.status] ? html`<div class="group-h">${GROUP[r.status] || "Other"}</div>` : null}
            <button class="row c-scope" aria-current=${idx === i ? "true" : "false"} onClick=${() => setI(idx)} onDoubleClick=${() => open(idx)}>
            <span style=${{ minWidth: 0 }}><span class="name mono">${r.symbol}</span><span class="sub mono">${r.repo}${r.teams > 1 ? html` <span class="muted">· ${nn(r.teams, "team")}</span>` : null}</span>${r["removal date"] ? html`<${DueTag} due=${r["removal date"]} />` : null}</span>
            <${Status} s=${r.status} />
            <span class="next">${nextStep(r, ownerOf(r)) ?? html`<span class="muted">Reading…</span>`}</span>
            <span class="r">${n(r["call sites"])}</span></button><//>`) : html`<p class="empty">${!all.length ? "No API being retired has call sites left." : mineOnly && !q && !only ? `${short(team)} doesn't call any API being retired.` : "No API matches."}</p>`}
        </div></div>
    </div>
    <aside class="peek" aria-live="polite">${m ? html`<${Brief} key=${m.repo + m.symbol} m=${m} go=${go} />` : null}</aside>
  </div>`;
}
/* All teams or only the viewer's: the list starts on all, so a demo can show every team, then narrow with one click */
export const TeamSeg = ({ team, mine, set, count, total }) => html`<div class="seg" role="group" aria-label="Whose work">
  <button aria-pressed=${!mine} onClick=${() => set(false)}>All teams ${total != null ? html`<span class="muted">${n(total)}</span>` : null}</button>
  <button aria-pressed=${mine} onClick=${() => set(true)} title=${team}>${short(team)} ${count != null ? html`<span class="muted">${n(count)}</span>` : null}</button></div>`;
/* the list's groups: what needs a lead first */
const GROUP = { STALLED: "Needs you", blocked: "Needs you", moving: "Moving", done: "Done" };
/* one line per API: the first reason's fix (the auditor's order), else what its status asks for. null while its
   owner view is still being read */
function nextStep(r, owner) {
  if (r.status === "done") return "Nothing left: every call is gone";
  if (!owner) return null;
  const reasons = sec(owner, "Possible reasons, for each stalled team");
  const why = whyOf(reasons ? reasons.texts : []).filter((x) => WHY[x.reason]);
  const of = (x) => (r.teams > 1 && x.teams ? ` (${n(x.teams)} of ${n(r.teams)} teams)` : "");
  const quiet = why.find((x) => x.reason === "Never notified"), w = why.find((x) => x !== quiet);
  if (w) { const todo = WHY[w.reason](w.evidence)[1] + of(w);
    return quiet ? html`<${React.Fragment}><span>${todo}</span><span class="also">and raise a ticket: none covers it yet</span><//>` : todo; }
  if (quiet) return "Raise a ticket" + of(quiet);
  return r.status === "blocked" ? "Agree who goes first with the team it waits on"
    : r.status === "moving" ? "On track: follow its progress" : "Chase the team: nobody has changed these calls";
}
/* Why a team is stuck, in plain words, and what to do about each one: the auditor's reasons (the stall_* rules,
   docs/04-architecture.md) in its order, never as likelihoods. n: the reason's evidence rows (files, calls or tickets) */
const WHY = {
  "Upstream block": (n_) => [`${nn(n_, "call")} ${n_ === 1 ? "waits" : "wait"} on another team's code`, "See who in the migration, and agree who goes first"],
  "Never notified": () => ["No ticket covers this work, so the team may not know it's theirs", "Raise a ticket"],
  "Ticket mismatch": (n_) => [`${nn(n_, "ticket")} ${n_ === 1 ? "is" : "are"} marked done, but the calls are still in the code`, "Reopen it, or finish the change"],
  "Orphaned owner": (n_) => [`In ${nn(n_, "file")}, whoever wrote most of the code hasn't committed in 60 days or more`, "Name a new owner in the ticket"],
  "Semantics unclear": (n_) => [`${nn(n_, "call")} ${n_ === 1 ? "sits" : "sit"} inside an except block, so no swap is safe without a person`, "Decide the error handling first"],
  "Fragility freeze": () => ["Every call left is in a file that keeps needing bug fixes", "Pair the change with a careful review"],
  "Test gap": (n_) => [`${nn(n_, "file")} with these calls ${n_ === 1 ? "has" : "have"} no test that imports ${n_ === 1 ? "it" : "them"}`, "Add a test before the change"],
  "Competing load": () => ["The team is as busy as usual, just not on these files", "Agree a slot for it"],
};
/* the reasons of one or more stalled teams, merged: in the order they first appear, with how many teams and rows */
function whyOf(texts) {
  const out = new Map();
  for (const t of texts) for (const r of ((t.facts && t.facts.reasons) || [])) {
    const x = out.get(r.reason) || { reason: r.reason, teams: 0, evidence: 0 };
    x.teams += 1; x.evidence += r.evidence || 0; out.set(r.reason, x);
  }
  return [...out.values()];
}
const Step = ({ dot = "", title, detail, act, onClick }) => onClick
  ? html`<button class="row att" onClick=${onClick}><span class=${"dot " + dot} aria-hidden="true"></span><span style=${{ minWidth: 0 }}><span class="name">${title}</span>${detail ? html`<span class="sub">${detail}</span>` : null}</span><span class="att-act">${act}<${Icon} d=${IC.arrow} size=${12} /></span></button>`
  : html`<div class="row att still"><span class=${"dot " + dot} aria-hidden="true"></span><span style=${{ minWidth: 0 }}><span class="name">${title}</span>${detail ? html`<span class="sub">${detail}</span>` : null}</span><span></span></div>`;
function WhyList({ why, teams, go, draft, migration }) {
  if (!why.length) return null;
  return html`<div class="section"><div class="section-h"><h2>Why it's stuck</h2><small>What Meridian found, in the order it checks</small></div>
    <div>${why.map((w) => {
      const [what, todo] = (WHY[w.reason] || (() => [w.reason, ""]))(w.evidence);
      const who = teams > 1 ? ` (${n(w.teams)} of ${n(teams)} teams)` : "";
      const click = w.reason === "Upstream block" ? migration : null;
      return html`<${Step} key=${w.reason} dot="wait" title=${what + who} detail=${click ? "" : todo} act=${todo} onClick=${click} />`;
    })}</div></div>`;
}
/* when a date was, from the snapshot and a number of days before it */
const daysBefore = (at, d) => (at && d != null ? new Date(Date.parse(at) - d * 86400000).toISOString() : null);
const MONTH = (iso) => (iso ? new Date(iso).toLocaleDateString("en-GB", { month: "short", year: "numeric", timeZone: "UTC" }) : "");

/* One retiring API, as a decision: where it stands in one sentence, then what to do next and why it's stuck. Built
   from the owner, staff and (one team) consumer views; nothing here is new data */
/* The retirement plan (retirements.toml, via /api/scopes): what replaces an API, and when it's removed. Days count
   from today, not the snapshot: a removal date is a real date in the team's calendar */
const planOf = (sc, repo, symbol) => { const r = sc && recs(sec(sc, "Retiring APIs")).find((x) => x.repo === repo && x.symbol === symbol);
  return { replacement: (r && r.replacement) || "", due: (r && r["removal date"]) || "" }; };
const daysTo = (due) => { const t = new Date();   // calendar days: today's local date against the due date, both at UTC midnight
  return Math.round((Date.parse(due) - Date.UTC(t.getFullYear(), t.getMonth(), t.getDate())) / 864e5); };
const dueWords = (due) => { const d = daysTo(due);
  return d < 0 ? `${nn(-d, "day")} past its removal date` : d === 0 ? "Removal is today" : `Remove by ${fmt(due)} · ${nn(d, "day")} left`; };
const DueTag = ({ due }) => (due ? html`<span class=${"due" + (daysTo(due) < 0 ? " late" : daysTo(due) <= 30 ? " soon" : "")}>${dueWords(due)}</span>` : null);
function Brief({ m, go }) {
  const own = useApi(`/api/owner/${encodeURIComponent(m.symbol)}` + qs({ repo: m.repo }));
  const staff = useApi("/api/staff" + qs({ repo: m.repo, symbol: m.symbol }));
  const teams = own.data ? recs(sec(own.data, "Per team")).sort((a, b) => b.left - a.left) : [];
  const one = teams.length === 1 ? teams[0].team : null;
  const cons = useApi(one ? `/api/consumer/${encodeURIComponent(one)}` + qs({ repo: m.repo, symbol: m.symbol }) : null);
  const to = { owner: () => go("owner", { symbol: m.symbol, repo: m.repo }), tickets: () => go("tickets", { repo: m.repo, symbol: m.symbol }),
    team: (t) => go("team", { team: t, repo: m.repo, symbol: m.symbol }) };
  const head = html`<div class="pk-title"><h2><code>${m.symbol}</code> <span class="muted mono" style=${{ fontSize: "13px", fontWeight: 400 }}>· ${m.repo}</span></h2></div>`;
  if (own.loading || staff.loading || (one && cons.loading)) return html`<div class="peek-in">${head}<${Loading} what="Reading this API" /></div>`;
  if (own.error || staff.error) return html`<div class="peek-in">${head}<${Failed} error=${own.error || staff.error} /></div>`;
  const tickets = ((recs(sec(staff.data, "Headline"))[0] || {})["open tickets mapped to code"]) || 0;
  const reasons = sec(own.data, "Possible reasons, for each stalled team");
  const texts = reasons ? reasons.texts : [];
  const since = texts.map((t) => t.facts && t.facts.since).filter(Boolean).sort().pop()
    || daysBefore(own.data.meta.snapshot_at, Math.min(...teams.map((t) => t["days since a change"] ?? Infinity).filter(isFinite)));
  const files = cons.data ? recs(sec(cons.data, "Call sites per file")).sort((a, b) => b["call sites"] - a["call sites"]) : [];
  const swaps = cons.data ? ((sec(cons.data, "Diffs") || {}).diffs || []).length : 0;
  const stalled = teams.filter((t) => t.status === "STALLED").length, blocked = teams.filter((t) => t.status === "blocked").length;
  const where = one ? `in ${nn(files.length, "file")}` : `across ${nn(teams.length, "team")}`;
  const state = m.status === "STALLED" ? `Nobody has changed them since ${MONTH(since)}.` : m.status === "blocked" ? `${nn(blocked, "team")} ${blocked === 1 ? "is" : "are"} waiting on another team's code.`
    : m.status === "moving" ? "Teams are removing them." : "";
  const tix = tickets ? `${nn(tickets, "open ticket")} ${tickets === 1 ? "covers" : "cover"} them.` : "No ticket covers them yet.";
  const problems = staff.data.sections.filter((s) => /^(Collisions|Duplicates|Vague tickets)/.test(s.title) && s.rows && s.rows.length);
  return html`<div class="peek-in">
    ${head}
    ${m.replacement || m["removal date"] ? html`<p class="plan">${m.replacement ? html`<span>Use <code>${m.replacement}</code> instead</span>` : null}<${DueTag} due=${m["removal date"]} /></p>` : null}
    <p class="brief"><b>${nn(m["call sites"], "call")} ${where}.</b> ${state} ${tix}</p>
    <div class="section"><div class="section-h"><h2>What to do next</h2></div><div>
      ${!tickets ? html`<${Step} dot="held" title="Put it on someone's plate" detail=${one ? "A ticket with every file and line, ready to paste into your tracker" : `One ticket per team, ${nn(teams.length, "team")}, with every file and line`} act="Raise a ticket" onClick=${to.tickets} />` : null}
      ${one && files.length ? html`<${Step} dot="wait" title=${`Start with ${files[0].path.split("/").slice(-2).join("/")}`} detail=${`${nn(files[0]["call sites"], "call")} in ${files[0].path}${files.length > 1 ? `, then ${nn(files.length - 1, "more file")}` : ""}`} act="See the files" onClick=${() => to.team(one)} />` : null}
      ${swaps ? html`<${Step} dot="ok" title=${`${nn(swaps, "one-line swap")} ${swaps === 1 ? "is" : "are"} ready to copy`} detail="Meridian wrote the change; a person reviews it" act="Copy swaps" onClick=${() => to.team(one)} />` : null}
      ${!one && teams.length ? html`<${Step} dot="wait" title=${`Chase ${short(teams[0].team)} first: ${nn(teams[0].left, "call")} left`} detail=${`${nn(stalled, "team")} stalled${blocked ? `, ${n(blocked)} blocked` : ""}; see every team and where each stands`} act="Open the migration" onClick=${to.owner} />` : null}
      ${one ? html`<${Step} title="Follow its progress" detail="How many calls are gone, and when it should be done" act="Open the migration" onClick=${to.owner} />` : null}
    </div></div>
    <${WhyList} why=${whyOf(texts)} teams=${teams.length} go=${go} draft=${to.tickets} migration=${to.owner} />
    ${problems.length ? html`<div class="section"><div class="section-h"><h2>Ticket problems</h2><small>Fix these in your tracker</small></div></div>${problems.map((s) => html`<${Section} key=${s.title} s=${s} max=${5} />`)}` : null}
  </div>`;
}

/* ---------- The migration (API owner): which team holds the date, and why ---------- */
const STALL_WORD = { STALLED: "STALLED", blocked: "blocked", moving: "moving", done: "done" };
export function Migration({ go, params }) {
  const path = params.symbol ? `/api/owner/${encodeURIComponent(params.symbol)}` + qs({ repo: params.repo }) : null;
  const scopes = useApi("/api/scopes");
  useEffect(() => { const r = !params.symbol && scopes.data && recs(sec(scopes.data, "Retiring APIs"))[0]; if (r) go("owner", { symbol: r.symbol, repo: r.repo }, true); }, [scopes.data]);
  const { data: v, error, loading } = useApi(path);
  const [i, setI] = useState(0), [picked, setDue] = useState(null);
  const plan = planOf(scopes.data, params.repo || (v && v.scope.repo), params.symbol), due = picked ?? plan.due;
  const teams = v ? recs(sec(v, "Per team")).sort((a, b) => b.left - a.left || a.team.localeCompare(b.team)) : [];   // the most calls left first
  const reasons = v ? sec(v, "Possible reasons, for each stalled team") : null;
  const repo = v ? v.scope.repo : params.repo;
  const openTeam = (idx) => teams[idx] && go("team", { team: teams[idx].team, repo, symbol: params.symbol });
  const draft = () => go("tickets", { repo, symbol: params.symbol });
  useListKeys(teams.length, setI, openTeam, i);
  if (!path || loading) return html`<${Loading} />`;
  if (error) return html`<${Failed} error=${error} />`;
  const done = recs(sec(v, "Done"))[0] || {}, eta = recs(sec(v, "ETA"))[0] || {};
  const weeks = due ? (daysTo(due) + 1) / 7 : null;   // weeks from today to the date picked, both days counted
  const need = (left) => (weeks > 0 ? `needs ${n(Math.ceil(left / weeks))} a week` : "");
  const verdict = !due ? null : !eta.left ? ["done", "Done already", ""] : weeks <= 0 ? ["held", "That date has passed", ""]
    : eta["estimated done"] ? (Date.parse(eta["estimated done"]) <= Date.parse(due) ? ["ok", "On time", `estimated done ${fmt(eta["estimated done"])}`]
      : ["held", `Late by ${nn(Math.ceil((Date.parse(eta["estimated done"]) - Date.parse(due)) / 6048e5), "week")}`, `estimated done ${fmt(eta["estimated done"])}`])
    : !eta["removed recently"] ? ["held", "Won't make it at this pace", `nothing removed recently; it ${need(eta.left)}`]
    : ["wait", "Can't tell yet", `too few removals to project; it ${need(eta.left)}`];
  const t = teams[Math.min(i, teams.length - 1)], wait = teams.some((x) => x["waiting on"]) ? "" : " no-wait";
  const nStalled = teams.filter((x) => x.status === "STALLED").length;
  const since = (x) => (x["days since a change"] != null ? MONTH(daysBefore(v.meta.snapshot_at, x["days since a change"])) : "");
  const text = t && reasons ? reasons.texts.find((x) => x.team === t.team || x.target === t.team) : null;
  return html`<div class="content">
    <div class="list-col">
      <${DataLine} meta=${v.meta} />
      <${Head} title=${html`<code>${v.scope.symbol}</code>`} sub=${html`<span class="mono">${repo}</span> · ${nn(teams.length, "team")} still ${teams.length === 1 ? "calls" : "call"} it${plan.replacement ? html` · use <code>${plan.replacement}</code> instead` : null}`} />
      <p class="brief"><b>${n(done.removed)} of ${nn(done["call sites"], "call")} removed.</b> ${eta["estimated done"] ? `At this pace it's done by ${fmt(eta["estimated done"])}.` : "Nothing was removed recently, so there's no finish date to project."}
        ${nStalled ? ` ${nn(nStalled, "team")} ${nStalled === 1 ? "has" : "have"} stalled: pick one to see why and what to do.` : ""}</p>
      <div class="filters"><label class="sub" for="due">Removal date</label>
        <input id="due" class="field" type="date" value=${due} onInput=${(e) => setDue(e.target.value)} style=${{ flex: "0 0 auto" }} />
        ${verdict ? html`<span class="status"><span class=${"dot " + verdict[0]} aria-hidden="true"></span><span class="word">${verdict[1]}</span>${verdict[2] ? html`<span class="since">${verdict[2]}</span>` : null}</span>`
          : html`<span class="sub">Pick a date to see if the migration makes it, and what each team needs a week</span>`}
        ${plan.due && due === plan.due ? html`<span class="sub">The planned date</span>` : plan.due ? html`<button class="btn ghost sm" onClick=${() => setDue(null)}>Back to the planned ${fmt(plan.due)}</button>` : null}</div>
      <div class="section"><div class="section-h"><h2>Teams</h2><small>Most calls left first · J / K to move · Enter opens the team's list</small></div>
        <div class="list"><div class=${"cols c-team" + wait} aria-hidden="true"><span>Team</span><span class="r">Left</span><span>Status</span>${wait ? null : html`<span>Waiting on</span>`}</div>
          ${teams.map((x, idx) => html`<button key=${x.team} class=${"row c-team" + wait} aria-current=${idx === i ? "true" : "false"} onClick=${() => setI(idx)} onDoubleClick=${() => openTeam(idx)}>
            <span style=${{ minWidth: 0 }}><span class="name">${short(x.team)}</span>${x.risky || (due && x.left) ? html`<span class="sub">${[x.risky ? `${nn(x.risky, "call")} in bug-prone files` : "", due && x.left ? need(x.left) : ""].filter(Boolean).join(" · ")}</span>` : null}</span>
            <span class="r">${n(x.left)}</span><${Status} s=${x.status} since=${since(x) ? `since ${since(x)}` : ""} />
            ${wait ? null : html`<span class="sub" style=${{ whiteSpace: "normal" }}>${x["waiting on"] || "–"}</span>`}</button>`)}</div></div>
    </div>
    <aside class="peek" aria-live="polite">${t ? html`<div class="peek-in" key=${t.team}>
      <div class="pk-title"><${Status} s=${t.status} /><h2>${short(t.team)}</h2></div>
      <p class="brief"><b>${nn(t.left, "call")} left.</b> ${since(t) ? `No change since ${since(t)}.` : ""}
        ${t["waiting on"] ? ` Waiting on ${t["waiting on"]}.` : ""}${t.risky ? ` ${nn(t.risky, "call")} ${t.risky === 1 ? "is" : "are"} in files that keep needing bug fixes.` : ""}
        ${due && t.left && weeks > 0 ? ` To make your date, it ${need(t.left)}.` : ""}</p>
      <div class="section"><div class="section-h"><h2>What to do next</h2></div><div>
        <${Step} dot="wait" title=${`See ${short(t.team)}'s files`} detail="Every file and line, busiest first, with the swaps that are ready" act="Open the list" onClick=${() => openTeam(i)} />
        <${Step} title="Raise a ticket" detail="Every file and line, ready to paste into your tracker" act="Raise a ticket" onClick=${draft} />
      </div></div>
      ${text ? html`<${WhyList} why=${whyOf([text])} teams=${1} go=${go} draft=${draft} migration=${null} />
        <${TeamNote} t=${text} repo=${repo} />` : t.status === "STALLED" ? null : html`<p class="note">${short(t.team)} isn't stalled, so there's nothing to chase.</p>`}
    </div>` : null}</aside>
  </div>`;
}
/* a note to send the team, in the page's own words: where they stand, what's in the way, what to do */
function TeamNote({ t, repo }) {
  const [copied, copy] = useCopy();
  const f = t.facts || {};
  const lines = whyOf([t]).map((w) => { const [what, todo] = (WHY[w.reason] || (() => [w.reason, ""]))(w.evidence); return `- ${what}. ${todo}.`; });
  const body = `${short(f.team || t.team)}: ${nn(f.left, "call")} to ${f.symbol} left in ${repo}, with no change since ${MONTH(f.since)}.\nWhat's in the way:\n${lines.join("\n")}`;
  return html`<div class="note"><div class="src">A note for the team</div><div class="body">${body}</div>
    <div class="acts"><${CopyBtn} text=${body} id="note" label="Copy the note" copied=${copied} copy=${copy} /></div></div>`;
}

/* a draft without the unticked files: its "path:line" call sites (":line" is the file before) go, and the title's count
   follows. Lines without call sites stay as written */
function without(body, skip) {
  if (!skip.size) return body;
  let kept = 0, dropped = 0;
  const lines = body.split("\n").map((line, k) => {
    const m = k ? line.match(/^(\s*-\s*)((?:[^\s,]*:\d+)(?:, [^\s,]*:\d+)*)(.*)$/) : null;
    if (!m) return line;
    let file = "";
    const toks = m[2].split(", ").filter((t) => { file = t.slice(0, t.lastIndexOf(":")) || file; const keep = !skip.has(file); keep ? kept++ : dropped++; return keep; });
    return toks.length ? m[1] + toks.join(", ") + m[3] : null;
  }).filter((l) => l != null);
  if (dropped) lines[0] = lines[0].replace(/\b\d+( untracked)? call sites?\b/, (_, u = "") => `${kept}${u} call site${kept === 1 ? "" : "s"}`);
  return lines.join("\n");
}
/* ---------- My team (API consumer): call sites file by file, with the codemod's swaps ---------- */
export function Team({ go, params }) {
  const path = params.team ? `/api/consumer/${encodeURIComponent(params.team)}` + qs({ repo: params.repo, symbol: params.symbol }) : null;
  const scopes = useApi(params.team ? null : "/api/scopes");
  useEffect(() => { const r = scopes.data && recs(sec(scopes.data, "Retiring APIs"))[0]; if (r) go("owner", { symbol: r.symbol, repo: r.repo }, true); }, [scopes.data]);
  const { data: v, error, loading } = useApi(path);
  const tix = useApi(v ? "/api/tickets" + qs({ repo: v.scope.repo, symbol: v.scope.symbol }) : null);
  const [copied, copy] = useCopy();
  const [skip, setSkip] = useState(() => new Set());
  const tick = (f) => setSkip((o) => { const x = new Set(o); x.has(f) ? x.delete(f) : x.add(f); return x; });
  if (!path || loading) return html`<${Loading} />`;
  if (error) return html`<${Failed} error=${error} />`;
  const files = sec(v, "Call sites per file"), all = sec(v, "Diffs");
  const diffs = all && { ...all, diffs: all.diffs.filter((d) => d.body && !skip.has(d.where.slice(0, d.where.lastIndexOf(":")))) };
  const sites = files ? files.rows.reduce((a, r) => a + r[1], 0) : 0;
  const allSwaps = diffs && diffs.diffs.length ? diffs.diffs.map((d) => d.body).join("\n\n") : "";
  const mine = tix.data ? tix.data.sections.filter((s) => s.texts).map((s) => ({ ...s, texts: s.texts.filter((t) => !t.team || t.team === params.team).map((t) => ({ ...t, body: without(t.body, skip) })) })) : [];
  const link = (where) => ghFile(v.meta, v.scope.repo, where);
  const tickCell = (c, val) => (c === "path" ? html`<span class="tick-row"><label class="tick"><input type="checkbox" checked=${!skip.has(val)} onChange=${() => tick(val)} /><span class="mono">${val}</span></label><${FileLink} href=${link(val)} /></span>` : val == null ? "–" : typeof val === "number" ? n(val) : val);
  return html`<div class="content">
    <div class="list-col">
      <${DataLine} meta=${v.meta} />
      <${Head} title=${short(params.team)} sub=${html`Your checklist to get off <code>${v.scope.symbol}</code> in <span class="mono">${v.scope.repo}</span>: the files to change, a one-line swap for each, and a ticket ready to paste. Untick what you're not doing now.`} />
      <div class="figures"><${Fig} v=${n(sites)} l="call sites left" /><${Fig} v=${n(files ? files.rows.length : 0)} l="files" />
        <${Fig} v=${n((sec(v, "Blocked by") || { rows: [] }).rows.length)} l="sites blocked by others" /><${Fig} v=${n((sec(v, "You are blocking") || { rows: [] }).rows.length)} l="teams you block" /></div>
      ${files && files.rows.length ? html`<p class="sub" style=${{ whiteSpace: "normal" }}>Untick a file to leave it out of the ticket drafts and the swaps${skip.size ? ` (${n(skip.size)} left out)` : ""}.</p>` : null}
      ${v.sections.filter((s) => s.title !== "Diffs" && !(s.rows && !s.rows.length)).map((s) => html`<${Section} key=${s.title} s=${s} max=${15} cell=${s === files ? tickCell : undefined} />`)}
      ${diffs && diffs.diffs.length > 1 ? html`<div class="acts"><${CopyBtn} text=${allSwaps} id="all" label=${`Copy all ${diffs.diffs.length} swaps`} copied=${copied} copy=${copy} /></div>` : null}
      ${diffs && diffs.diffs.length ? html`<${Section} s=${diffs} link=${link} />` : null}
      <p class="sub" style=${{ whiteSpace: "normal" }}>A call inside an <code>except</code> block has no swap: a person decides the handling.</p>
    </div>
    <aside class="peek"><div class="peek-in">
      <div class="pk-title"><h2>Tickets for ${short(params.team)}</h2><span class="sub" style=${{ whiteSpace: "normal" }}>Copy a draft or rewrite into your tracker; Meridian reads what happens to it</span></div>
      ${tix.loading ? html`<${Loading} what="Reading ticket tools" />` : mine.some((s) => s.texts.length) ? mine.filter((s) => s.texts.length).map((s) => html`<${Section} key=${s.title} s=${s} />`) : html`<p class="empty-note">No ticket suggestions for this team.</p>`}
    </div></aside>
  </div>`;
}

/* ---------- Check a push (developer): how closely to review a change, from the live model ----------
   The stored P1-P9 notes aren't shown: no real repository has push checks yet, and a made-up sample helps no one */
/* Three real Spark commits from the model's validation year, high to low (Model-Pipeline/reports/champion/
   champion_val_scores.csv: 96th, 50th and 10th percentile). The first is deploy.toml's smoke commit */
const EXAMPLES = [
  ["apache/spark", "3d819389819557523f373c192f88a594b665734d", "riskier: a later fix traced a bug back to it"],
  ["apache/spark", "f7d47e83ce524b88939c3d33168c199a136dabb6", "a typical change"],
  ["apache/spark", "5fff2427ccb8183e66b9ad095ae6376515e993bc", "a one-line change"],
];
/* The score as a reviewer reads it: a priority and a plain reason, never the model's numbers (a ranking among past
   Spark changes, so the bands are shares of them: the top fifth is high, the bottom two fifths low) */
function priority(p) {
  if (p >= 0.8) return { word: "High", dot: "held", how: "review closely" };
  if (p >= 0.4) return { word: "Medium", dot: "wait", how: "a normal review" };
  return { word: "Low", dot: "ok", how: "a light review is enough" };
}
export function Push() {
  const [score, setScore] = useState({});
  const [ex, setEx] = useState(0);
  const [made, setMade] = useState("paste");   // your own change, a past commit, or a push the visitor makes up (build.js)
  const run = (body) => {
    setScore({ loading: true });
    fetch(RISK + "/score", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
      .then((r) => r.json().then((j) => (r.ok ? setScore({ data: j }) : setScore({ error: j.error || `the risk service answered ${r.status}` }))))
      .catch(() => setScore({ error: "the risk service didn't answer" }));
  };
  const s = score.data, pr = s ? priority(s.percentile_val) : null;
  return html`<div class="content single"><div class="list-col">
    <${Head} title="Check a push" sub="How closely to review a change before you merge, learned from which past Spark changes later needed a bug fix. A suggestion for the reviewer: it never blocks a merge." />
    <div class="review">
      <div class="seg" role="group" aria-label="What to check">${[["paste", "Paste your change"], ["past", "A past Spark commit"], ["made", "Make one up"]].map(([k, l]) =>
        html`<button key=${l} aria-pressed=${made === k} disabled=${score.loading} onClick=${() => { setMade(k); setScore({}); }}>${l}</button>`)}</div>
      ${made === "paste" ? html`<${PasteChange} run=${run} busy=${score.loading} />` : made === "made" ? html`<${BuildPush} run=${run} busy=${score.loading} />` : html`<div class="review-pick"><label class="repo-pick"><span class="sub">Commit</span><select id="example" value=${ex} disabled=${score.loading} onChange=${(e) => { setEx(+e.target.value); setScore({}); }}>
        ${EXAMPLES.map(([r, c, why], k) => html`<option key=${c} value=${k}>${r} ${c.slice(0, 7)} · ${why}</option>`)}</select></label>
        <button class="btn" onClick=${() => run({ repo: EXAMPLES[ex][0], sha: EXAMPLES[ex][1] })} disabled=${score.loading}>${score.loading ? "Checking…" : "Check it"}</button></div>`}
      ${s ? html`<div class="review-out" aria-live="polite"><div class="score"><b>${pr.word}</b><span class="status"><span class=${"dot " + pr.dot} aria-hidden="true"></span><span class="word">${pr.how}</span></span></div>
        <p class="sub" style=${{ whiteSpace: "normal" }}>More likely to bring a bug than ${Math.round(s.percentile_val * 100)} of every 100 past Spark changes.</p>
        <dl class="kv"><dt>Size</dt><dd>${s.p9.alert ? "Large: touches many lines across many files, so ask for a second reviewer" : "Usual size for this codebase"}</dd></dl></div>`
        : score.error ? html`<div class="state err" role="alert">${score.error}</div>` : null}
    </div>
  </div></div>`;
}

/* ---------- Raise a ticket (leads): the tickets a team is missing, written from the code, and the ones to fix ----------
   Meridian never files anything: a ticket is copied into the team's tracker as Plain text, Jira or Slack */
const NO_DRAFT = /^Draft ticket for [^:]+:\s*/;
/* one missing ticket: a title and two lines a lead reads at a glance; the full text (every file and line) folds away */
/* GitHub takes a new issue's text in its URL, which has a length limit: a long ticket keeps its first lines and says
   where the rest is */
const ISSUE_MAX = 6000;
function issueUrl(newIssue, title, body) {
  let text = body;
  if (text.length > ISSUE_MAX) {
    const lines = text.split("\n"), kept = [];
    for (const l of lines) { if (kept.join("\n").length + l.length > ISSUE_MAX) break; kept.push(l); }
    text = kept.join("\n") + `\n\n… and ${lines.length - kept.length} more lines: copy the full ticket from Meridian's Raise a ticket page.`;
  }
  return `${newIssue}?${new URLSearchParams({ title, body: text })}`;
}
/* A missing ticket as a team would write it: why, what to do, the files by size, when it's done, a rough size. No line
   numbers (they go stale with the first commit): one link to the team's page in Meridian has every line and the swaps.
   Built from the draft's facts (views.py), so it says nothing the data doesn't */
const MIN_A_CALL = 10;   // My work's estimate: about 10 minutes a call
const estimate = (calls) => { const h = Math.round(calls * MIN_A_CALL / 30) / 2; return h < 1 ? "under an hour" : `about ${h} ${h === 1 ? "hour" : "hours"}`; };
function ticketDoc(t, symbol, repo, teamPage, plan = {}) {
  const f = t.facts || {}, team = short(f.team || t.team);
  if (!f.count) return null;
  const files = [...(f.files || [])].sort((a, b) => b.sites - a.sites || a.path.localeCompare(b.path));
  const top = files.slice(0, 3), rest = files.slice(3), restCalls = rest.reduce((a, x) => a + x.sites, 0);
  const first = files[0], tail = (p) => p.split("/").pop();
  return {
    title: `Replace ${symbol} in ${team}: ${nn(f.count, "call")} in ${nn(files.length, "file")}`,
    sections: [
      ["Why", [`\`${symbol}\` is being retired in ${repo}${plan.due ? ` and removed on ${fmt(plan.due)}` : ""}. ${team} still calls it ${f.count === 1 ? "once" : `${n(f.count)} times`}, and no ticket covers this work yet.`]],
      ["What to do", [`Replace each call with ${plan.replacement ? `\`${plan.replacement}\`` : "its replacement"}.${first && files.length > 1 ? ` Start with \`${tail(first.path)}\`, which holds ${n(first.sites)} of the ${n(f.count)}.` : ""}`]],
      ["Files", [...top.map((x) => ({ path: x.path, text: `: ${nn(x.sites, "call")}` })),
        ...(rest.length ? [rest.every((x) => x.sites === 1) ? `${nn(rest.length, "more file")} with 1 call each` : `${nn(rest.length, "more file")}, ${nn(restCalls, "call")}`] : [])],
        teamPage ? `Every line, with the ready-made swaps: ${teamPage}` : null],
      ["Done when", [`Nothing in ${team} calls \`${symbol}\``, "The tests pass", ...(plan.due ? [`Merged before ${fmt(plan.due)}`] : [])]],
      ["Estimate", [`${estimate(f.count).replace(/^./, (c) => c.toUpperCase())} (about ${MIN_A_CALL} minutes a call)`]],
    ],
  };
}
/* the ticket in each tracker's markup. md is GitHub's (title apart, files linked); the others carry the title */
function renderTicket(doc, form, link) {
  const code = (s) => (form === "md" ? s : form === "jira" ? s.replace(/`([^`]+)`/g, "{{$1}}") : form === "slack" ? s : s.replace(/`/g, ""));
  const head = { md: (h) => `### ${h}`, jira: (h) => `*${h}*`, slack: (h) => `*${h}*`, plain: (h) => h }[form];
  const bullet = { md: "- ", jira: "* ", slack: "• ", plain: "- " }[form];
  const item = (x) => (typeof x === "string" ? code(x) : form === "md" && link(x.path) ? `[${x.path}](${link(x.path)})${x.text}` : `${x.path}${x.text}`);
  const out = form === "md" ? [] : [form === "jira" ? `h3. ${doc.title}` : form === "slack" ? `*${doc.title}*` : doc.title, ""];
  for (const [h, lines, after] of doc.sections) {
    out.push(head(h));
    lines.forEach((l) => out.push(lines.length > 1 || h === "Files" || h === "Done when" ? bullet + item(l) : item(l)));
    if (after) out.push("", code(after));
    out.push("");
  }
  return out.join("\n").trim();
}
function TicketCard({ t, symbol, repo, id, copied, copy, newIssue, link, teamPage, plan }) {
  const f = t.facts || {};
  const files = [...(f.files || [])].sort((a, b) => b.sites - a.sites);
  const doc = ticketDoc(t, symbol, repo, teamPage, plan);
  const title = doc ? doc.title : t.body.split("\n")[0].replace(NO_DRAFT, "");
  const [open, setOpen] = useState(false), [edit, setEdit] = useState(false), [text, setText] = useState(null), [form, setForm] = useState("jira");
  const fallback = bySite([title, ...t.body.split("\n").slice(1)].join("\n"));
  const plain = doc ? renderTicket(doc, "plain", link) : fallback;
  const src = text ?? plain;
  const out = text == null && doc ? renderTicket(doc, form, link) : FORMATS[form][1](src);
  const issue = text == null && doc ? [title, renderTicket(doc, "md", link)] : [src.split("\n")[0].trim() || title, src.split("\n").slice(1).join("\n").trim()];
  const top = files.slice(0, 3);
  return html`<div class="ticket">
    <div class="ticket-h"><b>${title}</b>
      <span class="sub">${files.length ? html`${doc ? `${estimate(f.count)} · ` : ""}start with ${top.map((x, k) => html`<${React.Fragment} key=${x.path}>${k ? ", " : ""}<${FileLink} href=${link(x.path)} title=${x.path}>${x.path.split("/").slice(-2).join("/")}</${FileLink}><//>`)}${files.length > 3 ? ", …" : ""}` : `For ${short(t.team)}`}</span>
      <span class="sub">No ticket covers this work yet, so the team may not know it's theirs.</span></div>
    ${open ? (edit ? html`<textarea class="field" aria-label="Edit the ticket" value=${src} onChange=${(e) => setText(e.target.value)} />`
      : html`<pre class="ticket-body">${out}</pre>`) : null}
    <div class="ticket-acts">${newIssue ? html`<a class="btn" href=${issueUrl(newIssue, issue[0], issue[1])} target="_blank" rel="noopener noreferrer">Open as a GitHub issue<${Icon} d=${IC.ext} size=${13} /></a>` : null}
      <${CopyBtn} text=${out} id=${id} label="Copy ticket" copied=${copied} copy=${copy} />
      <div class="seg" role="group" aria-label="Copy as">${Object.entries(FORMATS).map(([k, [l]]) =>
        html`<button key=${k} aria-pressed=${form === k} onClick=${() => setForm(k)}>${l}</button>`)}</div>
      <button class="btn ghost" onClick=${() => { setOpen(!open || edit); setEdit(false); }}>${open && !edit ? "Hide the ticket" : "Show the ticket"}</button>
      <button class="btn ghost" onClick=${() => { setOpen(true); setEdit(!edit); }}>${edit ? "Done" : "Edit"}</button></div>
  </div>`;
}
export function Tickets({ params, team }) {
  const { data: v, error, loading } = useApi("/api/tickets" + qs({ repo: params.repo, symbol: params.symbol }));
  const [copied, copy] = useCopy();
  const sys = useSystem(), newIssue = sys && sys.links && sys.links.new_issue;
  const [mineOnly, setMineOnly] = useState(false);
  const scopes = useApi("/api/scopes");
  if (loading) return html`<${Loading} />`;
  if (error) return html`<${Failed} error=${error} />`;
  const symbol = v.scope.symbol, by = (p) => v.sections.find((s) => p.test(s.title)), plan = planOf(scopes.data, v.scope.repo, symbol);
  const allDrafts = (by(/^Drafts$/) || { texts: [] }).texts;
  const hasMine = team && allDrafts.some((t) => t.team === team);
  const drafts = mineOnly && hasMine ? allDrafts.filter((t) => t.team === team) : allDrafts;
  const link = (path) => ghFile(v.meta, v.scope.repo, path);
  const rewrites = (by(/^Suggested rewrites/) || { texts: [] }).texts;
  const vague = recs(by(/^Vague tickets/)), wrong = recs(by(/^Wrong owner/));
  const fix = [...vague.map((r, k) => ({ ticket: r.ticket, problem: `Too vague for a team to act on: ${String(r.problem).replace(/\.$/, "")}.`,
    rewrite: rewrites.find((x) => x.target === r.ticket) || rewrites[k] })),
    ...wrong.map((r) => ({ ticket: r.ticket, problem: `Some of its calls belong to ${short(r.team)}, which the ticket doesn't name. Add them, or raise one for them.` }))];
  return html`<div class="content single"><div class="list-col">
    <${DataLine} meta=${v.meta} />
    <${Head} title="Raise a ticket" sub=${html`<span>For <code>${symbol}</code> in <span class="mono">${v.scope.repo}</span>: the tickets your tracker is missing, written from the code. Open one as a GitHub issue, or copy it into Jira or Slack. Meridian never files anything itself.</span>`} />
    ${hasMine ? html`<div class="filters"><${TeamSeg} team=${team} mine=${mineOnly} set=${setMineOnly} count=${allDrafts.filter((t) => t.team === team).length} total=${allDrafts.length} /></div>` : null}
    ${drafts.length ? html`<div class="section"><div class="section-h"><h2>Tickets to raise</h2><small>${nn(drafts.length, "team")} with work and no ticket</small></div>
      <div class="tickets">${drafts.map((t, k) => html`<${TicketCard} key=${t.team || k} t=${t} symbol=${symbol} repo=${v.scope.repo} id=${"t" + k} copied=${copied} copy=${copy} newIssue=${newIssue} link=${link} plan=${plan}
        teamPage=${t.team ? `${location.origin}${location.pathname}#/team/${encodeURIComponent(t.team)}?${new URLSearchParams({ repo: v.scope.repo, symbol })}` : null} />`)}</div></div>` : null}
    ${fix.length ? html`<div class="section"><div class="section-h"><h2>Tickets to fix</h2><small>Already in your tracker, but they won't get the work done as written</small></div>
      <div class="tickets">${fix.map((x, k) => html`<div class="ticket" key=${x.ticket + k}><div class="ticket-h"><b class="mono">${x.ticket}</b><span class="sub">${x.problem}</span></div>
        ${x.rewrite ? html`<div class="ticket-acts"><${CopyBtn} text=${x.rewrite.body} id=${"r" + k} label="Copy the rewrite" copied=${copied} copy=${copy} /></div>` : null}</div>`)}</div></div>` : null}
    ${!drafts.length && !fix.length ? html`<p class="brief"><b>Nothing to raise.</b> Every team with work on <code>${symbol}</code> has a ticket, and none needs fixing.</p>` : null}
  </div></div>`;
}
