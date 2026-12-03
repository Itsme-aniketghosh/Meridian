/* Home, for everyone: "a new engineer's first week". Every number is a row of /api/home (views.py). */
import React, { useState, useMemo, useRef } from "react";
import { html, useApi, qs, sec, recs, n, nn, pctOf, fmt, Icon, IC, useWidth, useCopy, CopyBtn, Loading, Failed, get, ghFile, FileLink } from "./lib.js";
import { useTeams } from "./work.js";

/* ---------- the block's Home sections, reshaped for the charts ---------- */
function shape(v) {
  const head = recs(sec(v, "Headline"))[0] || {};
  const start = recs(sec(v, "Start here")), calls = recs(sec(v, "Retiring APIs by area"));
  const areas = recs(sec(v, "Areas")).map((a) => ({
    area: a.area, files: a.files, touched: a["changed in the last year"], changes_90: a["changes in the last 90 days"], team: a["owning team"] || "",
    start: start.filter((s) => s.area === a.area).map((s) => [s.path, s["changes in the last 90 days"]]),
    calls: Object.fromEntries(calls.filter((c) => c.area === a.area).map((c) => [c.symbol, c["call sites"]])),
  }));
  const hotS = sec(v, "Where bugs came from"), graphS = sec(v, "Who calls out");
  const hot = recs(hotS).map((h) => [h.path, h["bug-introducing commits"], h["changes in the last year"], h["fix keys"] || ""]);
  const links = graphS ? graphS.rows.map((r) => [r[0], r[1], r[2]]) : [];
  const kb = recs(sec(v, "Knowledge base"));
  return { repo: v.scope.repo, files: head.files, touched: head["changed in the last year"], clock: head["repo clock"], areas, hot, hotNote: hotS && hotS.note,
    links, graphNote: graphS && graphS.note, kb, kbNote: (sec(v, "Knowledge base") || {}).note };
}
const heat = (a) => (a.files ? a.touched / a.files : 0);

