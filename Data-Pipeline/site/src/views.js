/* The four doors of 02-product, each one views.py endpoint: staff, owner, consumer, push, plus the ticket tools. */
import React, { useState, useEffect } from "react";
import { html, useApi, qs, sec, recs, n, nn, fmt, short, Status, useCopy, CopyBtn, useListKeys, Loading, Failed, DataLine, Section, RISK } from "./lib.js";
import { BuildPush } from "./build.js";

const Head = ({ title, sub, children }) => html`<div class="head"><div><h1>${title}</h1>${sub ? html`<p>${sub}</p>` : null}</div>${children}</div>`;
const Fig = ({ v, l, cls }) => html`<div class="fig"><b class=${cls || ""}>${v}</b><span>${l}</span></div>`;

const STATUS_WORD = { STALLED: "Stalled", blocked: "Blocked", moving: "Moving", done: "Done" };
/* a lead asks Meridian to track an API their company is retiring: it stores the API and the team's repo, never a person */
function RetireForm({ repos, all, onTracked, onSaved, onCancel }) {
  const [f, setF] = useState({ repo: "", name: "", module: "", replacement: "", due: "" });
  const [busy, setBusy] = useState(false), [why, setWhy] = useState("");
  const repo = f.repo || repos[0] || "";   // the repositories can arrive after the form opens (Home's links)
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const F = (k, l, props) => html`<label htmlFor=${"rt-" + k}>${l}<input id=${"rt-" + k} class="field" value=${f[k]} onInput=${set(k)} ...${props} /></label>`;
  const submit = (e) => {
    e.preventDefault();
    const body = Object.fromEntries(Object.entries({ ...f, repo }).map(([k, v]) => [k, v.trim()]).filter(([, v]) => v));   // optional fields left out, not sent empty
    const have = all.find((r) => r.repo === body.repo && r.symbol === body.name);
    if (have) { setWhy(`Already tracked: ${body.name} in ${body.repo} is selected in the list below.`); return onTracked(have); }
    setBusy(true); setWhy("");
    fetch("/api/retire", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
      .then((r) => r.json()).catch(() => ({ saved: false, why: "Meridian couldn't save the request just now. Try again in a minute." }))
      .then((j) => { setBusy(false); j.saved ? onSaved(j.request) : setWhy(j.why || "Meridian couldn't save the request."); });
  };
  return html`<form id="retire-form" class="retire" onSubmit=${submit} aria-labelledby="retire-h">
    <div><h2 id="retire-h">Retire an API</h2><p class="sub" style=${{ whiteSpace: "normal" }}>Meridian finds every call site of it, by team, on the next pipeline run.</p></div>
    <div class="retire-f">
      <label htmlFor="rt-repo">Repository<select id="rt-repo" class="field" required autoFocus value=${repo} onChange=${set("repo")}>
        ${repos.map((r) => html`<option key=${r} value=${r}>${r}</option>`)}</select></label>
      ${F("name", "API name", { required: true, placeholder: "url", spellCheck: false })}
      ${F("module", "Module", { required: true, placeholder: "django.conf.urls", spellCheck: false })}
      ${F("replacement", "Replacement (optional)", { placeholder: "django.urls.re_path", spellCheck: false })}
      ${F("due", "Removal date (optional)", { type: "date" })}
    </div>
    ${why ? html`<div class="state err" role="alert">${why}</div>` : null}
    <div class="acts"><button class="btn" type="submit" disabled=${busy}>${busy ? "Saving…" : "Start tracking"}</button>
      <button class="btn ghost" type="button" onClick=${onCancel}>Cancel</button></div>
  </form>`;
}
/* ---------- Retirements (staff engineer): every retiring API, and the cross-team work it hides ---------- */
export function Retirements({ go, params }) {
  const { data: sc, error, loading } = useApi("/api/scopes");
  const RANK = { STALLED: 0, blocked: 1, moving: 2, done: 3 };   // stalled first, then the most call sites (the API's order)
  const all = sc ? recs(sec(sc, "Retiring APIs")).sort((a, b) => (RANK[a.status] ?? 4) - (RANK[b.status] ?? 4)) : [];
  const [only, setOnly] = useState(""), [q, setQ] = useState("");
  const rows = all.filter((r) => (!only || r.status === only) && (r.symbol + " " + r.repo).toLowerCase().includes(q.trim().toLowerCase()));
  const kinds = Object.keys(RANK).filter((k) => all.some((r) => r.status === k));
  const start = Math.max(0, rows.findIndex((r) => r.repo === params.repo && r.symbol === params.symbol));
  const [i, setI] = useState(start);
  useEffect(() => setI(start), [sc]);
  const m = rows[Math.min(i, rows.length - 1)];
  const open = (idx) => rows[idx] && go("owner", { symbol: rows[idx].symbol, repo: rows[idx].repo });
  useListKeys(rows.length, setI, open, i);
  const home = useApi("/api/home");
  const [adding, setAdding] = useState(false), [saved, setSaved] = useState(null), [reqs, setReqs] = useState(null);
  // not lib's cached get: a new request must show at once. The sample-data server has no list (404), so it stays hidden
  const loadReqs = () => fetch("/api/requests").then((r) => (r.ok ? r.json() : {})).then((j) => setReqs(j.requests || []), () => setReqs([]));
  useEffect(() => { loadReqs(); }, []);
  if (loading) return html`<${Loading} />`;
  if (error) return html`<${Failed} error=${error} />`;
  const total = all.reduce((a, r) => a + r["call sites"], 0);
  const repos = [...new Set([...all.map((r) => r.repo), ...((home.data && home.data.links) || []).map(([, href]) => new URLSearchParams(href.split("?")[1] || "").get("repo"))])].filter(Boolean);
  return html`<div class="content">
    <div class="list-col">
      <${DataLine} meta=${sc.meta} />
      <${Head} title="Retirements" sub="Pick the migration that needs you first: stalled ones are on top. Open one to see which team to chase, and why.">
        <div class="figures"><${Fig} v=${n(all.length)} l="APIs being retired" /><${Fig} v=${n(total)} l="call sites left" />
          <button class="btn" style=${{ alignSelf: "center" }} aria-expanded=${adding} aria-controls="retire-form" onClick=${() => { setAdding(!adding); setSaved(null); }}>Retire an API</button></div></${Head}>
      ${adding ? html`<${RetireForm} repos=${repos} all=${all} onCancel=${() => setAdding(false)}
        onTracked=${(r) => { setOnly(""); setQ(""); setI(all.indexOf(r)); }} onSaved=${(r) => { setAdding(false); setSaved(r); loadReqs(); }} />` : null}
      ${saved ? html`<p class="sub" role="status" style=${{ whiteSpace: "normal" }}>Saved: <code>${saved.name}</code> in ${saved.repo}. It appears here after the next pipeline run.</p>` : null}
      <div class="filters"><input class="field" type="search" placeholder="Find an API or repository" aria-label="Find an API or repository" value=${q}
          onInput=${(e) => { setQ(e.target.value); setI(0); }} onKeyDown=${(e) => e.key === "Escape" && (setQ(""), setI(0))} />
        ${kinds.length > 1 ? html`<div class="seg" role="group" aria-label="Status">${[["", "All", all.length], ...kinds.map((k) => [k, STATUS_WORD[k], all.filter((r) => r.status === k).length])].map(([k, l, c]) =>
          html`<button key=${k} aria-pressed=${only === k} onClick=${() => { setOnly(k); setI(0); }}>${l} <span class="muted">${n(c)}</span></button>`)}</div>` : null}</div>
      <div class="section"><div class="section-h"><h2>APIs</h2><small>Most call sites first · J / K to move · Enter opens the migration</small></div>
        <div class="list">
          <div class="cols c-scope" aria-hidden="true"><span>API</span><span>Status</span><span class="r">Call sites</span><span class="r">Teams</span></div>
          ${rows.length ? rows.map((r, idx) => html`<button key=${r.repo + r.symbol} class="row c-scope" aria-current=${idx === i ? "true" : "false"} onClick=${() => setI(idx)} onDoubleClick=${() => open(idx)}>
            <span style=${{ minWidth: 0 }}><span class="name mono">${r.symbol}</span><span class="sub mono">${r.repo}</span></span>
            <${Status} s=${r.status} since=${r["stalled teams"] ? `${n(r["stalled teams"])} of ${n(r.teams)}` : ""} />
            <span class="r">${n(r["call sites"])}</span><span class="r muted">${n(r.teams)}</span></button>`) : html`<p class="empty">${all.length ? "No API matches." : "No API being retired has call sites left."}</p>`}
        </div></div>
      ${reqs && reqs.length ? html`<div class="section"><div class="section-h"><h2>Requested</h2><small>Asked for here; tracked from the next pipeline run</small></div>
        <div class="list">${reqs.map((r) => html`<div class="row" key=${r.repo + r.name + r.asked} style=${{ cursor: "default", display: "grid", gridTemplateColumns: "minmax(0, 1fr) auto", gap: "12px" }}>
          <span style=${{ minWidth: 0 }}><span class="name"><span class="mono">${r.name}</span> <span class="muted">· ${r.repo}</span></span>
            <span class="sub">asked ${fmt(r.asked)}${r.due ? ` · removal date ${fmt(r.due)}` : ""}</span></span>
          <span class="status"><span class="dot wait" aria-hidden="true"></span><span class="word">Waiting for the pipeline</span></span></div>`)}</div></div>` : null}
    </div>
    <aside class="peek" aria-live="polite">${m ? html`<${StaffPeek} key=${m.repo + m.symbol} m=${m} go=${go} />` : null}</aside>
  </div>`;
}
/* the migration in brief, to choose which one to open: who's stuck and why. The ticket audit (untracked call sites,
   unconnected teams) listed every call site by id when a repo has no tracker; its drafts live in Ticket tools */
function StaffPeek({ m, go }) {
  const { data: v, error, loading } = useApi(`/api/owner/${encodeURIComponent(m.symbol)}` + qs({ repo: m.repo }));
  const teams = (v ? recs(sec(v, "Per team")) : []).sort((a, b) => (a.status !== "STALLED") - (b.status !== "STALLED") || b.left - a.left), done = v ? recs(sec(v, "Done"))[0] || {} : {}, eta = v ? recs(sec(v, "ETA"))[0] || {} : {};
  const why = Object.fromEntries(((v && sec(v, "Possible reasons, for each stalled team")) || { texts: [] }).texts
    .map((t) => [t.team, ((t.facts && t.facts.reasons) || []).map((r) => r.reason).join(" · ")]));
  return html`<div class="peek-in">
    <div class="pk-title"><h2><code>${m.symbol}</code> <span class="muted mono" style=${{ fontSize: "13px", fontWeight: 400 }}>· ${m.repo}</span></h2>
      ${v ? html`<span class="sub">${n(done.removed)} of ${n(done["call sites"])} call sites removed · ${eta["estimated done"] ? `done by ${fmt(eta["estimated done"])}` : "no ETA yet"}</span>` : null}</div>
    <div class="acts" style=${{ flexWrap: "wrap" }}><button class="btn" onClick=${() => go("owner", { symbol: m.symbol, repo: m.repo })}>Open the migration <kbd>↵</kbd></button>
      <button class="btn ghost" onClick=${() => go("tickets", { repo: m.repo, symbol: m.symbol })}>Ticket tools</button></div>
    ${loading ? html`<${Loading} what="Loading this API" />` : error ? html`<${Failed} error=${error} />` : html`
      <div class="section"><div class="section-h"><h2>Teams</h2><small>Stalled first, then the most call sites left</small></div>
        <div class="list">${teams.slice(0, 6).map((t) => html`<div class="row" key=${t.team} style=${{ cursor: "default", display: "grid", gridTemplateColumns: "1fr auto auto", gap: "12px" }}>
          <span style=${{ minWidth: 0 }}><span class="name">${short(t.team)}</span>${why[t.team] ? html`<span class="sub" style=${{ whiteSpace: "normal" }}>${why[t.team]}</span>` : null}</span>
          <span class="r">${n(t.left)} left</span><${Status} s=${t.status} /></div>`)}
        ${teams.length > 6 ? html`<p class="sub">and ${n(teams.length - 6)} more in the migration</p>` : null}</div></div>`}
  </div>`;
}

/* ---------- The migration (API owner): which team holds the date, and why ---------- */
const STALL_WORD = { STALLED: "STALLED", blocked: "blocked", moving: "moving", done: "done" };
export function Migration({ go, params }) {
  const path = params.symbol ? `/api/owner/${encodeURIComponent(params.symbol)}` + qs({ repo: params.repo }) : null;
  const scopes = useApi(params.symbol ? null : "/api/scopes");
  useEffect(() => { const r = scopes.data && recs(sec(scopes.data, "Retiring APIs"))[0]; if (r) go("owner", { symbol: r.symbol, repo: r.repo }, true); }, [scopes.data]);
  const { data: v, error, loading } = useApi(path);
  const [i, setI] = useState(0), [due, setDue] = useState("");
  const teams = v ? recs(sec(v, "Per team")) : [];
  const reasons = v ? sec(v, "Possible reasons, for each stalled team") : null;
  const repo = v ? v.scope.repo : params.repo;
  const openTeam = (idx) => teams[idx] && go("team", { team: teams[idx].team, repo, symbol: params.symbol });
  useListKeys(teams.length, setI, openTeam, i);
  if (!path || loading) return html`<${Loading} />`;
  if (error) return html`<${Failed} error=${error} />`;
  const done = recs(sec(v, "Done"))[0] || {}, eta = recs(sec(v, "ETA"))[0] || {};
  const weeks = due ? (Date.parse(due) - Date.now()) / 6048e5 : null;   // weeks from today to the date picked
  const need = (left) => (weeks > 0 ? `needs ${n(Math.ceil(left / weeks))} a week` : "");
  const verdict = !due ? null : !eta.left ? ["done", "Done already", ""] : weeks <= 0 ? ["held", "That date has passed", ""]
    : eta["estimated done"] ? (Date.parse(eta["estimated done"]) <= Date.parse(due) ? ["ok", "On time", `estimated done ${fmt(eta["estimated done"])}`]
      : ["held", `Late by ${n(Math.ceil((Date.parse(eta["estimated done"]) - Date.parse(due)) / 6048e5))} weeks`, `estimated done ${fmt(eta["estimated done"])}`])
    : !eta["removed recently"] ? ["held", "Won't make it at this pace", `nothing removed recently; it ${need(eta.left)}`]
    : ["wait", "Can't tell yet", `too few removals to project; it ${need(eta.left)}`];
  const t = teams[Math.min(i, teams.length - 1)], wait = teams.some((x) => x["waiting on"]) ? "" : " no-wait";
  const text = t && reasons ? reasons.texts.find((x) => x.team === t.team || x.target === t.team) : null;
  return html`<div class="content">
    <div class="list-col">
      <${DataLine} meta=${v.meta} />
      <${Head} title=${html`<code>${v.scope.symbol}</code>`} sub=${html`Which team holds the date, and why. Set a removal date, then copy a note for the team that's stuck. <span class="mono">${repo}</span> · ${nn(teams.length, "consuming team")}`} />
      <div class="figures">
        <${Fig} v=${`${n(done.removed)} / ${n(done["call sites"])}`} l="call sites removed" />
        <${Fig} v=${eta["estimated done"] ? fmt(eta["estimated done"]) : "No ETA yet"} l=${eta["estimated done"] ? "estimated done" : "too few removals to project"} />
        <${Fig} v=${n(teams.filter((x) => x.status === "STALLED").length)} l=${teams.filter((x) => x.status === "STALLED").length === 1 ? "team stalled" : "teams stalled"} />
      </div>
      <div class="filters"><label class="sub" for="due">Removal date</label>
        <input id="due" class="field" type="date" value=${due} onInput=${(e) => setDue(e.target.value)} style=${{ flex: "0 0 auto" }} />
        ${verdict ? html`<span class="status"><span class=${"dot " + verdict[0]} aria-hidden="true"></span><span class="word">${verdict[1]}</span>${verdict[2] ? html`<span class="since">${verdict[2]}</span>` : null}</span>`
          : html`<span class="sub">Pick a date to see if the migration makes it, and what each team needs a week</span>`}</div>
      <div class="section"><div class="section-h"><h2>Teams</h2><small>J / K to move · Enter opens the team's list</small></div>
        <div class="list"><div class=${"cols c-team" + wait} aria-hidden="true"><span>Team</span><span class="r">Left</span><span>Status</span>${wait ? null : html`<span>Waiting on</span>`}</div>
          ${teams.map((x, idx) => html`<button key=${x.team} class=${"row c-team" + wait} aria-current=${idx === i ? "true" : "false"} onClick=${() => setI(idx)} onDoubleClick=${() => openTeam(idx)}>
            <span style=${{ minWidth: 0 }}><span class="name">${x.team}</span>${x.risky || (due && x.left) ? html`<span class="sub">${[x.risky ? `${n(x.risky)} in bug-prone files` : "", due && x.left ? need(x.left) : ""].filter(Boolean).join(" · ")}</span>` : null}</span>
            <span class="r">${n(x.left)}</span><${Status} s=${x.status} since=${x["days since a change"] != null ? `${n(x["days since a change"])}d` : ""} />
            ${wait ? null : html`<span class="sub" style=${{ whiteSpace: "normal" }}>${x["waiting on"] || "–"}</span>`}</button>`)}</div></div>    </div>
    <aside class="peek" aria-live="polite">${t ? html`<div class="peek-in" key=${t.team}>
      <div class="pk-title"><${Status} s=${t.status} /><h2>${t.team}</h2><span class="sub">${n(t.left)} call sites left${t["days since a change"] != null ? ` · no change in ${n(t["days since a change"])} days` : ""}</span></div>
      ${text ? html`<${Reasons} t=${text} />` : html`<p class="note">${t.status === "STALLED" ? "No reasons stored for this team." : `${t.team} isn't stalled, so there are no reasons to rank.`}</p>`}
      <div class="acts"><button class="btn" onClick=${() => openTeam(i)}>Open ${short(t.team)}'s list <kbd>↵</kbd></button></div>
    </div>` : null}</aside>
  </div>`;
}
/* the stored note says "in the auditor's order" (docs/model/agents/decisions.md: never "most likely first"); a team
   lead reads it, so the screen and the copy say the same thing in plain words */
const plain = (body) => body.replace("in the auditor's order", "in the order Meridian checks them");
function Reasons({ t }) {
  const [copied, copy] = useCopy();
  const list = (t.facts && t.facts.reasons) || [];
  return html`<div>
    ${list.length ? html`<div class="reasons">${list.map((r, k) => html`<div class="reason" key=${r.reason}><div class="reason-h"><span style=${{ color: "var(--text)" }}>${k + 1}. ${r.reason}</span><span class="muted">${n(r.evidence)} ${r.evidence === 1 ? "piece" : "pieces"} of evidence</span></div></div>`)}
      <p class="sub" style=${{ whiteSpace: "normal" }}>In the order Meridian checks them: reasons, not likelihoods.</p></div>` : null}
    <div class="acts" style=${{ marginTop: "8px" }}><${CopyBtn} text=${plain(t.body)} id="note" label="Copy note for the team" copied=${copied} copy=${copy} /></div>
  </div>`;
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
  const tickCell = (c, val) => (c === "path" ? html`<label class="tick"><input type="checkbox" checked=${!skip.has(val)} onChange=${() => tick(val)} /><span class="mono">${val}</span></label>` : val == null ? "–" : typeof val === "number" ? n(val) : val);
  return html`<div class="content">
    <div class="list-col">
      <${DataLine} meta=${v.meta} />
      <${Head} title=${short(params.team)} sub=${html`Your checklist to get off <code>${v.scope.symbol}</code> in <span class="mono">${v.scope.repo}</span>: the files to change, a one-line swap for each, and a ticket ready to paste. Untick what you're not doing now.`} />
      <div class="figures"><${Fig} v=${n(sites)} l="call sites left" /><${Fig} v=${n(files ? files.rows.length : 0)} l="files" />
        <${Fig} v=${n((sec(v, "Blocked by") || { rows: [] }).rows.length)} l="sites blocked by others" /><${Fig} v=${n((sec(v, "You are blocking") || { rows: [] }).rows.length)} l="teams you block" /></div>
      ${files && files.rows.length ? html`<p class="sub" style=${{ whiteSpace: "normal" }}>Untick a file to leave it out of the ticket drafts and the swaps${skip.size ? ` (${n(skip.size)} left out)` : ""}.</p>` : null}
      ${v.sections.filter((s) => s.title !== "Diffs" && !(s.rows && !s.rows.length)).map((s) => html`<${Section} key=${s.title} s=${s} max=${15} cell=${s === files ? tickCell : undefined} />`)}
      ${diffs && diffs.diffs.length > 1 ? html`<div class="acts"><${CopyBtn} text=${allSwaps} id="all" label=${`Copy all ${diffs.diffs.length} swaps`} copied=${copied} copy=${copy} /></div>` : null}
      ${diffs && diffs.diffs.length ? html`<${Section} s=${diffs} />` : null}
      <p class="sub" style=${{ whiteSpace: "normal" }}>A call inside an <code>except</code> block has no swap: a person decides the handling.</p>
    </div>
    <aside class="peek"><div class="peek-in">
      <div class="pk-title"><h2>Tickets for ${short(params.team)}</h2><span class="sub" style=${{ whiteSpace: "normal" }}>Copy a draft or rewrite into your tracker; Meridian reads what happens to it</span></div>
      ${tix.loading ? html`<${Loading} what="Reading ticket tools" />` : mine.some((s) => s.texts.length) ? mine.filter((s) => s.texts.length).map((s) => html`<${Section} key=${s.title} s=${s} />`) : html`<p class="empty-note">No ticket suggestions for this team.</p>`}
    </div></aside>
  </div>`;
}

/* ---------- Check a push (developer): the stored P1–P9 notes, and the model's risk as a ranking ---------- */
const CHECKS = { P1: "Drift", P2: "Legacy use", P3: "Collision", P4: "New block", P5: "Ticket can move", P6: "Mismatch", P7: "Risky edit", P8: "Bad key", P9: "Defect risk" };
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
export function Push({ go, params }) {
  const list = useApi("/api/push");
  const pushes = list.data ? recs(sec(list.data, "Pushes")) : [];
  const sha = params.sha || (pushes[0] && pushes[0].push);
  const one = useApi(sha ? "/api/push/" + encodeURIComponent(sha) : null);
  const [score, setScore] = useState({});
  const [ex, setEx] = useState(0);
  const [made, setMade] = useState(false);   // false: a past commit; true: a push the visitor makes up (build.js)
  const run = (body) => {
    setScore({ loading: true });
    fetch(RISK + "/score", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
      .then((r) => r.json().then((j) => (r.ok ? setScore({ data: j }) : setScore({ error: j.error || `the risk service answered ${r.status}` }))))
      .catch(() => setScore({ error: "the risk service didn't answer" }));
  };
  if (list.loading) return html`<${Loading} />`;
  if (list.error) return html`<${Failed} error=${list.error} />`;
  const notes = one.data ? sec(one.data, "Notes") : null;
  const s = score.data;
  return html`<div class="content">
    <div class="list-col">
      <${DataLine} meta=${list.data.meta} />
      <${Head} title="Check a push" sub="Know how carefully to review a change before you merge. Nine checks note what a push touches, and the live model gives a review priority for a past Spark commit or one you make up. Nothing here blocks a merge." />
      <div class="section"><div class="section-h"><h2>Pushes with notes</h2><small>Checked on every push; pick one</small></div>
        <div class="list" role="radiogroup" aria-label="Pushes">${pushes.map((p) => html`<label class="push" key=${p.push}>
          <input type="radio" name="push" checked=${sha === p.push} onChange=${() => go("push", { sha: p.push }, true)} />
          <span class="name"><code>${p.push}</code></span><span class="sub" style=${{ gridColumn: 3, gridRow: 1 }}>${n(p.notes)} ${p.notes === 1 ? "note" : "notes"}</span></label>`)}</div></div>
      ${notes ? html`<div class="section"><div class="section-h"><h2>The checks</h2><small>Run on every push; they never block a merge</small></div>
        <div class="list">${Object.entries(CHECKS).map(([k, nm]) => { const hit = notes.rows.filter((r) => r[0] === k);
          return html`<div class="row checks" key=${k} style=${{ cursor: "default" }}><code class="muted">${k}</code>
            <span style=${{ minWidth: 0 }}><span class="name" style=${{ fontWeight: 500 }}>${nm}</span>${hit.map((r, j) => html`<span key=${j} class="sub mono" style=${{ whiteSpace: "normal" }}>${r[2]} · ${r[3]}</span>`)}</span>
            <span class=${"chk " + (hit.length ? "info" : "pass")}>${hit.length ? "Note" : "Passed"}</span></div>`; })}</div></div>` : one.loading ? html`<${Loading} what="Reading the notes" />` : null}
    </div>
    <aside class="peek" aria-live="polite"><div class="peek-in">
      <div class="pk-title"><h2>Review priority</h2><span class="sub" style=${{ whiteSpace: "normal" }}>How closely to review a Spark change, learned from which past changes later needed a bug fix. A suggestion for the reviewer: it never blocks a merge.</span></div>
      <div class="seg" role="group" aria-label="What to score">${[[false, "A past commit"], [true, "Make one up"]].map(([k, l]) =>
        html`<button key=${l} aria-pressed=${made === k} disabled=${score.loading} onClick=${() => { setMade(k); setScore({}); }}>${l}</button>`)}</div>
      ${made ? html`<${BuildPush} run=${run} busy=${score.loading} />` : html`<${React.Fragment}><label class="repo-pick"><span class="sub">Commit</span><select id="example" value=${ex} disabled=${score.loading} onChange=${(e) => { setEx(+e.target.value); setScore({}); }}>
        ${EXAMPLES.map(([r, c, why], k) => html`<option key=${c} value=${k}>${r} ${c.slice(0, 7)} · ${why}</option>`)}</select></label>
      <div><button class="btn" onClick=${() => run({ repo: EXAMPLES[ex][0], sha: EXAMPLES[ex][1] })} disabled=${score.loading}>${score.loading ? "Scoring…" : "Score it"}</button></div><//>`}
      ${s ? html`<div class="score"><b>${priority(s.percentile_val).word}</b><span class="status"><span class=${"dot " + priority(s.percentile_val).dot} aria-hidden="true"></span><span class="word">${priority(s.percentile_val).how}</span></span></div>
        <p class="sub" style=${{ whiteSpace: "normal" }}>More likely to bring a bug than ${Math.round(s.percentile_val * 100)} of every 100 past Spark changes.</p>
        <dl class="kv"><dt>Size</dt><dd>${s.p9.alert ? "Large: touches many lines across many files, so ask for a second reviewer" : "Usual size for this codebase"}</dd></dl>`
        : score.error ? html`<div class="state err" role="alert">${score.error}</div>` : null}
      <p class="sub" style=${{ whiteSpace: "normal" }}>No LLM is involved in checking a push.</p>
    </div></aside>
  </div>`;
}

/* ---------- ticket tools (staff engineer): vague tickets, rewrites, drafts for untracked work, wrong owners ---------- */
export function Tickets({ params }) {
  const { data: v, error, loading } = useApi("/api/tickets" + qs({ repo: params.repo, symbol: params.symbol }));
  if (loading) return html`<${Loading} />`;
  if (error) return html`<${Failed} error=${error} />`;
  return html`<div class="content single"><div class="list-col">
    <${DataLine} meta=${v.meta} />
    <${Head} title="Ticket tools" sub=${html`The tickets your tracker is missing for <code>${v.scope.symbol}</code> in <span class="mono">${v.scope.repo}</span>, written from the code. Edit one, pick Jira or Slack, and paste it: Meridian never files or sends anything.`} />
    ${v.sections.map((s) => html`<${Section} key=${s.title} s=${s} max=${8} cell=${(c, val) => (typeof val === "string" && val.length > 160 ? val.slice(0, 160) + "…" : val == null ? "–" : typeof val === "number" ? n(val) : val)} />`)}
  </div></div>`;
}
