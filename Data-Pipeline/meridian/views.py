"""Views and API (Contract 6): the four screens of 02-product and the ticket tools, read-only, from one block.

    python -m meridian.views --run-id <run_id> --serve 8765                 # out/<run_id>/meridian.sqlite
    python -m meridian.views --run-id 70dd1dabfed544b8 --db ../out/70dd1dabfed544b8/meridian.sqlite --serve 8765
    python -m meridian.views --fixture --serve 8765                         # acme/shop, KNOWLEDGE-BASE.md's fixture

    /                     the staff view            /api/staff
    /owner/<symbol>       the API owner view        /api/owner/<symbol>
    /consumer/<team>      the consumer view         /api/consumer/<team>
    /push/<sha>           the push-check notes      /api/push/<sha>       (/push lists the pushes)
    /tickets              the ticket tools          /api/tickets
    /home?repo=           a repo's home             /api/home?repo=       (default: the repo with the most files)
    /scopes               every (repo, symbol)      /api/scopes
                                                    /api/export?repo=&agent=claude|codex   CLAUDE.md or AGENTS.md
    ?repo=&symbol=        which (repo, symbol) a view shows; the default is the one with the most call sites

    --site <dir>          serve the website from <dir> for every path but /api/...: the pages above become JSON only

Built on tests/dashboard.py's pattern: the standard library, no web framework, GET only. It listens on 127.0.0.1
unless --host says otherwise (Cloud Run: --host 0.0.0.0, the container's only way in).
The block is opened read-only and every number comes from KNOWLEDGE-BASE.md's named queries (rows) or from the
writer's texts, whose numbers the fact gate checked against rows. A view is a dict of sections, and the page and its
JSON are both rendered from that dict, so a page can't show a number its JSON doesn't have (tests/test_views.py).

Every page and JSON response carries run_id, snapshot_at, the block's coverage rows and whether the numbers come
from a real block or the fixture. Decision 8: each view comes from the real block where its tables have rows there,
else from the fixture, with a banner that says why (Site; --real-only turns this off, --fixture shows the fixture).

The writer's text is the block's suggestion row where one exists for the same facts, else the text built from those
facts on the spot: the committed llm_cache's reply if it passes the gate again, else the template (the LLM is never
called here, and the cache is only read). Diffs are the block's diff and legacy suggestion rows, as stored. The push
page shows the P1-P9 notes stored in push_alert: no checkout, nothing recomputed.

As of the run's snapshot, everywhere: call sites are site_now's, suggestion rows are those offered by then, a push
shows only if its base run is known by then, and an outcome decided after the snapshot shows as open.

One block is one SQLite connection, and A.point() aims its temp tables at one (repo, symbol) per request, so the
server answers one request at a time (a lock): parallel requests would re-aim each other's queries.
"""
import argparse
import base64
import functools
import gzip
import hashlib
import html
import http.server
import importlib
import json
import os
import re
from collections import Counter
import sqlite3
import sys
import threading
import tomllib
import traceback
from datetime import date
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlencode, urlsplit

from meridian import agents as G
from meridian import auditor as A
from meridian.common import CONFIG, h, handoff, load_config, log
from meridian.diffs import RULES
from meridian.fact_gate import _EMAIL, _UNSAFE, _words
from meridian.llm_cache import Cache
from meridian.pushcheck import NAMES as CHECKS, kb_queries
from meridian.writer import missing_indexes

VIEWS = ("staff", "owner", "consumer", "push", "tickets", "home", "scopes")
# The block's texts, saved once per block (--save-texts) and committed: writing them at every start took ~95 s of a
# ~100-120 s cold start on Cloud Run (RUN-LOG §17-18). A saved file is used only while its key matches: the block's
# run, and the code, config and LLM cache that write the texts. Anything else, and the texts are written as before.
TEXTS_DIR = Path(__file__).resolve().parents[1] / "views_cache"
TEXTS_CODE = ("agents.py", "auditor.py", "common.py", "context.py", "fact_gate.py", "llm_cache.py", "pushcheck.py")
TEXTS_FORMAT = 1  # bump when _texts changes what it keeps
FIXTURE_NOTE = "fixture acme/shop (KNOWLEDGE-BASE.md): a made-up repo that tells 02-product's story, not real data"


class NotFound(LookupError):
    pass


def _table(db, name):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)).fetchone()


# The retirement plan: each retiring API's replacement and removal date (retirements.toml, next to meridian.toml). Kept
# out of meridian.toml on purpose: that file is hashed into the run id and the texts' key, and a date is a plan, not
# something a part computes, so a new date changes no run and rewrites no text. The website's Retire an API adds to it
PLAN = CONFIG.parent / "retirements.toml"
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def load_plan(path=PLAN):
    """[{repo?, module, name, replacement?, due?}] from retirements.toml; [] without the file. A bad entry is skipped
    and logged, never a failed start: the plan only adds two columns."""
    path = Path(path)
    if not path.is_file():
        return []
    try:
        entries = tomllib.loads(path.read_text(encoding="utf-8")).get("api", [])
    except tomllib.TOMLDecodeError as e:
        log(f"{path.name}: not read, no plan shown: {e}")
        return []
    out = []
    for e in entries:
        if not isinstance(e, dict) or not e.get("name") or not e.get("module") or (
                e.get("due") and not _real_date(str(e["due"]))):
            log(f"{path.name}: skipped an entry without name and module, or with a date not YYYY-MM-DD: {e!r}")
            continue
        out.append({k: str(e[k]) for k in ("repo", "module", "name", "replacement", "due") if e.get(k)})
    return out


def _real_date(s):
    """YYYY-MM-DD and a day the calendar has (not 2027-02-30)."""
    try:
        return bool(DATE.match(s)) and bool(date.fromisoformat(s))
    except ValueError:
        return False


def plan_for(cfg, plan, repo, symbol):
    """(replacement, removal date) for one retiring API in one repository, "" for what isn't known. The plan's entry
    for that repository wins over one for every repository; without a replacement there, the known one-line swap
    (diffs.RULES) gives it."""
    module = next((s["module"] for d in (cfg or {}).get("datasets", {}).values()
                   if any((r if isinstance(r, str) else r.get("repo")) == repo for r in d.get("repos", ()))
                   for s in d.get("symbols", []) if s["name"] == symbol), None)
    hits = [e for e in plan if e["name"] == symbol and (module is None or e["module"] == module)
            and e.get("repo") in (None, repo)]
    hits.sort(key=lambda e: e.get("repo") is None)   # this repository's entry first
    replacement = next((e["replacement"] for e in hits if e.get("replacement")), "")
    if not replacement and module and (module, symbol) in RULES:
        replacement = ".".join(RULES[(module, symbol)])
    return replacement, next((e["due"] for e in hits if e.get("due")), "")