/* ---------- where the work is: a squarified treemap, sized by files, shaded by the share changed this year ---------- */
function squarify(items, x, y, w, h) {
  const out = [], total = items.reduce((a, d) => a + d.v, 0) || 1, scale = w * h / total;
  let rest = items.map((d) => ({ ...d, a: d.v * scale }));
  while (rest.length) {
    const vert = w >= h, side = vert ? h : w;
    let row = [], best = Infinity;
    for (const d of rest) {
      const t = row.concat(d), s = t.reduce((a, e) => a + e.a, 0), mx = Math.max(...t.map((e) => e.a)), mn = Math.min(...t.map((e) => e.a));
      const worst = Math.max(side * side * mx / (s * s), s * s / (side * side * mn));
      if (worst > best) break;
      best = worst; row = t;
    }
    const s = row.reduce((a, e) => a + e.a, 0), thick = s / side;
    let off = 0;
    for (const d of row) { const len = d.a / thick; out.push(vert ? { ...d, x, y: y + off, w: thick, h: len } : { ...d, x: x + off, y, w: len, h: thick }); off += len; }
    if (vert) { x += thick; w -= thick; } else { y += thick; h -= thick; }
    rest = rest.slice(row.length);
  }
  return out;
}
function Heatmap({ repo, sel, setSel }) {
  const [box, W] = useWidth(280, 900);
  const H = Math.round(W < 600 ? W * 1.05 : W * 0.56);
  const rects = useMemo(() => {
    const all = repo.areas.map((a, i) => ({ v: a.files, i })).filter((d) => d.v > 0).sort((p, q) => q.v - p.v);
    const px = W * H / (all.reduce((t, d) => t + d.v, 0) || 1);
    // an area too small for a 64x44 tile folds into one "smaller areas" tile; Find above still reaches each one
    const k = all.findIndex((d, j) => j >= 18 || d.v * px < 64 * 44), keep = k < 0 || k >= all.length - 1 ? all : all.slice(0, k);
    const rest = all.slice(keep.length);
    return squarify(rest.length ? keep.concat({ v: rest.reduce((t, d) => t + d.v, 0), i: -1, n: rest.length }) : keep, 0, 0, W, H);
  }, [repo, W, H]);
  const [hov, setHov] = useState(null);
  const hr = hov != null ? rects.find((x) => x.i === hov) : null;
  return html`<div class="tmap" ref=${box} style=${{ height: H + "px" }} onPointerLeave=${() => setHov(null)}>
    ${rects.map((r) => { if (r.i < 0) return html`<div key="rest" class="cell rest" style=${{ left: r.x / W * 100 + "%", top: r.y / H * 100 + "%", width: r.w / W * 100 + "%", height: r.h / H * 100 + "%" }}>
        ${r.w > 66 && r.h > 40 ? html`<span class="cell-name">${r.n} more</span><span class="cell-sub">${nn(r.v, "file")}</span>` : null}</div>`;
      const a = repo.areas[r.i], p = heat(a);
      let q = Math.round(Math.pow(p, 0.8) * 100);
      if (q > 55 && q < 78) q = q < 66 ? 55 : 78;  // skip the dark theme's mid shades, where neither ink reaches 4.5:1
      const hot = q >= 78;
      const big = r.w > 116 && r.h > 100, mid = r.w > 66 && r.h > 40;
      return html`<button key=${a.area} class=${"cell" + (sel === r.i ? " on" : "") + (hot ? " hot" : "")}
        style=${{ left: r.x / W * 100 + "%", top: r.y / H * 100 + "%", width: r.w / W * 100 + "%", height: r.h / H * 100 + "%", "--p": q + "%" }}
        onClick=${() => setSel(r.i)} onPointerEnter=${() => setHov(r.i)} onFocus=${() => setHov(r.i)}
        aria-pressed=${sel === r.i} aria-label=${`${a.area}: ${nn(a.files, "file")}, ${pctOf(p)} changed in the year, ${nn(a.changes_90, "change")} in 90 days`}>
        ${mid ? html`<span class="cell-name">${a.area}</span>` : null}
        ${big ? html`<span class="cell-p">${pctOf(p)}</span><span class="cell-sub">${nn(a.files, "file")} · ${a.team || "unowned"}</span>` : mid ? html`<span class="cell-sub">${pctOf(p)}</span>` : null}
      </button>`; })}
    ${hr ? html`<div class="tip" style=${{ left: (hr.x + hr.w / 2) / W * 100 + "%", top: Math.max(hr.y / H * 100, 8) + "%" }}>
      <b>${repo.areas[hov].area}</b><span>${n(repo.areas[hov].touched)} of ${nn(repo.areas[hov].files, "file")} changed in the year · ${nn(repo.areas[hov].changes_90, "change")} in 90 days</span></div>` : null}
  </div>
  <div class="heat-legend"><span>Quiet</span><i aria-hidden="true"></i><span>Busy</span><small>Colour: share of an area's files changed in the year before ${fmt(repo.clock)}. Size: number of files.</small></div>`;
}
/* find an area by name, or by a file the page already knows (Start here, bug hotspots); a file opens its area */
function AreaFind({ repo, pick }) {
  const [q, setQ] = useState("");
  const t = q.trim().toLowerCase();
  const own = (p) => { const i = repo.areas.reduce((b, a, k) => (p.startsWith(a.area + "/") && (b < 0 || a.area.length > repo.areas[b].area.length) ? k : b), -1);
    return i >= 0 || p.includes("/") ? i : repo.areas.findIndex((a) => a.area === "(root)"); };
  const files = t ? new Map(repo.hot.map((h) => [h[0], own(h[0])])) : null;
  if (files) repo.areas.forEach((a, i) => a.start.forEach(([p]) => files.set(p, i)));
  const hits = t ? [...repo.areas.map((a, i) => [i, null]).filter(([i]) => repo.areas[i].area.toLowerCase().includes(t)),
    ...[...files].filter(([p, i]) => i >= 0 && p.toLowerCase().includes(t)).map(([p, i]) => [i, p])].slice(0, 6) : [];
  const choose = (i) => { pick(i); setQ(""); };
  return html`<div class="area-find">
    <input class="field" type="search" aria-label="Find an area or file" placeholder="Find an area or file" value=${q} onChange=${(e) => setQ(e.target.value)}
      onKeyDown=${(e) => { if (e.key === "Enter" && hits.length) choose(hits[0][0]); else if (e.key === "Escape") setQ(""); }} />
    ${t ? hits.length ? html`<div>${hits.map(([i, p]) => html`<button class="mini" key=${(p ? "f:" : "a:") + (p || repo.areas[i].area)} onClick=${() => choose(i)}>
        <span class="mono" title=${p || repo.areas[i].area}>${p || repo.areas[i].area}</span><span>${p ? repo.areas[i].area : nn(repo.areas[i].files, "file")}</span><span></span></button>`)}</div>`
      : html`<p class="sub" role="status">No area or file matches</p>` : null}
  </div>`;
}
function StartHere({ a, go, repo, link }) {
  const p = heat(a), calls = Object.entries(a.calls || {});
  return html`<div class="start" key=${a.area}>
    <div class="pk-title"><h2><code>${a.area}</code></h2><span class="sub">${a.team ? "Owned by " + a.team : "Unowned, needs review"}</span></div>
    <div class="figures"><div class="fig"><b>${pctOf(p)}</b><span>changed in the year</span></div><div class="fig"><b>${n(a.changes_90)}</b><span>changes, 90 days</span></div><div class="fig"><b>${n(a.files)}</b><span>files</span></div></div>
    ${a.start.length ? html`<div class="section"><div class="section-h"><h2>Start here</h2><small>Most-changed files, last 90 days</small></div>
      <div>${a.start.map(([path, c]) => html`<div class="mini" key=${path}><span class="mono" title=${path}><${FileLink} href=${link(path)}>${path}</${FileLink}></span><span>${nn(c, "change")}</span><span></span></div>`)}</div></div>`
      : html`<p class="note">Nothing here changed in the last 90 days.${p < 0.15 ? " A newcomer can leave this area for later." : ""}</p>`}
    ${calls.length ? html`<div class="note"><div class="src">Retiring APIs still called here</div>${calls.map(([s, c]) => html`<div key=${s} class="call-row"><code>${s}</code><span>${nn(c, "call site")}</span>
        <button class="btn ghost sm" onClick=${() => go("owner", { symbol: s, repo })}>Migration <${Icon} d=${IC.arrow} size=${12} /></button></div>`)}</div>` : null}
  </div>`;
}

