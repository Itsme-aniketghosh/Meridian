/* Shared pieces: the API, formatting, icons, and the renderers for views.py's sections (table, texts, diffs). */
import React, { useState, useEffect, useRef } from "react";
import htm from "htm";

export const html = htm.bind(React.createElement);

/* ---------- the API: GET-only, cached per path; a failure is retried on the next visit ---------- */
const cache = new Map();
export function get(path) {
  if (!cache.has(path)) {
    cache.set(path, fetch(path).then(async (r) => {
      if (!r.ok) throw new Error(r.status === 404 ? "Not found" : `The views service answered ${r.status}`);
      return (r.headers.get("content-type") || "").includes("json") ? r.json() : r.text();
    }).catch((e) => { cache.delete(path); throw e; }));
  }
  return cache.get(path);
}
export function useApi(path) {
  const [s, setS] = useState({ loading: true });
  useEffect(() => {
    if (!path) return;
    let live = true;
    setS({ loading: true });
    get(path).then((data) => live && setS({ data }), (e) => live && setS({ error: e.message }));
    return () => { live = false; };
  }, [path]);
  return s;
}
export const qs = (o) => { const s = new URLSearchParams(Object.entries(o).filter(([, v]) => v != null && v !== "")).toString(); return s ? "?" + s : ""; };
export const sec = (v, title) => v && v.sections.find((s) => s.title === title);
/* a section's rows as objects keyed by its columns */
export const recs = (s) => (s ? s.rows.map((r) => Object.fromEntries(s.columns.map((c, i) => [c, r[i]]))) : []);
export const RISK = import.meta.env.VITE_RISK_URL || "/risk";

/* ---------- formatting ---------- */
export const n = (x) => (x == null ? "–" : Number(x).toLocaleString("en"));
/* a count and its noun, singular for one: nn(1, "file") is "1 file" */
export const nn = (x, one, many = one + "s") => n(x) + " " + (x === 1 ? one : many);
export const pctOf = (x) => Math.round(x * 100) + "%";
export const fmt = (iso, year = true) => (iso ? new Date(iso.length === 10 ? iso + "T00:00:00Z" : iso)
  .toLocaleDateString("en-GB", { day: "numeric", month: "short", ...(year ? { year: "numeric" } : {}), timeZone: "UTC" }) : "");
export const short = (t) => (t && t.includes("/") ? t.replace(/\/$/, "").split("/").pop() : t);
export const isNum = (v) => typeof v === "number";
export const isPath = (v) => typeof v === "string" && (/[/\\]|\.py(:\d+)?$/.test(v) || /^[0-9a-f]{12,40}$/.test(v)) && !/\s/.test(v);   // paths and hex ids: mono, never wrapped

/* a file (and line) on GitHub, at the commit the data was read from: meta.shas from views.py. null when the view has
   no such commit (the sample data), so nothing links to a file that may not be there */
export function ghFile(meta, repo, where) {
  const sha = meta && meta.shas && meta.shas[repo];
  if (!sha || !where) return null;
  const i = where.lastIndexOf(":"), line = i > 0 && /^\d+$/.test(where.slice(i + 1)) ? where.slice(i + 1) : null;
  const path = line ? where.slice(0, i) : where;
  return `https://github.com/${repo}/blob/${sha}/${path.split("/").map(encodeURIComponent).join("/")}${line ? "#L" + line : ""}`;
}
/* a path that opens on GitHub in a new tab; plain text when there's no link */
export const FileLink = ({ href, children, title }) => href
  ? html`<a class="gh" href=${href} target="_blank" rel="noopener noreferrer" title=${title || "Open on GitHub"} onClick=${(e) => e.stopPropagation()}>${children}<${Icon} d=${IC.ext} size=${11} /></a>`
  : children;

