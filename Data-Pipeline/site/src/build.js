/* "Make one up" on Check a push: a pretend Spark push built from files the site already shows, scored like a real one */
import React, { useState } from "react";
import { html, useApi, qs, sec, recs, Loading, Failed } from "./lib.js";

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
    <div><button class="btn" onClick=${score} disabled=${busy || !files.length}>${busy ? "Scoring…" : "Score it"}</button></div><//>`;
}