/* ---------- who calls out: callers -> (intermediate) -> retiring APIs, from call_edge ---------- */
/* call_edge names a node "path/to/file.py:scope" */
const label = (k) => { const i = k.lastIndexOf(":"), p = i > 0 ? k.slice(0, i) : null, s = i > 0 ? k.slice(i + 1) : k;
  return { scope: s === "<module>" ? "module level" : s, file: p ? p.split("/").slice(-2).join("/") : null }; };
function CallGraph({ links: all, open }) {
  const srcs = new Set(all.map((l) => l[0])), dsts = new Set(all.map((l) => l[1]));
  const inter = [...dsts].filter((x) => srcs.has(x));
  const apis = [...dsts].filter((x) => !srcs.has(x));
  const apiSet = new Set(apis), keep = new Set([...inter, ...apis]);
  const links = all.filter((l) => keep.has(l[1]));
  const callers = [...new Set(links.map((l) => l[0]))].filter((x) => !dsts.has(x));
  const total = (k) => links.filter((l) => l[0] === k || l[1] === k).reduce((a, l) => a + l[2], 0);
  callers.sort((a, b) => total(b) - total(a));
  const cols = inter.length ? [callers, inter, apis] : [callers, apis];
  const [box, bw] = useWidth(640);
  const W = Math.max(640, bw), rowH = 34, H = Math.max(...cols.map((c) => c.length)) * rowH + 24;
  const X = inter.length ? [0, W * 0.5, W * 0.8] : [0, W * 0.7];
  const colW = inter.length ? [W * 0.34, W * 0.2, W * 0.2] : [W * 0.42, W * 0.3];
  const pos = {};
  cols.forEach((c, ci) => { const off = (H - c.length * rowH) / 2; c.forEach((k, i) => { pos[k] = { x: X[ci], y: off + i * rowH + rowH / 2, w: colW[ci], col: ci }; }); });
  const [hov, setHov] = useState(null);
  const lit = (l) => !hov || l[0] === hov || l[1] === hov || (inter.includes(l[0]) && links.some((m) => m[1] === l[0] && m[0] === hov));
  const maxC = Math.max(1, ...links.map((l) => l[2]));
  return html`<div class="cg" ref=${box} onPointerLeave=${() => setHov(null)}><svg viewBox=${`0 0 ${W} ${H}`} style=${{ width: W + "px", minWidth: 0 }} role="img" aria-label=${`Methods that call retiring APIs: ${callers.length} shown, flowing into ${apis.join(", ")}`}>
    ${links.map((l, k) => { const a = pos[l[0]], b = pos[l[1]]; if (!a || !b) return null;
      const x1 = a.x + a.w, x2 = b.x, mx = (x1 + x2) / 2;
      return html`<path key=${k} d=${`M${x1},${a.y} C${mx},${a.y} ${mx},${b.y} ${x2},${b.y}`} fill="none"
        stroke=${apiSet.has(l[1]) ? "var(--heat-hi)" : "var(--text-2)"} stroke-opacity=${lit(l) ? (hov ? 0.9 : 0.45) : 0.06}
        stroke-width=${1 + Math.sqrt(l[2] / maxC) * 7} class="cg-edge"><title>${l[2]} calls</title></path>`; })}
    ${Object.entries(pos).map(([k, p]) => { const lb = label(k), api = p.col === cols.length - 1, on = !hov || hov === k || links.some((l) => (l[0] === hov && l[1] === k) || (l[1] === hov && l[0] === k));
      const click = api && open ? () => open(lb.scope) : null;
      return html`<g key=${k} class=${"cg-node" + (api ? " api" : "") + (click ? " go" : "")} opacity=${on ? 1 : 0.3} onPointerEnter=${() => setHov(k)} tabindex="0" onFocus=${() => setHov(k)} onBlur=${() => setHov(null)}
        onClick=${click} onKeyDown=${click ? (e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), click()) : null}
        role=${click ? "link" : "img"} aria-label=${`${lb.scope}${lb.file ? " in " + lb.file : ""}: ${total(k)} calls${click ? ", open its migration" : ""}`}>
        <rect x=${p.x} y=${p.y - 15} width=${p.w} height="30" rx="7" />
        <text x=${p.x + 10} y=${p.y + (lb.file ? -2 : 4)} class="cg-t">${api ? lb.scope + "()" : lb.scope.length > 40 ? "…" + lb.scope.slice(-39) : lb.scope}</text>
        ${lb.file ? html`<text x=${p.x + 10} y=${p.y + 11} class="cg-s">${lb.file}</text>` : null}
        <text x=${p.x + p.w - 8} y=${p.y + 4} text-anchor="end" class="cg-n">${total(k)}</text></g>`; })}
  </svg></div>`;
}

