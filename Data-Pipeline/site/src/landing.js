/* The demo's welcome: who's looking (in a company, sign-in decides this instead). The form keeps main.js's rules:
   every level in LEVELS, a team from the loaded list unless the level is the migration lead's, Open disabled until
   that holds, and Cancel when the visitor came back from the sidebar to change their pick.
   The theme: this screen is light unless a theme was asked for (?theme=) or picked before (the same meridian-theme key
   the sidebar's switch uses). Picking one here sets it for the whole site; not picking leaves the app on the system's */
import React, { useState, useEffect } from "react";
import "./landing.css";
import { html, short, Logo } from "./lib.js";
import { LEVELS, useTeams, teamOrder } from "./work.js";
import { Isometric } from "./iso.js";

const THEME_KEY = "meridian-theme";
/* lib.js's Icon, with React's prop names (no dev warnings on this screen) */
const Icon = ({ d, size = 16 }) => html`<svg width=${size} height=${size} viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">${d.map((p, i) => html`<path key=${i} d=${p} />`)}</svg>`;
const I = {
  role: ["M8 7.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5Z", "M3 13.5c.6-2.3 2.6-3.5 5-3.5s4.4 1.2 5 3.5"],
  team: ["M6 7.5a2.25 2.25 0 1 0 0-4.5 2.25 2.25 0 0 0 0 4.5Z", "M1.75 13.25c.45-2.1 2.1-3.25 4.25-3.25s3.8 1.15 4.25 3.25", "M10.75 3.1a2.25 2.25 0 0 1 0 4.3", "M12.25 10.2c1.1.4 1.8 1.4 2 3.05"],
  chev: ["M4.5 6.5L8 10l3.5-3.5"], arrow: ["M3 8h10", "M9 4l4 4-4 4"],
  info: ["M8 14.5a6.5 6.5 0 1 0 0-13 6.5 6.5 0 0 0 0 13Z", "M8 7.5v3.5", "M8 5h.01"],
  sun: ["M8 10.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5Z", "M8 1.5v1.25", "M8 13.25v1.25", "M1.5 8h1.25", "M13.25 8h1.25", "M3.4 3.4l.9.9", "M11.7 11.7l.9.9", "M3.4 12.6l.9-.9", "M11.7 4.3l.9-.9"],
  moon: ["M13.5 9.6A5.75 5.75 0 1 1 6.4 2.5a4.5 4.5 0 0 0 7.1 7.1Z"],
  repos: ["M8 1.75l6.25 3.25L8 8.25 1.75 5Z", "M1.75 8L8 11.25 14.25 8", "M1.75 11L8 14.25 14.25 11"],
  rows: ["M8 5.5c3.3 0 6-1 6-2.25S11.3 1 8 1 2 2 2 3.25 4.7 5.5 8 5.5Z", "M2 3.25v9.5C2 14 4.7 15 8 15s6-1 6-2.25v-9.5", "M2 8c0 1.25 2.7 2.25 6 2.25S14 9.25 14 8"],
  commits: ["M4.5 5a1.75 1.75 0 1 0 0-3.5 1.75 1.75 0 0 0 0 3.5Z", "M4.5 5v9", "M11.5 6.5a1.75 1.75 0 1 0 0-3.5 1.75 1.75 0 0 0 0 3.5Z", "M11.5 6.5c0 3-7 3-7 5.5"],
  tables: ["M2 2.5h12v11H2z", "M2 6.25h12", "M2 10h12", "M6.5 6.25v7.25"],
};
/* From the team's validated pipeline run (Data-Pipeline/README.md, report/REPORT.md): 22 pinned repositories,
   1,788,375 rows in 25 tables, and 44,567 Spark plus 22,445 Django first-parent commits */
const FACTS = [["22", "Repositories", I.repos], ["1.79M", "Data records", I.rows], ["67K", "Commits analyzed", I.commits], ["25", "Structured tables", I.tables]];

const shown = () => (document.documentElement.dataset.theme === "dark" ? "dark" : "light");
function ThemeToggle() {
  const [theme, setTheme] = useState(shown);
  const pick = (t) => {
    document.documentElement.dataset.theme = t;
    try { localStorage.setItem(THEME_KEY, t); } catch { /* no storage: this visit only */ }
    setTheme(t);
  };
  return html`<div className="lp-theme" role="group" aria-label="Theme">${[["light", "Light theme", I.sun], ["dark", "Dark theme", I.moon]].map(([k, l, ic]) =>
    html`<button key=${k} type="button" aria-pressed=${theme === k} aria-label=${l} title=${l} onClick=${() => pick(k)}><${Icon} d=${ic} size=${16} /></button>`)}</div>`;
}