/* ---------- icons and marks ---------- */
export const Icon = ({ d, size = 16 }) => html`<svg width=${size} height=${size} viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${d.map((p, i) => html`<path key=${i} d=${p} />`)}</svg>`;
export const IC = {
  home: ["M2.5 7.5L8 3l5.5 4.5", "M4 6.5V13h8V6.5"], portfolio: ["M2.5 3.5h11", "M2.5 8h11", "M2.5 12.5h7"], migration: ["M3 13V8", "M8 13V3", "M13 13v-6"],
  team: ["M8 7.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5Z", "M3 13.5c.6-2.3 2.6-3.5 5-3.5s4.4 1.2 5 3.5"], push: ["M8 13.5v-11", "M4 6.5l4-4 4 4"],
  tickets: ["M3 3.5h10v9H3z", "M5.5 6.5h5", "M5.5 9.5h3"], search: ["M7 12a5 5 0 1 0 0-10 5 5 0 0 0 0 10Z", "M14 14l-3.5-3.5"], arrow: ["M3 8h10", "M9 4l4 4-4 4"],
  copy: ["M5.5 5.5h8v8h-8z", "M3 10.5V2.5h8"], check: ["M3.5 8.5l3 3 6-7"], chev: ["M6 4l4 4-4 4"], down: ["M8 3v10", "M4 9l4 4 4-4"],
  ext: ["M9 3h4v4", "M13 3L7.5 8.5", "M11 9.5V13H3V5h3.5"],
};
/* the wordmark (the welcome) and the M alone (public/mark.svg, 840 x 480: inside the app) */
export const Logo = ({ h = 18 }) => html`<img class="logo" src="/logo.png" alt="Meridian" height=${h} width=${Math.round(h * 687 / 96)} />`;
export const Mark = ({ h = 20 }) => html`<img class="logo" src="/mark.svg" alt="Meridian" height=${h} width=${Math.round(h * 1.75)} />`;

/* the theme switch (the sidebar's and the welcome's): the pick is kept in this browser; storage can be off (a private
   window), then it lasts the visit */
export const THEME_KEY = "meridian-theme";
const shownTheme = () => document.documentElement.dataset.theme || (matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark");
export function ThemeSwitch({ cls = "" }) {
  const [theme, setTheme] = useState(shownTheme);
  const pick = (t) => {
    document.documentElement.dataset.theme = t;
    try { localStorage.setItem(THEME_KEY, t); } catch { /* no storage: this visit only */ }
    setTheme(t);
  };
  return html`<div class=${"seg " + cls} role="group" aria-label="Theme">${[["light", "Light"], ["dark", "Dark"]].map(([k, l]) =>
    html`<button key=${k} aria-pressed=${theme === k} onClick=${() => pick(k)}>${l}</button>`)}</div>`;
}

/* views.py's team status words, as a dot and a word (status is never colour alone) */
const STATUS = { STALLED: ["held", "Stalled"], blocked: ["wait", "Blocked"], moving: ["ok", "Moving"], done: ["done", "Done"],
  flag: ["held", "Flagged"], review: ["wait", "Review"], clear: ["ok", "Clear"] };
export function Status({ s, since }) {
  const [cls, word] = STATUS[s] || ["", s];
  return html`<span class="status"><span class=${"dot " + cls} aria-hidden="true"></span><span class="word">${word}</span>${since ? html`<span class="since">${since}</span>` : null}</span>`;
}

/* ---------- copy ---------- */
export function useCopy() {
  const [copied, setCopied] = useState(null);
  const copy = (s, k) => { const ok = () => { setCopied(k); setTimeout(() => setCopied(null), 1400); }; try { navigator.clipboard.writeText(s).then(ok, ok); } catch (e) { ok(); } };
  return [copied, copy];
}
export const CopyBtn = ({ text, id, label = "Copy", copied, copy }) => html`<button class="btn ghost" onClick=${() => copy(text, id)}><${Icon} d=${copied === id ? IC.check : IC.copy} size=${14} />${copied === id ? "Copied" : label}</button>`;

/* ---------- layout helpers ---------- */
export function useWidth(min = 280, start = 760) {   // draw at the real width, so chart text renders at its true size
  const ref = useRef(null);
  const [w, setW] = useState(start);
  useEffect(() => {
    const el = ref.current; if (!el) return;
    const ro = new ResizeObserver(([e]) => setW(Math.max(min, Math.round(e.contentRect.width))));
    ro.observe(el); return () => ro.disconnect();
  }, []);
  return [ref, w];
}
export function useListKeys(count, setIndex, onOpen, index) {
  useEffect(() => {
    const f = (e) => {
      if (e.target.closest && e.target.closest("input, textarea, select, [contenteditable], dialog")) return;
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.key === "j" || e.key === "ArrowDown") { e.preventDefault(); setIndex((i) => Math.min(count - 1, i + 1)); }
      else if (e.key === "k" || e.key === "ArrowUp") { e.preventDefault(); setIndex((i) => Math.max(0, i - 1)); }
      else if (e.key === "Enter" && onOpen && !(e.target.closest && e.target.closest("button, a"))) onOpen(index);
    };
    addEventListener("keydown", f); return () => removeEventListener("keydown", f);
  }, [count, onOpen, index]);
}