/* ---------- where bugs came from: changes x bug-introducing commits per file (square-root scales) ---------- */
function Hotspots({ hot, clock, link }) {
  const [box, W] = useWidth(300);
  const H = Math.round(Math.min(440, Math.max(300, W * 0.48))), L = 56, R = 20, T = 36, B = 44;
  const maxX = Math.max(...hot.map((h) => h[2]), 1), maxY = Math.max(...hot.map((h) => h[1]), 1);
  const x = (v) => L + Math.sqrt(v / maxX) * (W - L - R), y = (v) => T + (1 - Math.sqrt(v / maxY)) * (H - T - B);
  const med = (arr) => { const s = [...arr].sort((a, b) => a - b); return s[Math.floor(s.length / 2)]; };
  const mx = med(hot.map((h) => h[2])), my = med(hot.map((h) => h[1]));
  const keys = (h) => (h[3] ? h[3].split(",").map((s) => s.trim()).filter(Boolean) : []);
  const [hov, setHov] = useState(null);
  const top = [...hot].sort((a, b) => (b[1] / maxY + b[2] / maxX) - (a[1] / maxY + a[2] / maxX)).slice(0, 5).map((h) => h[0]);
  const hv = hov != null ? hot[hov] : null;
  return html`<div class="chartbox" ref=${box} onPointerLeave=${() => setHov(null)}>
    <svg viewBox=${`0 0 ${W} ${H}`} role="img" aria-label="Files by changes in the last year and by bug-introducing commits; top right are hotspots">
      <rect x=${x(mx)} y=${T} width=${Math.max(0, W - R - x(mx))} height=${Math.max(0, y(my) - T)} fill="var(--heat-hi)" opacity=".07" rx="6" />
      <text x=${W - R} y=${T - 14} text-anchor="end" class="axis strong">Hotspots: busy and bug-prone</text>
      <line x1=${x(mx)} x2=${x(mx)} y1=${T} y2=${H - B} stroke="var(--line-2)" stroke-dasharray="3 4" />
      <line x1=${L} x2=${W - R} y1=${y(my)} y2=${y(my)} stroke="var(--line-2)" stroke-dasharray="3 4" />
      <line x1=${L} x2=${W - R} y1=${H - B} y2=${H - B} stroke="var(--line)" />
      ${[...new Set([0, Math.round(maxY / 4), maxY])].map((v) => html`<text key=${v} x=${L - 8} y=${y(v) + 3.5} text-anchor="end" class="axis">${v}</text>`)}
      ${[...new Set([0, Math.round(maxX / 4), maxX])].map((v) => html`<text key=${"x" + v} x=${x(v)} y=${H - B + 16} text-anchor="middle" class="axis">${v}</text>`)}
      <text x=${(L + W - R) / 2} y=${H - 6} text-anchor="middle" class="axis">Changes in the year before ${fmt(clock)}</text>
      <text x=${14} y=${(T + H - B) / 2} text-anchor="middle" class="axis" transform=${`rotate(-90 14 ${(T + H - B) / 2})`}>Bug-introducing commits</text>
      ${hot.map((h, k) => { const hs = h[2] >= mx && h[1] >= my, r = 4 + Math.min(10, keys(h).length * 1.5);
        return html`<circle key=${h[0]} cx=${x(h[2])} cy=${y(h[1])} r=${r} fill=${hs ? "var(--heat-hi)" : "var(--text-3)"} fill-opacity=${hov === k ? 0.95 : hs ? 0.55 : 0.3}
          stroke=${hov === k ? "var(--text)" : "var(--pane)"} stroke-width="1.5" onPointerEnter=${() => setHov(k)} tabindex="0" onFocus=${() => setHov(k)} onBlur=${() => setHov(null)}
          class=${link(h[0]) ? "hs-go" : ""} onClick=${() => { const u = link(h[0]); if (u) window.open(u, "_blank", "noopener,noreferrer"); }}
          onKeyDown=${(e) => { const u = link(h[0]); if (u && e.key === "Enter") window.open(u, "_blank", "noopener,noreferrer"); }}
          aria-label=${`${h[0]}: ${nn(h[1], "bug-introducing commit")}, ${nn(h[2], "change")} in the year`} />`; })}
      ${hot.filter((h) => top.includes(h[0])).map((h) => { const nm = h[0].split("/").pop(), r = 4 + Math.min(10, keys(h).length * 1.5);
        const left = x(h[2]) + r + 6 + nm.length * 7 > W - R;   // no room on the right: the label goes left of its point
        return html`<text key=${"l" + h[0]} x=${left ? x(h[2]) - r - 6 : x(h[2]) + r + 6} y=${y(h[1]) + 4} text-anchor=${left ? "end" : "start"} class="axis strong">${nm}</text>`; })}
    </svg>
    ${hv ? html`<div class="tip" style=${{ left: x(hv[2]) / W * 100 + "%", top: y(hv[1]) / H * 100 + "%" }}><b>${hv[0].split("/").pop()}</b>
      <span>${nn(hv[1], "bug-introducing commit")} · ${nn(hv[2], "change")} in the year</span>
      ${link(hv[0]) ? html`<span class="sub">Click to open it on GitHub</span>` : null}
      ${keys(hv).length ? html`<span class="mono keys">fixed in ${keys(hv).slice(0, 6).join(", ")}${keys(hv).length > 6 ? ` and ${keys(hv).length - 6} more` : ""}</span>` : null}</div>` : null}
  </div>`;
}

