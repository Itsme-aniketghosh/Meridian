/* "Make one up" on Check a push: a pretend Spark push built from files the site already shows, scored like a real one */
import React, { useState } from "react";
import { html, useApi, qs, sec, recs, n, nn, Loading, Failed } from "./lib.js";

/* [added, deleted] lines per file: the model reads the push's size, not its text */
const SIZES = [["Small", [8, 2]], ["Medium", [40, 15]], ["Large", [200, 60]]];
const tail = (p) => p.split("/").slice(-2).join("/");

export function BuildPush({ run, busy }) {
  const { data: v, error, loading } = useApi("/api/home" + qs({ repo: "apache/spark" }));   // same path as Home, so it's cached
  const [picked, setPicked] = useState({});   // path -> index into SIZES
  const [subject, setSubject] = useState("");
  if (loading) return html`<${Loading} what="Reading Spark's files" />`;
  if (error) return html`<${Failed} error=${error} />`;
  // hotspots first: the files a past bug came from are the interesting ones to touch
  const paths = [...new Set([...recs(sec(v, "Where bugs came from")), ...recs(sec(v, "Start here"))].map((r) => r.path).filter(Boolean))].slice(0, 12);
  const toggle = (p) => setPicked(({ [p]: had, ...rest }) => (had == null ? { ...rest, [p]: 0 } : rest));
  const files = Object.keys(picked);
  const score = () => run({ repo: "apache/spark", numstat: files.map((p) => [...SIZES[picked[p]][1], p]), subject });
  return html`<${React.Fragment}><div class="repo-pick" role="group" aria-label="Files your push changes"><span class="sub">Files it changes</span>
      ${paths.map((p) => html`<span key=${p} style=${{ display: "flex", gap: "6px", alignItems: "center", flexWrap: "wrap" }}>
        <button aria-pressed=${p in picked} title=${p} disabled=${busy} onClick=${() => toggle(p)}>${tail(p)}</button>
        ${p in picked ? html`<select style=${{ width: "auto" }} aria-label=${"How much of " + tail(p) + " it changes"} value=${picked[p]} disabled=${busy} onChange=${(e) => setPicked({ ...picked, [p]: +e.target.value })}>
          ${SIZES.map(([w], k) => html`<option key=${w} value=${k}>${w}</option>`)}</select>` : null}</span>`)}</div>
    <label class="repo-pick"><span class="sub">What does it do? (optional)</span>
      <input class="field" style=${{ width: "100%" }} maxLength=${200} value=${subject} disabled=${busy} onChange=${(e) => setSubject(e.target.value)} placeholder="Fix a null check in the parser" /></label>
    <div><button class="btn" onClick=${score} disabled=${busy || !files.length}>${busy ? "Checking…" : "Check it"}</button></div><//>`;
}

/* "Paste your change": a diff (git diff, or a PR's .diff) or `git diff --numstat` output, read into the same
   [added, deleted, path] rows the scorer takes. Only the sizes leave the browser: never a line of the code */
export function readChange(text) {
  const files = new Map();
  let cur = null;
  const at = (p) => { if (!files.has(p)) files.set(p, [0, 0]); return files.get(p); };
  for (const l of text.split(/\r?\n/)) {
    let m = l.match(/^(\d+|-)\t(\d+|-)\t(.+)$/);
    if (m) { files.set(m[3], [m[1] === "-" ? null : +m[1], m[2] === "-" ? null : +m[2]]); cur = null; continue; }
    if ((m = l.match(/^diff --git a\/.+? b\/(.+)$/))) { cur = m[1]; at(cur); continue; }
    if ((m = l.match(/^\+\+\+ (?:b\/)?(.+)$/))) { if (m[1] !== "/dev/null") { cur = m[1]; at(cur); } continue; }
    if (l.startsWith("--- ") || l.startsWith("@@")) continue;
    if (!cur) continue;
    if (l.startsWith("+")) at(cur)[0]++;
    else if (l.startsWith("-")) at(cur)[1]++;
  }
  return [...files].map(([p, [a, d]]) => [a, d, p]);
}
/* Spark's top-level folders: a pasted change with a file outside them (and outside Spark's root) is from another
   codebase, and the model only knows Spark's history (Model-Pipeline model.toml [data] repo), so the page says the
   score is a rough guide there */
const SPARK_DIRS = /^(\.github|\.mvn|assembly|bin|binder|build|common|conf|connector|core|data|dev|docs|examples|external|graphx|hadoop-cloud|launcher|licenses|licenses-binary|mllib|mllib-local|project|python|R|repl|resource-managers|sbin|sql|streaming|tools|udf|ui-test)\//;
const looksLikeSpark = (rows) => rows.every((r) => !r[2].includes("/") || SPARK_DIRS.test(r[2]) || r[2].includes("org/apache/spark"));
export function PasteChange({ run, busy }) {
  const [text, setText] = useState(""), [subject, setSubject] = useState("");
  const rows = text.trim() ? readChange(text) : [];
  const foreign = rows.length > 0 && !looksLikeSpark(rows);
  const added = rows.reduce((t, r) => t + (r[0] || 0), 0), deleted = rows.reduce((t, r) => t + (r[1] || 0), 0);
  return html`<${React.Fragment}>
    <label class="repo-pick"><span class="sub">Your change: paste a diff, or the output of <code>git diff --numstat</code></span>
      <textarea class="field paste" wrap="off" spellCheck=${false} value=${text} disabled=${busy} onInput=${(e) => setText(e.target.value)}
        placeholder=${"diff --git a/core/src/main/scala/org/apache/spark/SparkContext.scala b/...\n\nor\n\n40\t5\tcore/src/main/scala/org/apache/spark/SparkContext.scala"} /></label>
    <p class="sub" role="status" style=${{ whiteSpace: "normal" }}>${!text.trim() ? "Only the files and how many lines change are checked; the code itself never leaves your browser."
      : rows.length ? `${nn(rows.length, "file")}, +${n(added)} −${n(deleted)} lines` : "No files found: paste a diff, or git diff --numstat output."}</p>
    <p class=${"sub scope-note" + (foreign ? " warn" : "")} style=${{ whiteSpace: "normal" }}>${foreign
      ? "These files don't look like Apache Spark's. Meridian learned from Spark's history only, so for another codebase the score is a rough guide, not a measurement."
      : "Scored as a change to Apache Spark: Meridian learned from Spark's history only, so a change from another codebase gets a rough guide."}</p>
    <label class="repo-pick"><span class="sub">What does it do? (optional)</span>
      <input class="field" style=${{ width: "100%" }} maxLength=${200} value=${subject} disabled=${busy} onChange=${(e) => setSubject(e.target.value)} placeholder="Fix a null check in the parser" /></label>
    <div><button class="btn" onClick=${() => run({ repo: "apache/spark", numstat: rows, subject })} disabled=${busy || !rows.length}>${busy ? "Checking…" : "Check it"}</button></div><//>`;
}
