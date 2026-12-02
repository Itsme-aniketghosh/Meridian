/* The welcome screen's picture: how Meridian works, as three stacked slabs in a 2:1 isometric view. The codebase and
   the tickets feed Meridian, and Meridian answers four questions. A diagram of the idea, not data: there are no
   numbers, and the lines drawn on the slabs are decoration. Hover or focus a part to light what it connects to and
   read what it does. */
import React, { useState } from "react";
import { html } from "./lib.js";

/* a slab's face has two axes: u runs up-right, v runs down-right (2:1 dimetric, the usual "isometric" pixel angle) */
const K = 2 / Math.sqrt(5), L = 1 / Math.sqrt(5);
const W = 660, H = 590;
const f1 = (v) => Math.round(v * 10) / 10;
const d = (pts, close = true) => "M" + pts.map(([x, y]) => f1(x) + "," + f1(y)).join("L") + (close ? "Z" : "");
const at = (s, u, v) => [s.cx + (u + v) * K, s.cy + (v - u) * L];

/* a rounded rectangle on the face, half-sizes U and V, corner radius r */
function rrect(U, V, r, seg = 8) {
  const out = [];
  [[U - r, -V + r, -90], [U - r, V - r, 0], [-U + r, V - r, 90], [-U + r, -V + r, 180]].forEach(([x, y, s]) => {
    for (let i = 0; i <= seg; i++) { const t = (s + 90 * i / seg) * Math.PI / 180; out.push([x + r * Math.cos(t), y + r * Math.sin(t)]); }
  });
  return out;
}
/* a slab: its top face, the side faces the viewer sees, and the near rim */
function slab(s) {
  const top = rrect(s.U, s.V, s.r).map(([u, v]) => at(s, u, v));
  let iL = 0, iR = 0;
  top.forEach((q, i) => { if (q[0] < top[iL][0] - 0.01) iL = i; if (q[0] > top[iR][0] + 0.01) iR = i; });
  const walk = (step) => { const out = []; for (let i = iL; ; i = (i + step + top.length) % top.length) { out.push(top[i]); if (i === iR) break; } return out; };
  const a1 = walk(1), a2 = walk(-1), mean = (c) => c.reduce((m, q) => m + q[1], 0) / c.length;
  const near = mean(a1) > mean(a2) ? a1 : a2;
  const down = (pts, t) => pts.map(([x, y]) => [x, y + t]);
  return { top, topD: d(top), sideD: d([...near, ...down(near, s.t).reverse()]), rimD: d(near, false),
    seamD: d(down(near, s.t * 0.5), false), baseD: d(down(top, s.t)) };
}
/* where a vertical line at x meets a closed outline: its highest or lowest point */
function yAt(pts, x, low) {
  const ys = [];
  pts.forEach((p, i) => { const q = pts[(i + 1) % pts.length];
    if ((p[0] - x) * (q[0] - x) <= 0 && p[0] !== q[0]) ys.push(p[1] + (q[1] - p[1]) * (x - p[0]) / (q[0] - p[0])); });
  return low ? Math.max(...ys) : Math.min(...ys);
}
const onFace = (s) => `matrix(${K},${-L},${K},${L},${s.cx},${s.cy})`;

const CODE = { cx: 170, cy: 100, U: 94, V: 80, r: 18, t: 20 };
const CORE = { cx: 186, cy: 284, U: 106, V: 92, r: 20, t: 24 };
const TIX = { cx: 170, cy: 470, U: 94, V: 80, r: 18, t: 20 };
const S_CODE = slab(CODE), S_CORE = slab(CORE), S_TIX = slab(TIX);