class Block:
    """One block, read once: its run, its (repo, symbol) pairs and the writer's texts. The views read only this."""

    def __init__(self, db, cfg, run_id, fixture=False, cache=None, texts_file=None, plan=None):
        self.db, self.cfg, self.q, self.fixture, self.cache = db, cfg, kb_queries(), fixture, cache
        self.plan = [] if fixture else load_plan() if plan is None else plan   # retirements.toml: dates, replacements
        row = db.execute("SELECT run_id, snapshot_at, status FROM run WHERE run_id = ?", (run_id,)).fetchone()
        if not row:
            raise SystemExit(f"the block has no run {run_id}")
        self.run_id, self.at, self.status = row
        (shas,), = db.execute("SELECT repo_shas FROM run WHERE run_id = ?", (run_id,))
        self.shas = json.loads(shas or "{}")
        self._kb = None
        A.point(db, self.at, None, None, run_id, self.q)  # every repo, as of the snapshot
        counts, self.team_pairs = {}, {}
        for repo, symbol, team, n in db.execute(
                "SELECT repo, symbol, owner_team, count(*) FROM site_now GROUP BY repo, symbol, owner_team"):
            counts[(repo, symbol)] = counts.get((repo, symbol), 0) + n
            self.team_pairs.setdefault(team, set()).add((repo, symbol))
        self.pairs = sorted(((r, s, n) for (r, s), n in counts.items()), key=lambda x: (-x[2], x[0], x[1]))
        self.snapshots = A.run_snapshots(db)
        self.coverage = [dict(zip(("metric", "numerator", "denominator", "note"), r)) for r in db.execute(
            "SELECT metric, numerator, denominator, note FROM coverage WHERE run_id = ? ORDER BY metric",
            (run_id,))] if _table(db, "coverage") else []
        self.texts = self._saved_texts(texts_file) if texts_file else None
        self.texts_saved = self.texts is not None
        if self.texts is None:
            self.texts = self._texts()

    def texts_key(self):
        """What the texts depend on beside the block: its run and snapshot, and the code, config and LLM cache that
        write them. Line endings don't count, so a Windows checkout and the Linux image agree."""
        here = Path(__file__).resolve().parent
        cache_root = Path(getattr(self.cache, "root", here.parent / "llm_cache"))
        d = hashlib.sha256(f"{TEXTS_FORMAT}|{self.run_id}|{self.at}".encode())
        for p in [here / n for n in TEXTS_CODE] + [here.parent / "meridian.toml"] + sorted(cache_root.glob("*.json")):
            d.update(p.name.encode() + b"\0" + p.read_bytes().replace(b"\r\n", b"\n") + b"\0")
        return d.hexdigest()

    def _saved_texts(self, path):
        """The texts --save-texts kept for this block, or None (no file, or written by other code: the log says so)."""
        path = Path(path)
        if not path.is_file():
            return None
        saved = json.loads(path.read_text(encoding="utf-8"))
        if saved.get("key") != self.texts_key():
            log(f"{path.name}: written for other code or another block; writing the texts instead")
            return None
        return {tuple(k): t for *k, t in saved["texts"]}

    def save_texts(self, path):
        """Keep this block's texts for the next start: {key, run_id, texts: [[kind, repo, symbol, target, text]]}."""
        rows = [[*k, t] for k, t in sorted(self.texts.items(), key=lambda kt: tuple(map(str, kt[0])))]
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(json.dumps({"key": self.texts_key(), "run_id": self.run_id, "texts": rows},
                                         sort_keys=True, ensure_ascii=False, default=str) + "\n", encoding="utf-8")

    def _texts(self):
        """{(kind, repo, symbol, target): text dict}: the block's suggestion row for the same facts, else the template.
        A rewrite spans symbols, so it's filed under each of its symbols."""
        stored = {}
        if _table(self.db, "suggestion"):
            q = "SELECT suggestion_id, body, source, model FROM suggestion WHERE offered_at <= ?"
            for sid, body, source, model in self.db.execute(q, (self.at,)):
                stored[sid] = (body, source, model)
        result = G.run(self.db, self.cfg, self.run_id, self.at, cache=self.cache)  # LLM off: the cache is only read
        out = {}
        for w in result.written:
            t = w.task
            body, source, model = w.text, w.source, w.model
            kind = G.ROW_KIND[t.kind]
            if kind and (hit := stored.get(h(kind, t.target, w.facts_hash))):
                body, source, model = hit
            text = {"kind": t.kind, "target": t.target, "team": t.owner_team, "source": source, "model": model,
                    "body": body, "facts": t.facts["facts"]}
            for symbol in t.facts["facts"].get("symbols") or [t.facts["facts"].get("symbol")]:
                out[(t.kind, t.repo, symbol, t.target)] = text
        return out

    def scope(self, repo=None, symbol=None, team=None):
        """The (repo, symbol) a view shows: as asked, else the one with the most call sites (for the team, if given)."""
        pairs = [(r, s) for r, s, _ in self.pairs if (repo is None or r == repo) and (symbol is None or s == symbol)]
        if team is not None:
            pairs = [p for p in pairs if p in self.team_pairs.get(team, ())]
        if not pairs:
            raise NotFound(f"no call sites for repo={repo} symbol={symbol} team={team}")
        A.point(self.db, self.at, *pairs[0], self.run_id, self.q)
        return pairs[0]

    def rows(self, name, **params):
        cur = self.db.execute(self.q[name], params)
        return [d[0] for d in cur.description], [list(r) for r in cur.fetchall()]

    def text(self, kind, repo, symbol, target):
        return self.texts.get((kind, repo, symbol, target))

    def suggestions(self, kind):
        """The block's stored rows of one kind (diff, legacy) offered by the snapshot, for the scope point() set."""
        if not _table(self.db, "suggestion"):
            return []
        return [list(r) for r in self.db.execute(
            "SELECT g.target, coalesce(s.path || ':' || s.line, g.target), g.owner_team, g.source, g.body "
            "FROM suggestion g LEFT JOIN site_now s ON g.target_kind = 'call_site' AND s.call_site_id = g.target "
            "WHERE g.kind = ? AND g.offered_at <= ? AND (g.target_kind != 'call_site' OR s.status = 'present') "
            "ORDER BY g.owner_team, 2", (kind, self.at))]

    def pushes(self):
        """The push_alert rows whose base run is known at the snapshot (a block before schema v1.3 has none)."""
        if not _table(self.db, "push_alert"):
            return []
        known = {r for r, snap in self.snapshots.items() if snap <= self.at}
        return [r for r in self.db.execute(
            "SELECT push_sha, base_run_id, check_id, target, outcome, decided_at FROM push_alert "
            "ORDER BY push_sha, check_id, target") if r[1] in known]

    def kb_counts(self):
        """[[table, rows]] for every table in the block, counted once (block-wide, not as of anything)."""
        if self._kb is None:
            tables = [r[0] for r in self.db.execute(
                "SELECT name FROM main.sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
            self._kb = [[t, self.db.execute(f'SELECT count(*) FROM main."{t}"').fetchone()[0]] for t in tables]
        return self._kb

    def meta(self):
        return {"run_id": self.run_id, "snapshot_at": self.at, "status": self.status, "coverage": self.coverage,
                "data": "fixture" if self.fixture else "real", "note": FIXTURE_NOTE if self.fixture else "",
                "shas": {} if self.fixture else self.shas}   # each repo's pinned commit: the site's file links


class Site:
    """Decision 8: each view from the real block where its tables have rows there, else from the fixture, whose
    banner says so. rows: {view: rows its tables return on the real block, at its default scope}."""

    FALLBACK = "shown from the fixture because the real block has no rows for this view"

    def __init__(self, real, fixture):
        self.real, self.fixture = real, fixture
        self.rows = {v: view_rows(real, v) for v in VIEWS}
        self.source = {v: real if n or fixture is None else fixture for v, n in self.rows.items()}

    def pick(self, view):
        return self.source[view]


def default_path(b, view):
    """A view's page at the block's default scope; the consumer view's is the team with the most sites left there."""
    if view == "staff":
        return "/"
    if view in ("push", "tickets", "home", "scopes"):
        return "/" + view
    repo, symbol = b.scope()
    if view == "owner":
        return href("owner", symbol, repo=repo)
    team = max(((n, t) for t, n in b.db.execute(
        "SELECT owner_team, count(*) FROM site_now WHERE status = 'present' GROUP BY owner_team")), default=(0, ""))[1]
    return href("consumer", team, repo=repo, symbol=symbol)


def view_rows(b, view):
    """The rows a view's tables return on its default page (none if it has no page there)."""
    try:
        v = route(b, default_path(b, view))[0]
    except NotFound:
        return 0
    return sum(len(s["rows"]) for s in v["sections"] if "rows" in s)


def table(title, cols, rows, note="", headline=""):
    return {"title": title, "columns": cols, "rows": rows, "note": note, "headline": headline}


def diffs(title, rows, note=""):
    """Stored diffs, exactly as offered: [call site id, where, team, source, body]."""
    return {"title": title, "diffs": [dict(zip(("target", "where", "team", "source", "body"), r)) for r in rows],
            "note": note}


def texts(title, items, note=""):
    return {"title": title, "texts": [t for t in items if t], "note": note}


def page(b, view, title, scope, sections, links=()):
    return {"view": view, "title": title, "scope": scope, "meta": b.meta(), "sections": sections,
            "links": list(links)}


# ---- the five views ----

def staff(b, repo=None, symbol=None):
    repo, symbol = b.scope(repo, symbol)
    _, (head,) = b.rows("staff_headline")
    sections = [table("Headline", ["call sites remaining in code", "open tickets mapped to code"], [head])]
    sections.append(table("Hidden chains", ["type", "chains", "that Jira links"], b.rows("staff_chains")[1]))
    sections.append(table("Collisions: two open tickets edit the same function", ["ticket", "ticket", "function"],
                          b.rows("derive_collides")[1]))
    sections.append(table("Duplicates: two tickets map the same call site", ["ticket", "ticket", "call site"],
                          b.rows("derive_duplicates")[1]))
    sections.append(table("Untracked work: call sites no ticket covers", ["call site", "team"],
                          b.rows("staff_untracked")[1]))
    sections.append(table("Teams not connected: no ticket maps any of their call sites", ["team", "call sites"],
                          b.rows("stall_never_notified")[1]))
    sections.append(table("Vague tickets: failed a ticket check", ["ticket", "problem"], b.rows("staff_vague")[1],
                          "suggested rewrites on /tickets"))
    sections.append(table("Link coverage", ["tickets mapped", "tickets", "metric", "numerator", "denominator"],
                          b.rows("staff_link_coverage")[1]))
    sections.append(table("Legacy radar: deprecated functions still called", ["file", "function", "marker", "callers"],
                          b.rows("radar_deprecated_with_callers")[1]))
    sections.append(diffs("Legacy radar: unfiled legacy code", b.suggestions("legacy"),
                          "the block's legacy suggestion rows"))
    teams = sorted({r[0] for r in b.db.execute("SELECT DISTINCT owner_team FROM site_now WHERE status = 'present'")})
    links = [("API owner view", href("owner", symbol, repo=repo)),
             ("Ticket tools", href("tickets", repo=repo, symbol=symbol))]
    links += [(f"Consumer: {t}", href("consumer", t, repo=repo, symbol=symbol)) for t in teams]
    return page(b, "staff", f"{symbol} in {repo}", {"repo": repo, "symbol": symbol}, sections, links)


def owner(b, symbol, repo=None):
    repo, symbol = b.scope(repo, symbol)
    _, (done,) = b.rows("owner_done")
    sections = [table("Done", ["removed", "call sites"], [done], headline=f"{done[0]} of {done[1]} done")]
    eta = b.rows("owner_eta")[1]
    sections.append(table("ETA", ["left", "removed recently", "estimated done"], eta,
                          note="" if eta and eta[0][2] else
                          "no ETA when too few call sites were removed recently (meridian.toml [rules])"))
    teams = b.rows("owner_teams")[1]
    stalled = [t[0] for t in teams if t[4] == "stalled"]
    waiting = {}
    for team, _, _, blocker_team in b.rows("stall_upstream")[1]:
        waiting.setdefault(team, set()).add(blocker_team)
    teams = [t[:4] + ["STALLED" if t[4] == "stalled" else t[4],  # as 02-product shows it
                      ", ".join(sorted(waiting.get(t[0], ()))) if t[4] == "blocked" else ""] for t in teams]
    sections.append(table("Per team", ["team", "left", "risky", "days since a change", "status", "waiting on"], teams))
    stalls = [b.text("stall_reason", repo, symbol, t) for t in stalled]
    sections.append(texts("Possible reasons, for each stalled team", stalls,
                          "in the auditor's served policy's order; reasons, never probabilities"))
    links = [(f"Consumer: {t[0]}", href("consumer", t[0], repo=repo, symbol=symbol)) for t in teams if t[1]]
    return page(b, "owner", f"{symbol} in {repo}: API owner", {"repo": repo, "symbol": symbol}, sections, links)


def consumer(b, team, repo=None, symbol=None):
    repo, symbol = b.scope(repo, symbol, team)
    sections = [texts("Summary", [b.text("consumer", repo, symbol, team)])]
    sections.append(table("Call sites per file", ["path", "call sites", "bug fixes"],
                          b.rows("consumer_files", team=team)[1]))
    sections.append(table("Blocked by", ["call site", "blocker", "blocker's team", "blocker's path"],
                          b.rows("consumer_blocked", team=team)[1]))
    sections.append(table("You are blocking", ["team", "call sites"], b.rows("consumer_blocking", team=team)[1]))
    sections.append(diffs("Diffs", [r for r in b.suggestions("diff") if r[2] == team],
                          "one-line swaps, as the block's diff rows offered them"))
    return page(b, "consumer", f"{team}: {symbol} in {repo}", {"repo": repo, "symbol": symbol, "team": team},
                sections, [("Staff view", href(repo=repo, symbol=symbol))])


def push(b, sha=None):
    """/push: every push with notes. /push/<sha>: its notes. A block from before schema v1.3 has no push_alert."""
    alerts = b.pushes()
    if sha is None:
        counts = {}
        for r in alerts:
            counts[(r[0], r[1])] = counts.get((r[0], r[1]), 0) + 1
        rows = [[s, base, n] for (s, base), n in sorted(counts.items())]
        return page(b, "push", "Push-check notes", {}, [table("Pushes", ["push", "base run", "notes"], rows)],
                    [(f"Push {r[0]}", href("push", r[0])) for r in rows])
    rows = [[c, CHECKS.get(c, c), target, outcome if outcome and decided and decided <= b.at else "open"]
            for s, _, c, target, outcome, decided in alerts if s == sha]
    if not rows:
        raise NotFound(f"no push-check notes for push {sha}")
    return page(b, "push", f"Push {sha}: nothing blocks this merge", {"sha": sha},
                [table("Notes", ["check", "name", "target", "outcome"], rows,
                       "stored in push_alert by the push check; it never blocks a merge")],
                [("All pushes", "/push")])


def tickets(b, repo=None, symbol=None):
    repo, symbol = b.scope(repo, symbol)
    vague = b.rows("staff_vague")[1]
    sections = [table("Vague tickets", ["ticket", "problem"], vague),
                texts("Suggested rewrites", [b.text("rewrite", repo, symbol, k) for k, _ in vague])]
    drafts = b.rows("maker_drafts")[1]
    sections.append(table("Untracked work, one draft per team", ["team", "call sites", "where"], drafts))
    sections.append(texts("Drafts", [b.text("ticket_draft", repo, symbol, t) for t, *_ in drafts]))
    sections.append(table("Wrong owner: a ticket's sites belong to a team it doesn't name", ["ticket", "team"],
                          b.rows("check_wrong_owner")[1]))
    return page(b, "tickets", f"Ticket tools: {symbol} in {repo}", {"repo": repo, "symbol": symbol}, sections,
                [("Staff view", href(repo=repo, symbol=symbol))])


def area_of(paths):
    """path -> area: its top-level folder, or the top two levels in a folder holding over a quarter of the files."""
    tops = Counter(p.split("/")[0] for p in paths if "/" in p)
    big = {t for t, n in tops.items() if n * 4 > len(paths)}

    def area(path):
        parts = path.split("/")
        if len(parts) == 1:
            return "(root)"
        return "/".join(parts[:2]) if parts[0] in big and len(parts) > 2 else parts[0]
    return area


def _home(b, repo=None):
    """(the home view, its raw rows): the export reads both. As of the snapshot; the windows count back from the
    repo's clock, its newest commit (KNOWLEDGE-BASE.md's home_* queries)."""
    repos = b.rows("home_repos")[1]
    names = [r for r, _ in repos]
    repo = names[0] if repo is None and names else repo
    if repo not in names:
        raise NotFound(f"no files for repo={repo}")
    A.point(b.db, b.at, repo, None, b.run_id, b.q)  # every symbol of the repo
    (clock,), = b.rows("home_clock", repo=repo)[1]
    files = b.rows("home_files", repo=repo)[1]
    area = area_of([f[0] for f in files])
    by_area = {}
    for path, team, year, recent in files:
        a = by_area.setdefault(area(path), {"files": 0, "year": 0, "recent": 0, "teams": Counter(), "top": []})
        a["files"] += 1
        a["year"] += year > 0
        a["recent"] += recent
        a["teams"][team] += 1
        if recent:
            a["top"].append((-recent, path))

    def owner(teams):  # "" when the owner rule abstained for most of the area's files
        named = sorted((-n, t) for t, n in teams.items() if t != "unowned")
        return "" if not named or teams["unowned"] * 2 > sum(teams.values()) else named[0][1]
    areas = sorted(([k, a["files"], a["year"], a["recent"], owner(a["teams"])] for k, a in by_area.items()),
                   key=lambda r: (-r[3], r[0]))
    start = [[k, p, -n] for k, *_ in areas for n, p in sorted(by_area[k]["top"])[:3]]
    sites = b.rows("home_sites")[1]
    retiring = sorted(([k, s, n] for (k, s), n in Counter((area(p), s) for p, _, s, _, _ in sites).items()),
                      key=lambda r: (-r[2], r[0], r[1]))
    year = {f[0]: f[2] for f in files}
    bugs = [[p, n, year.get(p, 0), ", ".join(json.loads(keys))]
            for p, n, keys in b.rows("home_bug_sources", repo=repo)[1]]
    szz = [r for (r,) in b.db.execute("SELECT DISTINCT repo FROM bug_inducing ORDER BY repo")]
    calls = b.rows("home_calls", repo=repo)[1]
    sections = [
        table("Headline", ["files", "changed in the last year", "repo clock"],
              [[len(files), sum(f[2] > 0 for f in files), clock]]),
        table("Areas", ["area", "files", "changed in the last year", "changes in the last 90 days", "owning team"],
              areas, "an empty owning team: the owner rule abstained for most of the area's files (unowned)"),
        table("Start here", ["area", "path", "changes in the last 90 days"], start,
              "the most-changed files of each area, at most three"),
        table("Retiring APIs by area", ["area", "symbol", "call sites"], retiring,
              "" if retiring else "no tracked symbol has a call site in this repo"),
        table("Where bugs came from", ["path", "bug-introducing commits", "changes in the last year", "fix keys"],
              bugs, "" if bugs else f"bug sources exist for {', '.join(szz) or 'no repo'} only"),
        table("Who calls out", ["caller", "callee", "calls"], calls,
              "calls of a tracked symbol and of the functions that make them" if calls else
              "this repo calls no tracked symbol"),
        table("Knowledge base", ["table", "rows"], b.kb_counts(), "rows in the whole block, every repo"),
    ]
    v = page(b, "home", repo, {"repo": repo}, sections, [(r, href("home", repo=r)) for r in names])
    return v, {"repo": repo, "clock": clock, "sites": sites, "areas": areas, "start": start, "bugs": bugs,
               "calls": calls, "szz": szz, "year": year}


def home(b, repo=None):
    return _home(b, repo)[0]


def scopes(b):
    """Every (repo, symbol) with call sites as of the snapshot, the most sites first: the website's picker."""
    teams, rows = Counter(p for ps in b.team_pairs.values() for p in ps), []
    for r, s, n in b.pairs:
        b.scope(r, s)  # owner_teams reads the pair point() aims at
        st = [t[4] for t in b.rows("owner_teams")[1]]
        # the API's status is its worst team's, in the owner view's words: one stalled team holds the date
        word = next((w for k, w in (("stalled", "STALLED"), ("blocked", "blocked"), ("moving", "moving")) if k in st),
                    "done")
        rows.append([r, s, n, teams[(r, s)], st.count("stalled"), word, *plan_for(b.cfg, b.plan, r, s)])
    return page(b, "scopes", "Retiring APIs", {}, [table("Retiring APIs", ["repo", "symbol", "call sites", "teams",
                                                                           "stalled teams", "status", "replacement",
                                                                           "removal date"], rows)])


# The pipeline's steps as each leaves rows in the block, per repository: (step, what it makes, the query counting a
# repository's rows, who it's expected for). "all": every repository; "tracker": a dataset with a ticket tracker
# (meridian.toml [datasets.*] tracker); "symbols": a dataset that tracks retiring APIs; "sites": a repository with
# call sites after the join. Counts only, and parse errors with their file: no person, no text from a commit.
STEPS = (
    ("collect", "commits", "SELECT repo, count(*) FROM git_commit GROUP BY repo", "all"),
    ("tickets", "commits linked to tickets", "SELECT repo, count(*) FROM commit_ticket GROUP BY repo", "tracker"),
    ("bug history", "bug-introducing commits (SZZ)", "SELECT repo, count(*) FROM bug_inducing GROUP BY repo",
     "tracker"),
    ("owners", "files with an owner team", "SELECT repo, count(*) FROM file_owner WHERE owner_team != 'unowned' "
     "GROUP BY repo", "all"),
    ("scan", "uses of a retiring API found", "SELECT repo, count(*) FROM candidate GROUP BY repo", "symbols"),
    ("resolve", "uses resolved to their target", "SELECT repo, count(*) FROM resolution WHERE detection != "
     "'ast_unresolved' GROUP BY repo", "symbols"),
    ("join", "call sites", "SELECT repo, count(DISTINCT call_site_id) FROM call_site c WHERE known_at <= "
     "(SELECT snapshot_at FROM run WHERE run_id = :run) AND status = 'present' AND known_at = (SELECT max(known_at) "
     "FROM call_site d WHERE d.call_site_id = c.call_site_id AND d.known_at <= (SELECT snapshot_at FROM run "
     "WHERE run_id = :run)) GROUP BY repo", "symbols"),
    ("graph", "APIs with a blast radius", "SELECT repo, count(*) FROM blast_radius GROUP BY repo", "sites"),
)


RESOLVE_WARN = 0.25   # a quarter of a repository's uses unresolved is a problem; fewer are references the join skips


def _count(db, sql, run=None):
    try:
        return dict(db.execute(sql, {"run": run}).fetchall())
    except sqlite3.Error:  # a step whose table this block doesn't have: nothing from it
        return {}


def pipeline(b):
    """Every repository by every pipeline step: what the step left in the block, and whether that's a problem. For
    the on-call console (Model-Deployment/ops); the website never serves it.
    green: rows where rows are expected; amber: rows, but some failed (unparsed files, unresolved uses); red: none
    where some are expected; grey: not expected for this repository (no tracker, no tracked API)."""
    datasets = (b.cfg or {}).get("datasets", {})
    tracker, symbols, configured = set(), set(), set()
    for d in datasets.values():
        for r in d.get("repos", ()):
            name = r if isinstance(r, str) else r.get("name") or r.get("repo")
            configured.add(name)
            if d.get("tracker", "none") != "none":
                tracker.add(name)
            if d.get("symbols"):
                symbols.add(name)
    # every repository the config or the run names, so one whose collect left nothing is a red row, not a missing one
    repos = sorted((configured | set(b.shas) | set(_count(b.db, STEPS[0][2]))) - {None})
    counts = {step: _count(b.db, sql, b.run_id) for step, _, sql, _ in STEPS}
    failed = {}
    if _table(b.db, "parse_failure"):
        for repo, path, error in b.db.execute("SELECT repo, path, error FROM parse_failure ORDER BY repo, path"):
            failed.setdefault(repo, []).append(f"{path}: {error}")
    unresolved = _count(b.db, "SELECT repo, count(*) FROM resolution WHERE detection = 'ast_unresolved' GROUP BY repo")
    rows, problems = [], []
    for repo in repos:
        for step, what, _, rule in STEPS:
            n = counts[step].get(repo, 0)
            expected = (rule == "all" or (rule == "tracker" and repo in tracker) or
                        (rule == "symbols" and repo in symbols) or (rule == "sites" and counts["join"].get(repo)))
            issue = ""
            if not expected:
                state, detail = "grey", {"tracker": "no ticket tracker for this repository", "symbols":
                                         "no retiring API tracked here", "sites": "no call sites to walk"}.get(rule, "")
                if n:
                    state, detail = "green", f"{n:,} {what}"
            elif not n:
                state, detail = "red", f"no {what}"
                issue = f"{step} produced nothing for {repo}"
            elif step == "scan" and failed.get(repo):
                state, detail = "amber", f"{n:,} {what}; {len(failed[repo])} files couldn't be parsed"
                more = len(failed[repo]) - 5
                issue = "; ".join(failed[repo][:5]) + (f"; and {more} more" if more > 0 else "")
            elif step == "resolve" and unresolved.get(repo, 0) >= RESOLVE_WARN * (n + unresolved.get(repo, 0)):
                u = unresolved[repo]
                state, detail = "amber", f"{n:,} {what}; {u} unresolved ({u / (n + u):.0%})"
                issue = (f"{u} of {n + u} uses of a retiring API ({u / (n + u):.0%}) couldn't be resolved to their "
                         f"target: the join can't place them")
            else:
                u = unresolved.get(repo) if step == "resolve" else 0
                state, detail = "green", f"{n:,} {what}" + (f"; {u} unresolved" if u else "")
            rows.append([repo, step, state, n, detail])
            if issue:
                problems.append([repo, step, state, issue])
    who = {"all": "every repository", "tracker": "repositories with a ticket tracker",
           "symbols": "repositories that track a retiring API", "sites": "repositories with call sites"}
    steps = [[step, what, who[rule]] for step, what, _, rule in STEPS]
    return page(b, "pipeline", "Pipeline by repository", {}, [
        table("Steps", ["step", "what it makes", "expected for"], steps),
        table("Pipeline by repository", ["repo", "step", "state", "rows", "detail"], rows,
              f"block {b.run_id[:8]}, run status {b.status}, snapshot {b.at}"),
        table("Problems", ["repo", "step", "state", "what"], problems,
              "" if problems else "every step left rows wherever rows are expected"),
    ])


AGENT_FILES = {"claude": "CLAUDE.md", "codex": "AGENTS.md"}
EXPORT_LINES = 300


def _more(rows, cap, what):
    return rows[:cap] + ([f"- and {len(rows) - cap} more {what}"] if len(rows) > cap else [])


def export(b, repo=None, agent="claude"):
    """(file name, markdown) for a coding agent: the repo's home plus its retiring APIs' teams, blast radius and
    stored one-line swaps. Facts only (paths, scopes, counts, SHAs, ticket keys, team names): no commit subject or
    ticket text, no person, and any line _UNSAFE reads is dropped. CLAUDE.md and AGENTS.md differ only by name."""
    if isinstance(b, Site):
        b = b.pick("home")
    if agent not in AGENT_FILES:
        raise NotFound(f"no agent {agent}: claude or codex")
    name = AGENT_FILES[agent]
    _, d = _home(b, repo)  # leaves asof on (repo, every symbol)
    repo = d["repo"]
    sites, symbols = d["sites"], sorted({s for _, _, s, _, _ in d["sites"]})
    swap = {n: f"{m}.{x}" for (_, n), (m, x) in RULES.items()}
    blast = {r[0]: r[1:] for r in b.rows("home_blast")[1]}
    fix_keys = dict(b.db.execute("SELECT path, fix_keys FROM file_bug_fixes WHERE repo = ?", (repo,)))
    out = [f"# {name} · {repo}", "",
           f"Facts about {repo} from Meridian's block, as of the snapshot. Teams, never people.", "",
           f"- repo: {repo}", f"- run_id: {b.run_id}", f"- snapshot_at: {b.at}"]
    out += [f"- pinned SHA: {b.shas[repo]}"] if b.shas.get(repo) else []
    out += [f"- repo clock (newest commit): {d['clock']}", "", "## Rules for coding agents", ""]
    for s in symbols:
        n = sum(x[2] == s for x in sites)
        out.append(f"- Add no new calls to `{s}` ({n} call sites left)" + (f"; use `{swap[s]}`." if s in swap else "."))
    if not symbols:
        out.append("- No tracked API is being retired in this repo.")
    out += ["- Hotspot files (below) get small changes: one concern per change.",
            "- An area's owning team reviews changes to it. An area marked unowned has no owner team: a person "
            "routes the review.",
            "- Calls inside `except` have no automatic swap: change them by hand and keep the same handling."]
    out += _more([f"  - `except` call: {p}:{ln} ({s})" for p, ln, s, _, e in sites if e], 10, "calls inside except")
    out += ["", "## Areas", "",
            "| area | files | changed in the last year | changes in the last 90 days | owning team |",
            "|---|---|---|---|---|"]
    out += _more([f"| {a} | {f} | {y} | {r} | {t or 'unowned, needs review'} |" for a, f, y, r, t in d["areas"]],
                 40, "areas")
    out += ["", "## Hotspots", "", "The most-changed files of each area in the last 90 days, with their bug-fix keys.",
            ""]
    hot = sorted(d["start"], key=lambda r: (-r[2], r[1]))
    out += _more([f"- {p} ({a}): {n} changes in the last 90 days" +
                  (f"; fixes {', '.join(json.loads(fix_keys[p]))}" if p in fix_keys else "")
                  for a, p, n in hot], 30, "files")
    out += ["", "Where bugs came from (SZZ):", ""]
    out += [f"- {p}: {n} bug-introducing commits, {y} changes in the last year; fixes {k}"
            for p, n, y, k in d["bugs"]] or [f"- none: bug sources exist for {', '.join(d['szz']) or 'no repo'} only"]
    out += ["", "## Retiring APIs", ""]
    for s in symbols:
        teams = Counter(t for _, _, x, t, _ in sites if x == s)
        line = f"- `{s}`" + (f" → `{swap[s]}`" if s in swap else "") + \
            f": {sum(teams.values())} call sites left; teams " + \
            ", ".join(f"{t} ({n})" for t, n in sorted(teams.items(), key=lambda x: (-x[1], x[0])))
        if s in blast:
            line += f"; blast radius {blast[s][1]} calls in {blast[s][2]} files, depth up to 3"
        out.append(line)
    out += [] if symbols else ["- none"]
    out += ["", "## Call graph", "", "Calls of the retiring APIs and of the functions that make them.", ""]
    out += [f"- {a} → {c} ({n} calls)" for a, c, n in d["calls"]] or ["- none: this repo calls no tracked symbol"]
    swaps = []
    for _, where, _, _, body in b.suggestions("diff"):
        old = [x[1:].strip() for x in body.split("\n") if x.startswith("-") and not x.startswith("---")]
        new = [x[1:].strip() for x in body.split("\n") if x.startswith("+") and not x.startswith("+++")]
        if len(old) == len(new) == 1:
            swaps.append(f"- {where}: `{old[0]}` → `{new[0]}`")
    out += ["", "## Ready one-line swaps", ""] + (_more(swaps, 40, "swaps") or ["- none stored in this block"])
    share = b.cfg.get("ownership", {}).get("min_share", 0.30)
    out += ["", "## What this file doesn't know", "",
            "- Bug sources are per file, not per method or line.",
            f"- Bug sources (SZZ) exist for {', '.join(d['szz']) or 'no repo'} only.",
            "- Call edges reach only towards tracked APIs, two levels up: other calls are not in the block.",
            "- One snapshot: no trend, nothing about faster or slower.",
            f"- Ownership abstains below a {share} commit share: those files show as unowned."]
    person = _words([p for p in G.names(b.db)[1] if len(p) > 3])  # shorter names match words (tests/test_views.py)
    # the file's own name isn't a person, though a contributor may be called Claude
    out = [x for x in out if not (_UNSAFE.search(x) or _EMAIL.search(x) or
                                  person and person.search(x.replace(name, "")))]
    if len(out) > EXPORT_LINES:
        out = out[:EXPORT_LINES - 1] + [f"- and {len(out) - EXPORT_LINES + 1} more lines"]
    return name, "\n".join(out) + "\n"


def href(*segments, **query):
    """A link: each path segment is escaped on its own (a real team is named like "org/repo"), then the query."""
    path = "/" + "/".join(quote(str(s), safe="") for s in segments)
    q = urlencode({k: v for k, v in query.items() if v is not None})
    return path + ("?" + q if q else "")


def route(b, path):
    """(view dict, as_json) for a request path, or NotFound. b: a Block, or a Site (decision 8)."""
    if isinstance(b, Site):
        url = urlsplit(path)
        parts = [unquote(p) for p in url.path.strip("/").split("/") if p]
        parts = parts[1:] if parts[:1] == ["api"] else parts
        view = "staff" if not parts or parts == ["staff"] else parts[0]
        if view not in VIEWS:
            raise NotFound(f"no view at {url.path}")
        src = b.pick(view)
        if src is b.real:
            return route(src, path)
        try:  # the fixture's own page if it has this one (its push list links to its pushes), else its default
            v, as_json = route(src, path)
        except NotFound:  # a link from a real page names the real block's repo, symbol, team or push
            v, as_json = route(src, ("/api" if url.path.startswith("/api") else "") + default_path(src, view))
        v["meta"] = {**v["meta"], "note": f"{v['meta']['note']}; {Site.FALLBACK}"}
        return v, as_json
    url = urlsplit(path)
    args = {k: v[0] for k, v in parse_qs(url.query).items()}
    parts = [unquote(p) for p in url.path.strip("/").split("/") if p]
    as_json = bool(parts) and parts[0] == "api"
    if as_json:
        parts = parts[1:]
    if parts == ["staff"]:
        parts = []
    repo, symbol = args.get("repo"), args.get("symbol")
    if not parts:
        return staff(b, repo, symbol), as_json
    view, rest = parts[0], parts[1:]
    if view == "owner" and len(rest) == 1:
        return owner(b, rest[0], repo), as_json
    if view == "consumer" and len(rest) == 1:
        return consumer(b, rest[0], repo, symbol), as_json
    if view == "push" and len(rest) <= 1:
        return push(b, rest[0] if rest else None), as_json
    if view == "tickets" and not rest:
        return tickets(b, repo, symbol), as_json
    if view == "home" and not rest:
        return home(b, repo), as_json
    if view == "scopes" and not rest:
        return scopes(b), as_json
    raise NotFound(f"no view at {url.path}")


# ---- rendering ----

def esc(v):
    return html.escape("" if v is None else str(v))


CSS = """:root{color-scheme:light;--page:#f9f9f7;--surface:#fcfcfb;--ink:#0b0b0b;--ink2:#52514e;--grid:#e1e0d9;
--ring:rgba(11,11,11,.10);--link:#1c5cab;--warn:#fff4d6}
@media (prefers-color-scheme:dark){:root{color-scheme:dark;--page:#0d0d0d;--surface:#1a1a19;--ink:#f0efec;
--ink2:#c3c2b7;--grid:#2c2c2a;--ring:rgba(255,255,255,.10);--link:#86b6ef;--warn:#3a2f10}}
body{margin:0;background:var(--page);color:var(--ink);font:14px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif}
header,section,nav{max-width:1100px;margin:0 auto;padding:12px 16px}h1{font-size:20px;margin:0}
h2{font-size:15px;margin:6px 0}.meta,.note{color:var(--ink2);font-size:12px}a{color:var(--link)}
.banner{background:var(--warn);padding:6px 10px;border-radius:6px;margin-top:8px}
.scroll{overflow-x:auto;background:var(--surface);box-shadow:0 0 0 1px var(--ring);border-radius:8px}
table{border-collapse:collapse;width:100%}th,td{text-align:left;padding:5px 10px;border-bottom:1px solid var(--grid)}
th{color:var(--ink2);font-weight:500;font-size:12px}pre{white-space:pre-wrap;background:var(--surface);margin:0 0 8px;
padding:8px 10px;border-radius:8px;box-shadow:0 0 0 1px var(--ring);font:13px/1.5 ui-monospace,Consolas,monospace}
nav a{margin-right:14px}.headline{font-size:18px;font-weight:600;margin:4px 0 8px}"""


def to_html(v):
    m = v["meta"]
    cov = " · ".join(f"{c['metric']} {c['numerator']} of {c['denominator']}" for c in m["coverage"])
    cov = cov or "no coverage rows"
    banner = f'<p class="banner">{esc(m["note"])}</p>' if m["data"] == "fixture" else ""
    out = [f"<header><h1>{esc(v['title'])}</h1>",
           f'<p class="meta">run <code>{esc(m["run_id"])}</code> · snapshot_at {esc(m["snapshot_at"])} · '
           f'{esc(m["data"])} block · coverage: {esc(cov)}</p>{banner}</header>']
    if v["links"]:
        out.append("<nav>" + "".join(f'<a href="{esc(u)}">{esc(t)}</a>' for t, u in v["links"]) + "</nav>")
    for s in v["sections"]:
        out.append(f"<section><h2>{esc(s['title'])}</h2>")
        if s.get("note"):
            out.append(f'<p class="note">{esc(s["note"])}</p>')
        if s.get("headline"):
            out.append(f'<p class="headline">{esc(s["headline"])}</p>')
        if "diffs" in s:
            for d in s["diffs"]:
                out.append(f'<p class="note">{esc(d["where"])} · {esc(d["team"])} · {esc(d["source"])}</p>'
                           f"<pre>{esc(d['body'])}</pre>")
            if not s["diffs"]:
                out.append('<p class="note">no rows on this block</p>')
        elif "rows" in s:
            if s["rows"]:
                head = "".join(f"<th>{esc(c)}</th>" for c in s["columns"])
                body = "".join("<tr>" + "".join(f"<td>{esc(x)}</td>" for x in r) + "</tr>" for r in s["rows"])
                out.append(f'<div class="scroll"><table><tr>{head}</tr>{body}</table></div>')
            else:
                out.append('<p class="note">no rows on this block</p>')
        else:
            for t in s["texts"]:
                out.append(f'<p class="note">{esc(t["kind"])} · {esc(t["target"])} · {esc(t["source"])}</p>'
                           f"<pre>{esc(t['body'])}</pre>")
            if not s["texts"]:
                out.append('<p class="note">nothing to say on this block</p>')
        out.append("</section>")
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" '
            f'content="width=device-width,initial-scale=1"><title>Meridian · {esc(v["title"])}</title>'
            f"<style>{CSS}</style></head><body>{''.join(out)}</body></html>")


def to_json(v):
    return json.dumps(v, indent=1, sort_keys=True, ensure_ascii=False, default=str) + "\n"


TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png", ".mp4": "video/mp4",
         ".woff2": "font/woff2", ".json": "application/json; charset=utf-8"}


