/* The shell: Home for everyone, then views by role (02-product's personas). Routes live in the hash, so the
   static site needs no server routing: #/home?repo=, #/retirements, #/owner/<symbol>?repo=, #/team/<team>?repo=&symbol=,
   #/push/<sha>, #/tickets?repo=&symbol= */
import React, { useState, useEffect, useMemo } from "react";
import { createRoot } from "react-dom/client";
import "./style.css";
import "./site.css";
import { html, useApi, sec, recs, short, Icon, IC, Logo } from "./lib.js";
import { Home } from "./home.js";
import { Retirements, Migration, Team, Push, Tickets } from "./views.js";
import { MyWork, LEVELS, useTeams, teamOrder } from "./work.js";

// The theme: ?theme=light|dark pins one (a projector, a screenshot); else the visitor's own pick from the sidebar,
// kept in this browser; else the system's choice. Storage can be off (a private window): then it lasts the visit
const THEME_KEY = "meridian-theme", THEMES = ["light", "dark"];
const pinned = new URLSearchParams(location.search).get("theme");
let saved = null;
try { saved = localStorage.getItem(THEME_KEY); } catch { /* no storage: the system's choice */ }
const startTheme = THEMES.includes(pinned) ? pinned : THEMES.includes(saved) ? saved : null;
if (startTheme) document.documentElement.dataset.theme = startTheme;
const shownTheme = () => document.documentElement.dataset.theme || (matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark");

function ThemeSwitch() {
  const [theme, setTheme] = useState(shownTheme);
  const pick = (t) => {
    document.documentElement.dataset.theme = t;
    try { localStorage.setItem(THEME_KEY, t); } catch { /* no storage: this visit only */ }
    setTheme(t);
  };
  return html`<div class="seg theme-switch" role="group" aria-label="Theme">${[["light", "Light"], ["dark", "Dark"]].map(([k, l]) =>
    html`<button key=${k} aria-pressed=${theme === k} onClick=${() => pick(k)}>${l}</button>`)}</div>`;
}

const ARG = { owner: "symbol", team: "team", push: "sha" };
function parse() {
  const [p, q] = location.hash.replace(/^#\/?/, "").split("?");
  const [view, ...rest] = p.split("/");
  const params = Object.fromEntries(new URLSearchParams(q || ""));
  if (ARG[view] && rest.length) params[ARG[view]] = decodeURIComponent(rest.join("/"));
  return { view: VIEWS[view] ? view : "", params };
}
function href(view, params = {}) {
  const p = { ...params }, arg = ARG[view] && p[ARG[view]];
  if (arg) delete p[ARG[view]];
  const q = new URLSearchParams(Object.entries(p).filter(([, v]) => v != null && v !== "")).toString();
  return "#/" + view + (arg ? "/" + encodeURIComponent(arg) : "") + (q ? "?" + q : "");
}

const VIEWS = {
  work: ["My work", IC.team, MyWork], home: ["Overview", IC.home, Home], retirements: ["Retirements", IC.portfolio, Retirements], tickets: ["Ticket tools", IC.tickets, Tickets],
  owner: ["The migration", IC.migration, Migration], team: ["My team", IC.team, Team], push: ["Check a push", IC.push, Push],
};
/* Who's looking. In a company rollout, sign-in decides it: an admin assigns each person a team and a level, and they
   only ever see their own pages. This public demo asks instead, on a welcome screen, and keeps the answer for this
   browser tab: a refresh keeps it, a closed tab forgets it, so the next visitor starts at the welcome screen */
const PICK_KEY = "meridian-viewer";
const readPick = () => { try { return JSON.parse(sessionStorage.getItem(PICK_KEY) || "null"); } catch { return null; } };
const writePick = (p) => { try { p ? sessionStorage.setItem(PICK_KEY, JSON.stringify(p)) : sessionStorage.removeItem(PICK_KEY); } catch { /* this page only */ } };

function Welcome({ pick, onOpen, onCancel }) {
  const teams = useTeams();
  const order = teams.data ? teamOrder(teams.data) : [];
  const [level, setLevel] = useState(pick ? pick.level : "lead");
  const [team, setTeam] = useState(pick ? pick.team : "");
  const needsTeam = level !== "migration";
  const chosen = order.includes(team) ? team : "";
  const ok = !needsTeam || chosen;
  return html`<div class="welcome"><div class="welcome-in">
    <${Logo} h=${22} />
    <h1>Every call to an API you're retiring, who owns it, and who's stuck</h1>
    <p class="sub">Meridian reads your codebase and your tickets, and shows each person the part of a migration that's theirs.</p>
    <form class="welcome-form" onSubmit=${(e) => { e.preventDefault(); if (ok) onOpen({ level, team: needsTeam ? chosen : "" }); }}>
      <label>Your role<select id="w-level" value=${level} onChange=${(e) => setLevel(e.target.value)}>
        ${Object.entries(LEVELS).map(([k, l]) => html`<option key=${k} value=${k}>${l.label}</option>`)}</select></label>
      ${needsTeam ? html`<label>Your team<select id="w-team" value=${chosen} disabled=${!order.length} onChange=${(e) => setTeam(e.target.value)}>
        <option value="">${order.length ? "Choose a team" : teams.error ? "Couldn't load the teams: reload the page" : teams.waking ? "Starting up, one moment…" : "Loading teams…"}</option>
        ${order.map((t) => html`<option key=${t} value=${t}>${short(t)}</option>`)}</select></label>` : null}
      <div class="acts"><button class="btn" type="submit" disabled=${!ok}>Open my view</button>${pick ? html`<button class="btn ghost" type="button" onClick=${onCancel}>Cancel</button>` : null}</div>
    </form>
    <p class="welcome-note">In a company, sign-in decides this: each person sees only their own team's pages. This demo lets you pick, and switch.</p>
  </div></div>`;
}
const crumb = (view, p) => ({
  work: ["My work"], home: ["Overview", p.repo && short(p.repo)], retirements: ["Retirements"], tickets: ["Retirements", "Ticket tools"],
  owner: ["Retirements", p.symbol], team: ["Teams", p.team && short(p.team)], push: ["Check a push", p.sha],
}[view].filter(Boolean));

function Command({ onClose, go }) {
  const sc = useApi("/api/scopes");
  const items = useMemo(() => [
    ...Object.entries(VIEWS).map(([id, [label]]) => ({ label: "Go to " + label, hint: "View", run: () => go(id) })),
    ...(sc.data ? recs(sec(sc.data, "Retiring APIs")).map((r) => ({ label: `${r.symbol} · ${short(r.repo)}`, hint: "Retiring API", run: () => go("owner", { symbol: r.symbol, repo: r.repo }) })) : []),
    ...(sc.data ? [...new Set(recs(sec(sc.data, "Retiring APIs")).map((r) => r.repo))].map((r) => ({ label: r, hint: "Repository", run: () => go("home", { repo: r }) })) : []),
  ], [sc.data]);
  const [q, setQ] = useState(""); const [i, setI] = useState(0);
  const list = items.filter((x) => x.label.toLowerCase().includes(q.trim().toLowerCase()));
  const run = (x) => { if (x) { x.run(); onClose(); } };
  return html`<div class="scrim" onMouseDown=${(e) => e.target === e.currentTarget && onClose()}>
    <div class="cmd" role="dialog" aria-modal="true" aria-label="Jump to">
      <input id="cmd-input" autoFocus placeholder="Jump to a view, API or repository…" value=${q} onInput=${(e) => { setQ(e.target.value); setI(0); }}
        onKeyDown=${(e) => { if (e.key === "ArrowDown") { e.preventDefault(); setI(Math.min(list.length - 1, i + 1)); } else if (e.key === "ArrowUp") { e.preventDefault(); setI(Math.max(0, i - 1)); } else if (e.key === "Enter") run(list[i]); else if (e.key === "Escape") onClose(); }} />
      <ul role="listbox">${list.length ? list.slice(0, 12).map((x, k) => html`<li key=${x.label + x.hint} role="option" aria-selected=${k === i} onMouseEnter=${() => setI(k)} onClick=${() => run(x)}><span>${x.label}</span><span>${x.hint}</span></li>`)
        : html`<li aria-disabled="true">Nothing matches "${q}"</li>`}</ul>
      <div class="cmd-foot"><span><kbd>↑</kbd> <kbd>↓</kbd> move</span><span><kbd>↵</kbd> open</span><span><kbd>esc</kbd> close</span><span class="muted">Filters this list only; nothing is sent</span></div>
    </div></div>`;
}

function App() {
  const [{ view, params }, setRoute] = useState(parse);
  const [cmd, setCmd] = useState(false);
  const [pick, setPick] = useState(() => { const p = readPick(); return p && LEVELS[p.level] ? p : null; });
  const [choosing, setChoosing] = useState(!pick);
  const level = pick ? pick.level : "lead", shownTeam = pick ? pick.team : "";
  const start = LEVELS[level].nav[0];
  useEffect(() => { if (pick && !view) go(start, {}, true); }, [view, pick]);
  const open = (p) => { writePick(p); setPick(p); setChoosing(false); go(LEVELS[p.level].nav[0]); };
  useEffect(() => { const f = () => setRoute(parse()); addEventListener("hashchange", f); return () => removeEventListener("hashchange", f); }, []);
  useEffect(() => { const f = (e) => { if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setCmd((c) => !c); } }; addEventListener("keydown", f); return () => removeEventListener("keydown", f); }, []);
  useEffect(() => { if (view) document.title = `${VIEWS[view][0]} · Meridian`; }, [view]);
  const go = (v, p = {}, replace = false) => {
    const h = href(v, p);
    if (replace) history.replaceState(null, "", h); else if (location.hash !== h) history.pushState(null, "", h);
    setRoute(parse()); if (!replace) scrollTo({ top: 0 });
  };
  if (choosing || !pick) return html`<${Welcome} pick=${pick} onOpen=${open} onCancel=${() => setChoosing(false)} />`;
  if (!view) return null;
  const V = VIEWS[view][2];
  const navLink = (id) => html`<a key=${id} href=${href(id)} aria-current=${view === id ? "page" : undefined}><${Icon} d=${VIEWS[id][1]} />${VIEWS[id][0]}</a>`;
  const path = crumb(view, params);
  return html`<div class="app">
    <nav class="side" aria-label="Meridian">
      <a class="ws" href=${href(start)} aria-label="Meridian"><${Logo} h=${15} /></a>
      <button class="search" onClick=${() => setCmd(true)}><${Icon} d=${IC.search} size=${14} /><span class="lbl">Jump to</span><kbd>⌘K</kbd></button>
      <div class="viewer"><span class="group" style=${{ padding: 0 }}>Viewing as</span>
        <div class="viewer-who"><span><b>${LEVELS[level].label}</b>${shownTeam ? html`<small title=${shownTeam}>${short(shownTeam)}</small>` : html`<small>Every team</small>`}</span>
          <button class="btn ghost sm" onClick=${() => setChoosing(true)}>Change</button></div></div>
      <div class="nav">${LEVELS[level].nav.map(navLink)}</div>
      <div class="side-foot"><${ThemeSwitch} /><span>Read-only · teams only, never people</span></div>
    </nav>
    <main>
      <div class="top">${path.map((c, k) => html`<${React.Fragment} key=${k}>${k ? html`<span class="sep">/</span>` : null}${k === path.length - 1 ? html`<b>${c}</b>` : html`<span>${c}</span>`}</${React.Fragment}>`)}</div>
      <div class="view" key=${view + (view === "push" ? "" : JSON.stringify(params)) + (view === "work" ? shownTeam + level : "")}><${V} go=${go} params=${params} team=${shownTeam} level=${level} /></div>
    </main>
    ${cmd ? html`<${Command} onClose=${() => setCmd(false)} go=${go} />` : null}
  </div>`;
}
createRoot(document.getElementById("app")).render(html`<${App} />`);