/* the curved wire mesh along the bottom: a gently rolling surface seen in perspective */
function Mesh() {
  const rows = [], cols = [], f = 560, camY = 1.15, hz = 70, Wd = 1600;
  const h = (x, z) => 0.32 * Math.sin(0.55 * x + 0.35 * z) + 0.22 * Math.cos(0.4 * z - 0.3 * x) + 0.05 * x;
  const P = (x, z) => [Wd / 2 + x * f / z, hz + (camY - h(x, z)) * f / z];
  const line = (pts) => "M" + pts.map(([x, y]) => x.toFixed(1) + "," + y.toFixed(1)).join("L");
  for (let z = 1.6; z <= 9; z *= 1.11) { const p = []; for (let x = -9; x <= 9; x += 0.25) p.push(P(x, z)); rows.push(line(p)); }
  for (let x = -9; x <= 9; x += 0.45) { const p = []; for (let z = 1.6; z <= 9; z *= 1.05) p.push(P(x, z)); cols.push(line(p)); }
  return html`<svg className="lp-mesh" viewBox="0 0 1600 420" preserveAspectRatio="xMidYMax slice" aria-hidden="true" focusable="false">
    <defs>
      <linearGradient id="lp-mesh-fade" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#fff" stopOpacity="0" /><stop offset=".3" stopColor="#fff" stopOpacity="0" />
        <stop offset=".5" stopColor="#fff" stopOpacity=".38" /><stop offset=".66" stopColor="#fff" stopOpacity=".72" /><stop offset=".8" stopColor="#fff" stopOpacity=".6" /><stop offset="1" stopColor="#fff" stopOpacity=".32" /></linearGradient>
      <radialGradient id="lp-mesh-hush" cx=".24" cy=".62" r=".34"><stop offset="0" stopColor="#000" stopOpacity=".6" /><stop offset="1" stopColor="#000" stopOpacity="0" /></radialGradient>
      <mask id="lp-mesh-mask"><rect width="1600" height="420" fill="url(#lp-mesh-fade)" /><rect width="1600" height="420" fill="url(#lp-mesh-hush)" /></mask></defs>
    <g mask="url(#lp-mesh-mask)">${rows.map((p, k) => html`<path key=${"r" + k} d=${p} />`)}${cols.map((p, k) => html`<path key=${"c" + k} className="c" d=${p} />`)}</g>
  </svg>`;
}

export function Welcome({ pick, onOpen, onCancel }) {
  const teams = useTeams();
  const order = teams.data ? teamOrder(teams.data) : [];
  const [level, setLevel] = useState(pick ? pick.level : "lead");
  const [team, setTeam] = useState(pick ? pick.team : "");
  const needsTeam = level !== "migration";
  const chosen = order.includes(team) ? team : "";
  const ok = !needsTeam || chosen;
  /* index.html marks the page as the welcome before it paints (no dark flash); the app's own background takes over after */
  useEffect(() => { document.documentElement.dataset.landing = ""; return () => { delete document.documentElement.dataset.landing; }; }, []);
  return html`<div className="welcome">
    <div className="lp-bg" aria-hidden="true"><${Mesh} /></div>
    <header className="lp-wrap lp-head"><${Logo} h=${21} /><${ThemeToggle} /></header>
    <main className="lp-wrap lp-hero">
      <div className="lp-copy">
        <p className="lp-eyebrow"><span aria-hidden="true"></span>Engineering Intelligence Platform</p>
        <h1>Every call to an API you're<br className="lp-br" /> retiring, who owns it, and<br className="lp-br" /> <em>who's stuck</em></h1>
        <p className="lp-sub">Meridian reads your codebase and your tickets, and shows each person the part of a migration that's theirs.</p>
        <form className="lp-form" onSubmit=${(e) => { e.preventDefault(); if (ok) onOpen({ level, team: needsTeam ? chosen : "" }); }}>
          <div className="lp-field"><${Icon} d=${I.role} size=${18} /><label htmlFor="w-level">Your role</label>
            <div className="lp-select"><select id="w-level" value=${level} onChange=${(e) => setLevel(e.target.value)}>
              ${Object.entries(LEVELS).map(([k, l]) => html`<option key=${k} value=${k}>${l.label}</option>`)}</select><${Icon} d=${I.chev} size=${16} /></div></div>
          ${needsTeam ? html`<div className="lp-field"><${Icon} d=${I.team} size=${18} /><label htmlFor="w-team">Your team</label>
            <div className="lp-select"><select id="w-team" value=${chosen} disabled=${!order.length} onChange=${(e) => setTeam(e.target.value)}>
              <option value="">${order.length ? "Choose a team" : teams.error ? "Couldn't load the teams: reload the page" : teams.waking ? "Starting up, one moment…" : "Loading teams…"}</option>
              ${order.map((t) => html`<option key=${t} value=${t}>${short(t)}</option>`)}</select><${Icon} d=${I.chev} size=${16} /></div></div>` : null}
          <div className="lp-acts"><button className="lp-go" type="submit" disabled=${!ok}>Open my view<${Icon} d=${I.arrow} size=${18} /></button>
            ${pick ? html`<button className="lp-cancel" type="button" onClick=${onCancel}>Cancel</button>` : null}</div>
        </form>
        <p className="lp-note"><${Icon} d=${I.info} size=${16} /><span>In a company, sign-in decides this: each person sees only their own team's pages. This demo lets you pick, and switch.</span></p>
      </div>
      <div className="lp-art"><${Isometric} /></div>
    </main>
    <section className="lp-wrap lp-facts" aria-label="The data behind Meridian">
      <ul>${FACTS.map(([v, l, ic]) => html`<li key=${l}><span className="lp-fact-ic"><${Icon} d=${ic} size=${20} /></span><span><b>${v}</b><span>${l}</span></span></li>`)}</ul>
      <p className="lp-facts-src">From the team's validated pipeline run: Django, 20 Django packages and Apache Spark, with their Jira and GitLab tickets.</p>
    </section>
  </div>`;
}