const PILL = { x: 452, w: 200, h: 50, dot: 440 };
const OUT = [
  { id: "o1", label: "API Ownership", y: 142, icon: ["M6 7.5a2.25 2.25 0 1 0 0-4.5 2.25 2.25 0 0 0 0 4.5Z", "M1.75 13.25c.45-2.1 2.1-3.25 4.25-3.25s3.8 1.15 4.25 3.25", "M10.75 3.1a2.25 2.25 0 0 1 0 4.3", "M12.25 10.2c1.1.4 1.8 1.4 2 3.05"],
    tip: "Which team owns each file that still calls an API being retired." },
  { id: "o2", label: "Migration Impact", y: 228, icon: ["M4.5 5.5a1.75 1.75 0 1 0 0-3.5 1.75 1.75 0 0 0 0 3.5Z", "M4.5 5.5v8", "M11.5 6.5a1.75 1.75 0 1 0 0-3.5 1.75 1.75 0 0 0 0 3.5Z", "M11.5 6.5c0 3-7 3-7 5.5"],
    tip: "How many call sites are left, and how risky each change is." },
  { id: "o3", label: "Team Assignments", y: 314, icon: ["M6 4h8", "M6 8h8", "M6 12h8", "M2.5 4h.01", "M2.5 8h.01", "M2.5 12h.01"],
    tip: "Each team's part of the migration, API by API." },
  { id: "o4", label: "Blockers & Risks", y: 400, icon: ["M8 2.25l6.25 11H1.75z", "M8 6.5v3", "M8 11.4v.01"],
    tip: "Which teams wait on each other, and why the work stalled." },
];
/* the answers leave Meridian's right-hand corner, fanned a little */
const corner = at(CORE, CORE.U, CORE.V);
const starts = [[-30, -6], [-14, 4], [-14, 18], [-34, 30]].map(([dx, dy]) => [corner[0] + dx, corner[1] + dy]);

const NODES = {
  code: { name: "Codebase", tip: "Every call site of a retiring API, found in the code and its git history.", at: [342, 70], align: "right" },
  core: { name: "Meridian", tip: "Joins code, git and tickets into one dated map that only grows.", at: [186, 404], align: "below" },
  tix: { name: "Tickets & Issues", tip: "Jira and GitLab tickets, matched to the commits and files they touch.", at: [342, 470], align: "right" },
  ...Object.fromEntries(OUT.map((o) => [o.id, { name: o.label, tip: o.tip, at: [PILL.x - 26, o.y], align: "left" }])),
};
const outIds = OUT.map((o) => o.id);
const related = (h) => !h || h === "core" ? null
  : h === "code" || h === "tix" ? new Set([h, "core", ...outIds]) : new Set(["code", "tix", "core", h]);

/* the light between two slabs: from under the upper one to a point on the lower one's face */
const beamX = 194;
const B_CODE = [beamX, yAt(S_CODE.top, beamX, true) + CODE.t, yAt(S_CORE.top, beamX, false) + 22];
const B_TIX = [beamX, yAt(S_CORE.top, beamX, true) + CORE.t, yAt(S_TIX.top, beamX, false) + 8];

const hoverable = (id, setHov) => ({ tabIndex: "0", onPointerEnter: () => setHov(id), onPointerLeave: () => setHov(null), onFocus: () => setHov(id), onBlur: () => setHov(null) });