ZIPPED = ("text/", "application/json", "image/svg+xml")


@functools.lru_cache(maxsize=256)
def gzipped(data):
    """data gzipped, kept: the site's files and the views' answers never change while the server runs."""
    return gzip.compress(data, compresslevel=6, mtime=0)


def static(site, path):
    """(code, bytes, content type, headers) for a GET of the website in `site` (a resolved folder). A path that
    leaves the folder is refused; one that names no file gets index.html (the single-page app routes it)."""
    rel = unquote(urlsplit(path).path).lstrip("/")
    target = (site / rel).resolve()
    if "\\" in rel or (target != site and site not in target.parents):  # a backslash climbs out on Windows only
        return 403, b"outside the site", "text/plain; charset=utf-8", {}
    if not target.is_file():
        target = site / "index.html"
    if not target.is_file():
        return 404, b"no index.html in the site", "text/plain; charset=utf-8", {}
    if target.name == "index.html":
        extra = {"Cache-Control": "no-cache"}
    elif rel.startswith(("assets/", "fonts/")):  # Vite names each asset by its content, and the fonts never change
        extra = {"Cache-Control": "public, max-age=31536000, immutable"}
    else:
        extra = {}
    return 200, target.read_bytes(), TYPES.get(target.suffix.lower(), "application/octet-stream"), extra