/* ---------- loading, errors, and what every screen says about its data ---------- */
export const Loading = ({ what = "Loading" }) => html`<div class="state" role="status"><span class="spin" aria-hidden="true"></span>${what}…</div>`;
export const Failed = ({ error }) => html`<div class="state err" role="alert"><b>Couldn't load this view.</b><span>${error}. The views service may be starting; reload in a few seconds.</span></div>`;

/* Only a view drawn from the made-up example repo says so (visitors mustn't take it for real data); the run,
   snapshot and coverage stay in the API's meta for us, never on the screen */
export function DataLine({ meta }) {
  if (!meta || meta.data !== "fixture") return null;
  return html`<div class="dataline fx"><span class="fx-tag">Sample data</span>
    <span>No real repository has this yet, so this page shows a made-up example to explain how it works.</span></div>`;
}

/* ---------- views.py's sections ---------- */
export function Table({ s, max = 12, cell }) {
  const [all, setAll] = useState(false);
  if (!s.rows.length) return html`<p class="empty-note">${s.note && /no |none|only/.test(s.note) ? s.note : "Nothing here yet."}</p>`;
  const rows = all ? s.rows : s.rows.slice(0, max);
  const num = s.columns.map((_, i) => s.rows.every((r) => r[i] == null || isNum(r[i])));
  return html`<div class="tbl-wrap"><table class="tbl">
    <thead><tr>${s.columns.map((c, i) => html`<th key=${i} class=${num[i] ? "r" : ""} scope="col">${c}</th>`)}</tr></thead>
    <tbody>${rows.map((r, k) => html`<tr key=${k}>${r.map((v, i) => html`<td key=${i} class=${num[i] ? "r" : isPath(v) ? "mono" : ""}>${cell ? cell(s.columns[i], v, r) : v == null ? "–" : isNum(v) ? n(v) : v}</td>`)}</tr>`)}</tbody>
  </table>${s.rows.length > max ? html`<button class="btn ghost more" onClick=${() => setAll(!all)}>${all ? "Show fewer" : `Show all ${n(s.rows.length)}`}</button>` : null}</div>`;
}
export function Texts({ s }) {
  const [copied, copy] = useCopy();
  if (!s.texts.length) return html`<p class="empty-note">Nothing to show here yet.</p>`;
  return html`<div class="texts">${s.texts.map((t, k) => html`<${Note} key=${k} t=${t} id=${"t" + k} copied=${copied} copy=${copy}
    label=${t.kind === "draft" || t.kind === "ticket_draft" ? "Copy draft" : t.kind === "rewrite" ? "Copy rewrite" : "Copy"} />`)}</div>`;
}
/* how each tracker marks a title and a bullet; people paste into their own Jira or Slack */
export const FORMATS = { plain: ["Plain", (s) => s],
  jira: ["Jira", (s) => s.replace(/^(\s*)- /gm, "$1* ").replace(/^/, "h3. ")],
  slack: ["Slack", (s) => s.replace(/^(\s*)- /gm, "$1• ").replace(/^(.+)/, "*$1*")] };