function Slab({ id, s, kind, hov, setHov, children, delay }) {
  const rel = related(hov), dim = rel && !rel.has(id);
  return html`<g className=${"iso-slab iso-in " + kind + (hov === id ? " on" : "") + (dim ? " dim" : "")} style=${{ "--d": delay + "ms" }}
    role="img" aria-label=${NODES[id].name + ": " + NODES[id].tip} ...${hoverable(id, setHov)}>
    <path className="iso-shadow" d=${s.baseD} transform="translate(0 16)" />
    <path className="iso-contact" d=${s.baseD} transform="translate(0 4)" />
    <path className="iso-side" d=${s.sideD} fill=${`url(#iso-side-${kind})`} />
    <path className="iso-seam" d=${s.seamD} />
    <path className="iso-top" d=${s.topD} fill=${`url(#iso-top-${kind})`} />
    <path className="iso-edge" d=${s.topD} />
    <path className="iso-rim" d=${s.rimD} />
    ${children}
  </g>`;
}

function Beam({ b: [x, y1, y2], kind, lit, delay }) {
  return html`<g className=${"iso-beam-g " + kind + (lit ? "" : " dim")}>
    <line className="iso-beam-glow" x1=${x} x2=${x} y1=${f1(y1)} y2=${f1(y2)} />
    <line className="iso-beam iso-draw" style=${{ "--d": delay + "ms" }} x1=${x} x2=${x} y1=${f1(y1)} y2=${f1(y2)} pathLength="1" />
    <line className="iso-pulse" style=${{ "--d": delay + 600 + "ms" }} x1=${x} x2=${x} y1=${f1(y1)} y2=${f1(y2)} pathLength="1" />
    <circle className="iso-dot" cx=${x} cy=${f1(y1)} r="2.4" /><circle className="iso-dot" cx=${x} cy=${f1(y2)} r="3" /></g>`;
}

/* the lines drawn on an input slab: a row of label, then three "rows" of dot and bar */
const Rows = ({ widths }) => widths.map((w, k) => html`<g key=${k}>
  <circle className="fc-dot" cx="-54" cy=${-6 + k * 17} r="3.6" />
  <rect className=${"fc-bar" + (k === 1 ? " b" : "")} x="-42" y=${-9 + k * 17} width=${w} height="6" rx="3" /></g>`);

export function Isometric() {
  const [hov, setHov] = useState(null);
  const rel = related(hov);
  const litEdge = (a, b) => !rel || (rel.has(a) && rel.has(b));
  const tip = hov && NODES[hov];
  return html`<div className="iso" onPointerLeave=${() => setHov(null)}>
    <svg viewBox=${`0 0 ${W} ${H}`} role="group" aria-label="How Meridian works: the codebase and the tickets feed Meridian, which shows API ownership, migration impact, team assignments, and blockers and risks">
      <defs>
        <pattern id="iso-dots" width="18" height="18" patternUnits="userSpaceOnUse"><circle cx="9" cy="9" r="1" className="iso-dotgrid" /></pattern>
        <radialGradient id="iso-fade" cx="30%" cy="52%" r="58%"><stop offset="0" stopColor="#fff" stopOpacity=".9" /><stop offset=".55" stopColor="#fff" stopOpacity=".45" /><stop offset="1" stopColor="#fff" stopOpacity="0" /></radialGradient>
        <mask id="iso-mask"><rect width=${W} height=${H} fill="url(#iso-fade)" /></mask>
        <radialGradient id="iso-glow"><stop offset="0" className="g-glow" /><stop offset="1" className="g-glow" stopOpacity="0" /></radialGradient>
        ${["code", "core", "tix"].map((k) => html`<${React.Fragment} key=${k}>
          <linearGradient id=${"iso-top-" + k} x1="0" y1="0" x2="1" y2="1"><stop offset="0" className=${"g-" + k + "-t0"} /><stop offset="1" className=${"g-" + k + "-t1"} /></linearGradient>
          <linearGradient id=${"iso-side-" + k} x1="0" y1="0" x2="1" y2="0"><stop offset="0" className=${"g-" + k + "-s0"} /><stop offset="1" className=${"g-" + k + "-s1"} /></linearGradient>
        </${React.Fragment}>`)}
        <linearGradient id="iso-wire" gradientUnits="userSpaceOnUse" x1=${corner[0] - 40} y1="0" x2=${PILL.dot} y2="0"><stop offset="0" className="g-wire0" /><stop offset="1" className="g-wire1" /></linearGradient>
      </defs>

      <rect className="iso-grid" width=${W} height=${H} fill="url(#iso-dots)" mask="url(#iso-mask)" />
      <ellipse className="iso-amb" cx=${CORE.cx + 20} cy=${CORE.cy} rx="300" ry="250" fill="url(#iso-glow)" />

      <${Slab} id="tix" s=${S_TIX} kind="tix" hov=${hov} setHov=${setHov} delay=${240}>
        <g transform=${onFace(TIX)} className="iso-face">
          <g transform="translate(-84 -44) scale(.9)">
            <path className="fc-ic" d="M1 3.5h18v3a2.5 2.5 0 0 0 0 5v3H1v-3a2.5 2.5 0 0 0 0-5Z M8 8.5l2 2 3.5-4" /></g>
          <text className="iso-label" x="-58" y="-31">Tickets & Issues</text>
          <${Rows} widths=${[96, 120, 72]} />
        </g>
      </${Slab}>
      <${Beam} b=${B_TIX} kind="tix" lit=${litEdge("tix", "core")} delay=${420} />

      <${Slab} id="core" s=${S_CORE} kind="core" hov=${hov} setHov=${setHov} delay=${120}>
        <g transform=${onFace(CORE)} className="iso-face">
          <path className="core-inset" d=${d(rrect(CORE.U - 14, CORE.V - 14, 14))} />
          <ellipse className="core-halo" rx="92" ry="34" />
          <image className="iso-logo" href="/logo.png" x="-84" y="-11.75" width="168" height="23.5" preserveAspectRatio="xMidYMid meet" />
        </g>
      </${Slab}>
      <${Beam} b=${B_CODE} kind="code" lit=${litEdge("code", "core")} delay=${360} />

      <${Slab} id="code" s=${S_CODE} kind="code" hov=${hov} setHov=${setHov} delay=${0}>
        <g transform=${onFace(CODE)} className="iso-face">
          <g transform="translate(-84 -45) scale(.85)"><path className="fc-ic" d="M7 2L1 8l6 6 M15 1l-4 16 M19 2l6 6-6 6" /></g>
          <text className="iso-label" x="-54" y="-31">Codebase</text>
          <${Rows} widths=${[110, 92, 64]} />
        </g>
      </${Slab}>

      ${OUT.map((o, k) => { const [sx, sy] = starts[k], ex = PILL.dot, ey = o.y, lit = litEdge("core", o.id);
        const p = `M${f1(sx)},${f1(sy)} C${f1(sx + 60)},${f1(sy + (ey - sy) * 0.08)} ${ex - 50},${ey} ${ex},${ey}`;
        return html`<g key=${o.id} className=${"iso-wire" + (lit ? "" : " dim") + (hov === o.id ? " on" : "")}>
          <path className="wire-glow" d=${p} />
          <path className="iso-draw wire" style=${{ "--d": 520 + k * 80 + "ms" }} d=${p} pathLength="1" />
          <path className="iso-pulse wire" style=${{ "--d": 1150 + k * 140 + "ms" }} d=${p} pathLength="1" />
          <circle className="wire-end" cx=${ex} cy=${ey} r="3.4" /></g>`; })}

      ${OUT.map((o, k) => { const dim = rel && !rel.has(o.id);
        return html`<g key=${o.id} className=${"iso-pill iso-in" + (hov === o.id ? " on" : "") + (dim ? " dim" : "")} style=${{ "--d": 640 + k * 80 + "ms" }}
          role="img" aria-label=${o.label + ": " + o.tip} ...${hoverable(o.id, setHov)}>
          <rect className="pill-bg" x=${PILL.x} y=${o.y - PILL.h / 2} width=${PILL.w} height=${PILL.h} rx="16" />
          <g transform=${`translate(${PILL.x + 18} ${o.y - 8})`} className="pill-icon">${o.icon.map((p, i) => html`<path key=${i} d=${p} />`)}</g>
          <text className="pill-t" x=${PILL.x + 46} y=${o.y + 5}>${o.label}</text></g>`; })}
    </svg>
    ${tip ? html`<div className=${"iso-tip " + tip.align} role="status" style=${{ left: tip.at[0] / W * 100 + "%", top: tip.at[1] / H * 100 + "%" }}>
      <b>${tip.name}</b><span>${tip.tip}</span></div>` : null}
  </div>`;
}