# Security headers on every answer, errors included. The CSP allows what the site loads and nothing else: its own
# files (its fonts too, site/public/fonts), data: images (landing.css), the risk service for Check it (lib.js RISK, a
# *.run.app URL) and index.html's inline theme script by its hash, taken from the served file at start, so an edit
# to that script can't break the page. Inline styles stay allowed: the server-rendered pages and index.html use a
# <style> block. No upgrade-insecure-requests: a local run is plain http. MERIDIAN_CSP_REPORT_ONLY=1 sends the CSP
# as report-only, a way back without a code change if a browser blocks something the tests missed.
CSP = {
    "default-src": ["'self'"],
    "script-src": ["'self'"],
    "style-src": ["'self'", "'unsafe-inline'"],
    "font-src": ["'self'"],
    "img-src": ["'self'", "data:", "blob:"],
    "connect-src": ["'self'", "https://*.run.app"],
    "object-src": ["'none'"],
    "base-uri": ["'self'"],
    "form-action": ["'self'"],
    "frame-ancestors": ["'none'"],
}
SECURITY_HEADERS = {
    "Strict-Transport-Security": "max-age=31536000",   # Cloud Run is HTTPS only; browsers ignore it on local http
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=(), usb=(), browsing-topics=()",
    "Cross-Origin-Opener-Policy": "same-origin",
}
_INLINE_SCRIPT = re.compile(r"<script\b(?![^>]*\bsrc\s*=)[^>]*>(.*?)</script\s*>", re.S | re.I)