/* a line listing many call sites ("a/b.py:4, a/b.py:18, c.py:2, …") reads as one line per file */
export function bySite(body) {
  return body.split("\n").map((line) => {
    const m = line.match(/^(\s*-\s*)?((?:[^\s,:]+:\d+, ){3,}[^\s,:]+:\d+)$/);
    if (!m) return line;
    const files = new Map();
    for (const tok of m[2].split(", ")) { const i = tok.lastIndexOf(":"); files.set(tok.slice(0, i), [...(files.get(tok.slice(0, i)) || []), tok.slice(i + 1)]); }
    return [...files].map(([f, ls]) => `${m[1] || ""}${f}: line${ls.length > 1 ? "s" : ""} ${ls.join(", ")}`).join("\n");
  }).join("\n");
}
/* a long text shows its first lines. A draft or rewrite can be edited and formatted, and Copy takes exactly what
   it shows; any other note copies the text as stored */
const LINES = 10;
export function Note({ t, id, label, copied, copy }) {
  const [all, setAll] = useState(false);
  const [edit, setEdit] = useState(false);
  const [text, setText] = useState(null);
  const [fmt, setFmt] = useState("plain");
  useEffect(() => { setText(null); setEdit(false); }, [t.body]);   // a parent's filter replaces the body: drop the old edit
  const draft = ["draft", "ticket_draft", "rewrite"].includes(t.kind);
  const src = text ?? bySite(t.body), out = draft ? FORMATS[fmt][1](src) : t.body;
  const lines = (draft ? out : bySite(t.body)).split("\n"), long = lines.length > LINES;
  return html`<div class="note">
    ${edit ? html`<textarea class="field" aria-label=${label.replace("Copy ", "Edit ")} value=${src} onChange=${(e) => setText(e.target.value)} />`
      : html`<div class="body">${long && !all ? lines.slice(0, LINES).join("\n") + `\n… and ${lines.length - LINES} more lines` : lines.join("\n")}</div>`}
    ${t.team ? html`<div class="src">For ${t.team}</div>` : null}
    <div class="acts"><${CopyBtn} text=${out} id=${id} label=${label} copied=${copied} copy=${copy} />
      ${draft ? html`<button class="btn ghost" onClick=${() => setEdit(!edit)}>${edit ? "Done" : "Edit"}</button>
        <div class="seg" role="group" aria-label="Format">${Object.entries(FORMATS).map(([k, [l]]) =>
          html`<button key=${k} aria-pressed=${fmt === k} onClick=${() => setFmt(k)}>${l}</button>`)}</div>` : null}
      ${long && !edit ? html`<button class="btn ghost" onClick=${() => setAll(!all)}>${all ? "Show less" : "Show all"}</button>` : null}</div></div>`;
}
export function Diffs({ s, link }) {
  const [copied, copy] = useCopy();
  if (!s.diffs.length) return html`<p class="empty-note">No suggested swaps.</p>`;
  return html`<div class="texts">${s.diffs.map((d, k) => html`<div class="site-x" key=${k}>
    <div class="site-h"><span class="sub"><${FileLink} href=${link && link(d.where)}><code>${d.where}</code></${FileLink}>${d.team ? " · " + d.team : ""} · ${d.source}</span><${CopyBtn} text=${d.body} id=${"d" + k} label="Copy diff" copied=${copied} copy=${copy} /></div>
    <pre class="diff">${d.body.split("\n").map((l, i) => html`<span key=${i} class=${l.startsWith("+") ? "p" : l.startsWith("-") ? "m" : ""}>${l}${"\n"}</span>`)}</pre></div>`)}</div>`;
}
/* an API note about where its rows came from ("as the block's diff rows offered them") is for us, not the reader */
const BUILDER_NOTE = /\b(block|rows?|fixture|schema|run_id)\b/i;
export function Section({ s, max, cell, link, children }) {
  const note = s.note && !BUILDER_NOTE.test(s.note) ? s.note : null;
  return html`<section class="section"><div class="section-h"><h2>${s.title}</h2>${s.headline ? html`<b class="headline">${s.headline}</b>` : null}${note ? html`<small>${note}</small>` : null}</div>
    ${children || (s.texts ? html`<${Texts} s=${s} />` : s.diffs ? html`<${Diffs} s=${s} link=${link} />` : html`<${Table} s=${s} max=${max} cell=${cell} />`)}</section>`;
}