/* ---------- export for a coding agent: /api/export, built server-side from the same rows ---------- */
function Export({ repo, files }) {
  const ref = useRef(null), dl = useRef(null);
  const [agent, setAgent] = useState("claude");
  const [text, setText] = useState({});
  const [copied, copy] = useCopy();
  const file = agent === "codex" ? "AGENTS.md" : "CLAUDE.md";
  const load = (k) => get("/api/export" + qs({ repo, agent: k })).then((t) => setText((o) => ({ ...o, [k]: t })), (e) => setText((o) => ({ ...o, [k]: { error: e.message } })));
  const pick = (k) => { setAgent(k); if (!text[k]) load(k); };
  const open = (k) => { pick(k); ref.current.showModal(); requestAnimationFrame(() => dl.current && dl.current.focus()); };
  const body = text[agent];
  const save = () => { const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([body], { type: "text/markdown" })); a.download = file; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000); };
  const ready = typeof body === "string";
  return html`<div class="export">
    <button class="btn" onClick=${() => open("claude")}>Export for Claude Code</button>
    <button class="btn ghost" onClick=${() => open("codex")}>Export for Codex</button>
    <dialog ref=${ref} class="xp" aria-labelledby="xp-h" onClick=${(e) => e.target === ref.current && ref.current.close()}>
      <div class="xp-h"><div><h2 id="xp-h">${file}</h2><small>Areas, owning teams, hotspots, retiring APIs, who calls them and ready swaps for <code>${repo}</code>.
        ${ready ? ` ${n(body.split("\n").length)} lines, about ${n(Math.round(body.length / 4))} tokens.` : ""} Facts only, no people, no ticket text. Nothing is sent anywhere: you take the file.</small></div>
        <div class="seg" role="group" aria-label="Agent">${[["claude", "Claude Code"], ["codex", "Codex"]].map(([k, l]) => html`<button key=${k} aria-pressed=${agent === k} onClick=${() => pick(k)}>${l}</button>`)}</div></div>
      ${ready ? html`<pre class="xp-body">${body}</pre>` : body && body.error ? html`<div class="state err">${body.error}</div>` : html`<div class="state"><span class="spin" aria-hidden="true"></span>Building the file…</div>`}
      <div class="acts" style=${{ flexWrap: "wrap" }}><button class="btn" ref=${dl} disabled=${!ready} onClick=${save}><${Icon} d=${IC.down} size=${14} />Download ${file}</button>
        ${ready ? html`<${CopyBtn} text=${body} id="xp" label="Copy" copied=${copied} copy=${copy} />` : null}
        <button class="btn ghost" onClick=${() => ref.current.close()}>Close</button></div>
    </dialog></div>`;
}