def inline_script_hashes(page):
    """The CSP source for each inline <script> in an HTML page: 'sha256-...' of its exact text."""
    return [f"'sha256-{base64.b64encode(hashlib.sha256(s.encode('utf-8')).digest()).decode()}'"
            for s in _INLINE_SCRIPT.findall(page)]


def security_headers(site=None, report_only=None):
    """The headers every answer carries. site: the website's folder, whose index.html's inline scripts the CSP lets
    run by hash."""
    index = Path(site) / "index.html" if site else None
    scripts = inline_script_hashes(index.read_text(encoding="utf-8")) if index and index.is_file() else []
    csp = dict(CSP, **{"script-src": CSP["script-src"] + scripts})
    if report_only is None:
        report_only = os.environ.get("MERIDIAN_CSP_REPORT_ONLY") == "1"
    name = "Content-Security-Policy-Report-Only" if report_only else "Content-Security-Policy"
    return {**SECURITY_HEADERS, name: "; ".join(f"{k} {' '.join(v)}" for k, v in csp.items())}


QUERY_ARGS = ("repo", "symbol", "agent")  # the only arguments route() and export() read


def canonical(path):
    """The one spelling of a request: its path segments re-escaped, empty ones dropped, and only QUERY_ARGS, sorted.
    The server keys its answers by it, so extra arguments, slashes or escapes can't make it compute a view again
    (seconds, under the lock) or push real answers out of memory."""
    path, _, query = path.split("#")[0].partition("?")  # not urlsplit: it reads //api/home as a host named api
    q = urlencode(sorted((k, v[0]) for k, v in parse_qs(query).items() if k in QUERY_ARGS))
    return "/" + "/".join(quote(unquote(p), safe="") for p in path.split("/") if p) + ("?" + q if q else "")


