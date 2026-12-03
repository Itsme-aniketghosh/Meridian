/* The demo's welcome: who's looking (in a company, sign-in decides this instead). The form keeps main.js's rules:
   every level in LEVELS, a team from the loaded list unless the level is the migration lead's, Open disabled until
   that holds, and Cancel when the visitor came back from the sidebar to change their pick. Beside it, iso.js's picture
   of how Meridian works, and under both the launch video (public/meridian-intro.mp4, made in brag-output/). Same ground, tokens and theme rules as the app (style.css) */
import { useState } from "react";
import "./landing.css";
import { html, short, Logo, Icon, IC, ThemeSwitch } from "./lib.js";
import { LEVELS, useTeams, teamOrder } from "./work.js";
import { Isometric } from "./iso.js";

export function Welcome({ pick, onOpen, onCancel }) {
  const teams = useTeams();
  const order = teams.data ? teamOrder(teams.data) : [];
  const [level, setLevel] = useState(pick ? pick.level : "lead");
  const [team, setTeam] = useState(pick ? pick.team : "");
  const needsTeam = level !== "migration";
  const chosen = order.includes(team) ? team : "";
  const ok = !needsTeam || chosen;
  return html`<div class="welcome">
    <header class="lp-head"><${Logo} h=${18} /><${ThemeSwitch} /></header>
    <main class="lp-main">
      <div class="lp-copy">
        <h1>Every call to an API you're retiring, who owns it, and who's stuck</h1>
        <p class="lp-sub">Meridian reads your codebase and your tickets, and shows each person the part of a migration that's theirs.</p>
        <form class="lp-form" onSubmit=${(e) => { e.preventDefault(); if (ok) onOpen({ level, team: needsTeam ? chosen : "" }); }}>
          <label class="lp-field"><span>Your role</span>
            <select value=${level} onChange=${(e) => setLevel(e.target.value)}>
              ${Object.entries(LEVELS).map(([k, l]) => html`<option key=${k} value=${k}>${l.label}</option>`)}</select></label>
          ${needsTeam ? html`<label class="lp-field"><span>Your team</span>
            <select value=${chosen} disabled=${!order.length} onChange=${(e) => setTeam(e.target.value)}>
              <option value="">${order.length ? "Choose a team" : teams.error ? "Couldn't load the teams: reload the page" : teams.waking ? "Starting up, one moment…" : "Loading teams…"}</option>
              ${order.map((t) => html`<option key=${t} value=${t}>${short(t)}</option>`)}</select></label>` : null}
          <div class="lp-acts"><button class="btn lp-go" type="submit" disabled=${!ok}>Open my view<${Icon} d=${IC.arrow} size=${14} /></button>
            ${pick ? html`<button class="btn ghost lp-go" type="button" onClick=${onCancel}>Cancel</button>` : null}</div>
        </form>
        <p class="lp-note">In a company, sign-in decides this: each person sees only their own team's pages. This demo lets you pick, and switch.</p>
      </div>
      <div class="lp-art"><${Isometric} /></div>
    </main>
    <section class="lp-film" aria-labelledby="lp-film-h">
      <h2 id="lp-film-h">Meridian in 33 seconds</h2>
      <video controls preload="none" playsinline poster="/meridian-intro.jpg" width="1920" height="1080">
        <source src="/meridian-intro.mp4" type="video/mp4" />
      </video>
    </section>
  </div>`;
}