/* ---------- Home: one repository's overview. Numbers first, then what needs attention (each item opens where the
   work is), then the views. No pitch, no internals: everything here is something a developer acts on ---------- */
function Kpi({ v, l, sub, onClick }) {
  const body = html`<b>${v}</b><span>${l}</span>${sub ? html`<small>${sub}</small>` : null}`;
  return onClick ? html`<button class="kpi" onClick=${onClick}>${body}</button>` : html`<div class="kpi">${body}</div>`;
}

function attention(repo, scopes) {
  const items = [];
  for (const r of scopes.filter((x) => x.repo === repo.repo && x["stalled teams"] > 0).slice(0, 3))
    items.push({ dot: "held", title: html`<code>${r.symbol}</code> is being retired, and ${n(r["stalled teams"])} of ${n(r.teams)} ${r.teams === 1 ? "team has" : "teams have"} stalled`,
      detail: `${nn(r["call sites"], "call site")} left`, act: "Open the migration", go: ["owner", { symbol: r.symbol, repo: r.repo }] });
  for (const a of repo.areas.filter((x) => !x.team && x.changes_90 > 0).sort((x, y) => y.changes_90 - x.changes_90).slice(0, 2))
    items.push({ dot: "wait", title: html`<code>${a.area}</code> has no owning team`, detail: `${nn(a.changes_90, "change")} in the last 90 days, ${nn(a.files, "file")}`, act: "See the area", area: a });
  for (const h of repo.hot.slice(0, 2))
    items.push({ dot: "wait", title: html`<code>${h[0].split("/").pop()}</code> breaks often`, detail: `${nn(h[1], "bug-introducing commit")}, ${nn(h[2], "change")} in the last year`, act: "See bug hotspots", to: "risk" });
  return items;
}