def serve(b, port, site=None, host="127.0.0.1", extra=None):
    """site: a folder to serve the website from for every path but /api (None: the server-rendered pages).
    extra: {path: function() -> dict}, JSON answers that don't read the block (no lock, not kept here): the
    deployment's system panel (Model-Deployment/views/system.py, through --extra)."""
    extra = extra or {}
    site = Path(site).resolve() if site else None
    secure = security_headers(site)

    class Handler(http.server.BaseHTTPRequestHandler):
        # Errors the standard library answers itself (a POST or HEAD is 501, a malformed request 400): plain text,
        # no HTML page, and the Server header names no Python version
        error_message_format = "%(code)d %(explain)s\n"
        error_content_type = "text/plain; charset=utf-8"

        def version_string(self):
            return "meridian"

        def end_headers(self):  # every answer, the standard library's errors included
            for k, v in secure.items():
                self.send_header(k, v)
            super().end_headers()

        def reply(self, code, body, kind, headers):
            data = body.encode("utf-8") if isinstance(body, str) else body
            if kind.startswith(ZIPPED):
                headers = {**headers, "Vary": "Accept-Encoding"}
                if len(data) > 1024 and "gzip" in self.headers.get("Accept-Encoding", ""):
                    data, headers = gzipped(data), {**headers, "Content-Encoding": "gzip"}
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(data)))
            for k, v in headers.items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            url, headers = urlsplit(self.path), {}
            try:
                if url.path.rstrip("/") in extra:  # no block read: no lock
                    code, body = 200, to_json(extra[url.path.rstrip("/")]())
                    kind, headers = "application/json; charset=utf-8", {"Cache-Control": "no-cache"}
                elif site and url.path != "/api" and not url.path.startswith("/api/"):  # no block read: no lock
                    code, body, kind, headers = static(site, self.path)
                elif url.path.rstrip("/") == "/api/export":
                    key = canonical(self.path)
                    args = {k: v[0] for k, v in parse_qs(urlsplit(key).query).items()}
                    name, body = kept(key, lambda: export(b, args.get("repo"), args.get("agent", "claude")))
                    code, kind = 200, "text/markdown; charset=utf-8"
                    headers = {"Content-Disposition": f'attachment; filename="{name}"'}
                else:
                    key = canonical(self.path)
                    body, kind = kept(key, lambda: view(key))
                    code = 200
            except NotFound as e:
                code, body, kind = 404, str(e), "text/plain; charset=utf-8"
            except Exception:  # any other failure is a 500, never a dropped connection
                log(f"GET {self.path} failed:\n{traceback.format_exc()}")
                code, body, kind = 500, "the view failed; the server log has the traceback", "text/plain; charset=utf-8"
            self.reply(code, body, kind, headers)

        def log_message(self, *a):  # one line per request on stdout, like the rest of the pipeline
            log(f"{self.command} {self.path}")

    lock = threading.Lock()
    answers = {}  # path -> (body, kind or filename): the block is read-only, so a path's answer never changes

    def kept(key, build):
        """The answer kept for key, else build() it under the lock (one at a time: see the module docstring). A kept
        answer never waits for the lock, so a slow first build (an export takes seconds) holds up no one else."""
        hit = answers.get(key)
        if hit is None:
            with lock:
                hit = answers.get(key)
                if hit is None:
                    hit = build()
                    if len(answers) >= 2048:  # shortcut: forget everything at a cap, so the dict can't grow unbounded
                        answers.clear()
                    answers[key] = hit
        return hit

    def view(key):
        v, as_json = route(b, key)
        return (to_json(v), "application/json; charset=utf-8") if as_json else (to_html(v), "text/html; charset=utf-8")

    srv = http.server.ThreadingHTTPServer((host, port), Handler)
    srv.daemon_threads = True
    return srv


def fixture_db():
    """KNOWLEDGE-BASE.md's fixture, acme/shop at R2, in memory (tests/test_kb.py builds it)."""
    sys.path.append(str(Path(__file__).resolve().parents[1]))
    import importlib.util
    spec = importlib.util.spec_from_file_location("kb_fixture", Path(__file__).resolve().parents[1] / "tests" /
                                                  "test_kb.py")
    K = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(K)
    src, db = K.build(), sqlite3.connect(":memory:", check_same_thread=False)  # the server reads it from its threads
    src.commit()
    src.backup(db)
    src.close()
    return db, K.R2[0]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--run-id", help="the block: out/<run_id>/meridian.sqlite")
    ap.add_argument("--config", type=Path, default=CONFIG, help="meridian.toml")
    ap.add_argument("--db", type=Path, help="read this SQLite file instead of the run's block")
    ap.add_argument("--fixture", action="store_true", help="every view from KNOWLEDGE-BASE.md's fixture acme/shop")
    ap.add_argument("--real-only", action="store_true",
                    help="every view from the real block, even one with no rows there (default: decision 8)")
    ap.add_argument("--serve", type=int, metavar="PORT", help="serve on http://HOST:PORT/")
    ap.add_argument("--extra", metavar="MODULE", help="with --serve: also answer MODULE.ROUTES, {path: function}, as "
                    "JSON (Cloud Run: views.system, the system panel)")
    ap.add_argument("--host", default="127.0.0.1",
                    help="with --serve: the address to listen on (Cloud Run: 0.0.0.0)")
    ap.add_argument("--site", type=Path, metavar="DIR",
                    help="with --serve: the website's files, served for every path but /api/ (index.html if none)")
    ap.add_argument("--path", default="/", help="without --serve: print this page's JSON (e.g. /api/tickets)")
    ap.add_argument("--save-texts", action="store_true",
                    help="write the block's texts to views_cache/<run_id>.json for the next start, and exit")
    a = ap.parse_args(argv)
    if a.site and not (a.site / "index.html").is_file():
        raise SystemExit(f"--site {a.site}: no index.html there")
    cfg = load_config(a.config)
    dbs = []
    try:
        fixture = None
        if a.fixture or not a.real_only:
            db, run_id = fixture_db()
            dbs.append(db)
            fixture = Block(db, cfg, run_id, fixture=True, cache=Cache())
        if a.fixture:
            site = fixture
        else:
            if not a.run_id:
                raise SystemExit("pass --run-id, or --fixture")
            path = Path(a.db or handoff(cfg, a.run_id) / "meridian.sqlite")
            if not path.exists():
                raise SystemExit(f"no block at {path}: run the writer first, or pass --db")
            db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, check_same_thread=False)
            dbs.append(db)
            if a.serve is not None:  # the log is stdout: --path prints only the page's JSON there
                if missing := missing_indexes(db):  # a block written before them starts several times slower
                    log(f"the block has no {', '.join(missing)}: add them with "
                        f"python -m meridian.writer --run-id {a.run_id} --index --db {path}")
            texts_file = TEXTS_DIR / f"{a.run_id}.json"
            real = Block(db, cfg, a.run_id, cache=Cache(), texts_file=None if a.save_texts else texts_file)
            if a.save_texts:
                real.save_texts(texts_file)
                log(f"{len(real.texts)} texts for run {a.run_id} -> {texts_file}")
                return 0
            if a.serve is not None:
                how = (f"read from {texts_file.name}" if real.texts_saved else
                       "written: templates or the committed cache (the LLM is off here); --save-texts keeps them")
                log(f"run {a.run_id}: {len(real.texts)} texts {how}")
            site = Site(real, fixture)
            for v in VIEWS if a.serve is not None else ():  # decision 8's measure, logged on every start
                log(f"  {v}: {site.rows[v]} rows on the real block, so from the "
                    f"{'real block' if site.pick(v) is site.real else 'fixture'}")
        if a.serve is None:
            try:
                v, _ = route(site, a.path)
            except NotFound as e:
                raise SystemExit(str(e)) from None
            sys.stdout.write(to_json(v))
            return 0
        extra = importlib.import_module(a.extra).ROUTES if a.extra else None
        srv = serve(site, a.serve, a.site, a.host, extra)
        log(f"http://{a.host}:{a.serve}/ · {'fixture' if a.fixture else 'run ' + a.run_id}")
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            srv.server_close()
    finally:
        for db in dbs:
            db.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