export function Home({ go, params, team }) {
  const sc = useApi("/api/scopes");
  /* the viewer's team opens on the repository it works in (the team list is already read for the welcome screen),
     else the server's default */
  const tm = useTeams();
  const mine = team && tm.data && tm.data[team] && tm.data[team][0] ? tm.data[team][0].repo : "";
  const ask = params.repo || (team && tm.loading ? null : mine);
  const { data: v, error, loading } = useApi(ask === null ? "" : "/api/home" + qs({ repo: ask }));
  const repo = useMemo(() => v && shape(v), [v]);
  const hottest = (r) => r.areas.reduce((b, a, i) => (a.changes_90 > r.areas[b].changes_90 ? i : b), 0);
  const [selBy, setSel] = useState({});
  const [allAreas, setAllAreas] = useState(false);
  if (loading) return html`<${Loading} />`;
  if (error) return html`<${Failed} error=${error} />`;
  const repos = v.links.map(([, href]) => new URLSearchParams(href.split("?")[1] || "").get("repo")).filter(Boolean);
  const picker = repos.length > 1 ? html`<label class="repo-pick"><span class="sub">Repository</span><select id="repo" value=${repo.repo} onChange=${(e) => go("home", { repo: e.target.value })}>
    ${repos.map((r) => html`<option key=${r} value=${r}>${r}</option>`)}</select></label>` : null;
  if (!repo.areas.length) return html`<div class="home"><div class="page-h"><div><h1>Overview</h1></div>${picker}</div><p class="empty-note">No files to show for this repository yet.</p></div>`;
  const sel = selBy[repo.repo] ?? hottest(repo);
  const link = (path) => ghFile(v.meta, repo.repo, path);
  const pick = (i) => setSel((o) => ({ ...o, [repo.repo]: i }));
  const order = [...repo.areas].sort((x, y) => y.changes_90 - x.changes_90);
  const max90 = Math.max(1, order[0].changes_90);
  const owned = repo.areas.filter((a) => a.team).reduce((t, a) => t + a.files, 0) / repo.files;
  const changes90 = repo.areas.reduce((t, a) => t + a.changes_90, 0);
  const calls = repo.areas.reduce((t, a) => t + Object.values(a.calls || {}).reduce((u, c) => u + c, 0), 0);
  const jump = (id) => document.getElementById(id)?.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" });
  const todo = attention(repo, sc.data ? recs(sec(sc.data, "Retiring APIs")) : []);
  const act = (t) => (t.go ? go(...t.go) : t.area ? (pick(repo.areas.indexOf(t.area)), jump("where")) : jump(t.to));
  return html`<div class="home">
    <div class="page-h">
      <div><h1>Overview</h1><p class="sub">Learn this repository fast: where the work is, what breaks, and what to read first. <span class="mono">${repo.repo}</span> · ${nn(repo.files, "file")} in ${nn(repo.areas.length, "area")}</p></div>
      <div class="page-acts">${picker}<${Export} repo=${repo.repo} files=${repo.files} /></div>
    </div>
    <div class="kpis">
      <${Kpi} v=${n(changes90)} l="changes in the last 90 days" sub=${order.length ? html`busiest: <code>${order[0].area}</code>` : null} onClick=${() => jump("where")} />
      <${Kpi} v=${pctOf(1 - repo.touched / repo.files)} l="of files unchanged in a year" sub="safe to leave for later" />
      <${Kpi} v=${pctOf(owned)} l="of files have an owning team" sub=${owned < 0.5 ? "most changes have no clear reviewer" : null} onClick=${() => jump("areas")} />
      ${calls ? html`<${Kpi} v=${n(calls)} l="calls to APIs being retired" sub="still to migrate" onClick=${() => go("retirements")} />`
        : html`<${Kpi} v=${n(repo.hot.length)} l="files that break often" sub="worth a careful review" onClick=${() => jump("risk")} />`}
    </div>
    ${todo.length ? html`<section class="card attention"><div class="card-h"><h2>Needs attention</h2><small>${n(todo.length)} ${todo.length === 1 ? "item" : "items"}, most urgent first</small></div>
      <div class="list">${todo.map((t, k) => html`<button key=${k} class="row att" onClick=${() => act(t)}>
        <span class=${"dot " + t.dot} aria-hidden="true"></span><span style=${{ minWidth: 0 }}><span class="name">${t.title}</span><span class="sub">${t.detail}</span></span>
        <span class="att-act">${t.act}<${Icon} d=${IC.arrow} size=${12} /></span></button>`)}</div></section>` : null}
    <section class="work" id="where">
      <div class="card map-card"><div class="card-h"><h2>Where the work is</h2><small>Size: files · colour: share changed in the last year · select an area</small></div>
        <${AreaFind} repo=${repo} pick=${pick} key=${repo.repo} />
        <${Heatmap} repo=${repo} sel=${sel} setSel=${pick} /></div>
      <aside class="card"><${StartHere} a=${repo.areas[sel]} go=${go} repo=${repo.repo} link=${link} /></aside>
    </section>
    <section class=${"problems" + (repo.links.length ? " two" : "")}>
      <div class="card" id="risk"><div class="card-h"><h2>Bug hotspots</h2><small>${repo.hot.length ? "Files that change a lot and break a lot · hover for the fix tickets, select one to open it" : ""}</small></div>
        ${repo.hot.length ? html`<${Hotspots} hot=${repo.hot} clock=${repo.clock} key=${repo.repo} link=${link} />` : html`<p class="empty-note">No bug history for this repository yet.</p>`}</div>
      ${repo.links.length ? html`<div class="card" id="retiring"><div class="card-h"><h2>Who calls the APIs being retired</h2><small>Methods calling them, two levels deep · hover a method, select an API to open its migration</small></div>
        <${CallGraph} links=${repo.links} key=${repo.repo} open=${(symbol) => go("owner", { symbol, repo: repo.repo })} /></div>` : null}
    </section>
    <section class="card" id="areas"><div class="card-h"><h2>Activity by area</h2><small>Busiest first, last 90 days · select one to see it above</small></div>
      <div class="bars">${(allAreas ? order : order.slice(0, 12)).map((a) => { const idx = repo.areas.indexOf(a); return html`<button class="bar-row area-row" key=${a.area} onClick=${() => { pick(idx); jump("where"); }} aria-current=${idx === sel ? "true" : "false"}>
        <span class="bar-label mono">${a.area}</span><span class="bar-track"><span class="bar-fill" style=${{ width: a.changes_90 / max90 * 100 + "%" }}></span></span>
        <span class="bar-val">${n(a.changes_90)}</span><span class="sub">${a.team || "no owning team"}</span></button>`; })}</div>
      ${order.length > 12 ? html`<button class="btn ghost more" onClick=${() => setAllAreas(!allAreas)}>${allAreas ? "Show the busiest 12" : `Show all ${n(order.length)} areas`}</button>` : null}</section>
  </div>`;
}
