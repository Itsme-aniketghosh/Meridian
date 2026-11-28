"""S9's no-names bar on the real block: no person's name, email or person id on any page the views serve, nor in
any /api/* answer, /api/home and /api/export included. Runs where the real block is (it holds real names), so it is
skipped without one:

    # from Data-Pipeline/:
    MERIDIAN_BLOCK=../out/<run_id>/meridian.sqlite MERIDIAN_RUN_ID=<run_id> \
        python -m unittest tests.test_views_no_names -v

"Every page" is a crawl, over real HTTP through serve(), the way Cloud Run serves it: it starts at each view and each
repo's home, and follows every link a page or answer holds (HTML hrefs, and JSON strings that are paths). Each page
is asked for both ways, as HTML and as /api JSON, and /api/export for every repo and both agents.

A name is what the fact gate refuses (agents.names(): person.name of everyone who isn't a bot, longer than 3
characters, as whole words, any case), the same rule export() filters by, less the two agents the export is named
for (AGENT_WORDS). An email is anything _EMAIL reads: no email
belongs on a page, the block's or not. Person ids are checked too (16 hex characters, never shown). Writes what it
crawled and what it found to Model-Deployment/reports/views_no_names.json, the evidence for PLAN S9.
"""
import json
import os
import re
import sqlite3
import threading
import unittest
import urllib.request
from html import unescape
from pathlib import Path
from urllib.parse import quote, urlsplit

from meridian import agents as G
from meridian import views as V
from meridian.common import CONFIG, load_config
from meridian.fact_gate import _EMAIL, _words
from meridian.llm_cache import Cache

BLOCK = os.environ.get("MERIDIAN_BLOCK")
RUN_ID = os.environ.get("MERIDIAN_RUN_ID")
REPORT = Path(__file__).resolve().parents[2] / "Model-Deployment" / "reports" / "views_no_names.json"
MAX_PAGES = 3000           # a crawl bigger than this is a link loop, not a site: the test says so instead of hanging
SEEDS = ("/", "/push", "/tickets", "/home", "/scopes")   # owner and consumer pages need a name: reached by links
_HREF = re.compile(r'href="([^"]+)"')
# The export's agents, which the product names on purpose (CLAUDE.md, AGENTS.md). Block c5118b01 has a contributor
# whose name is one of them, so as a name they'd fail every Claude export on its own title.
AGENT_WORDS = {"claude", "codex"}


def links(body, kind):
    """The site's own paths in a page: hrefs in HTML, strings that start with / in JSON."""
    if kind.startswith("text/html"):
        found = [unescape(h) for h in _HREF.findall(body)]
    elif kind.startswith("application/json"):
        found, stack = [], [json.loads(body)]
        while stack:
            x = stack.pop()
            if isinstance(x, dict):
                stack.extend(x.values())
            elif isinstance(x, list):
                stack.extend(x)
            elif isinstance(x, str) and x.startswith("/") and not x.startswith("//") and " " not in x:
                found.append(x)
    else:
        return []
    return [h for h in found if not urlsplit(h).scheme and not urlsplit(h).netloc]


def both_ways(path):
    """A page's path and its /api twin (or the reverse)."""
    url = urlsplit(path)
    api = url.path == "/api" or url.path.startswith("/api/")
    page = (url.path[4:] or "/") if api else url.path
    page = "/" if page == "/staff" else page
    q = f"?{url.query}" if url.query else ""
    return {page + q, "/api" + (page if page != "/" else "/staff") + q}


@unittest.skipUnless(BLOCK and Path(BLOCK).is_file() and RUN_ID,
                     "set MERIDIAN_BLOCK and MERIDIAN_RUN_ID to the real block")
class NoNames(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cfg = load_config(CONFIG)
        cls.db = sqlite3.connect(Path(BLOCK).resolve().as_uri() + "?mode=ro", uri=True, check_same_thread=False)
        fdb, frun = V.fixture_db()
        cls.fdb = fdb
        fixture = V.Block(fdb, cfg, frun, fixture=True, cache=Cache())
        cls.site = V.Site(V.Block(cls.db, cfg, RUN_ID, cache=Cache()), fixture)
        q = lambda sql: {r[0] for r in cls.db.execute(sql, (RUN_ID,)) if r[0]}
        cls.people = [p for p in G.names(cls.db)[1] if len(p) > 3 and p.lower() not in AGENT_WORDS]
        cls.named = _words(cls.people)
        cls.person_ids = q("SELECT person_id FROM person WHERE run_id = ?")
        cls.repos = sorted(q("SELECT DISTINCT repo FROM git_commit WHERE run_id = ?"))
        cls.srv = V.serve(cls.site, 0)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        cls.db.close()
        cls.fdb.close()

    def get(self, path):
        try:
            with urllib.request.urlopen(self.base + quote(path, safe="/?=&%:"), timeout=120) as r:
                return r.status, r.read().decode("utf-8"), r.headers.get("Content-Type", "")
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode("utf-8", "replace"), e.headers.get("Content-Type", "")

    def hits(self, body):
        found = []
        if self.named:
            found += [f"name: {m.group(1)}" for m in self.named.finditer(body)]
        found += [f"email: {m.group(0)}" for m in _EMAIL.finditer(body)]
        found += [f"person_id: {p}" for p in self.person_ids if p in body]
        return found

    def test_no_page_names_a_person(self):
        todo = set()
        for s in SEEDS:
            todo |= both_ways(s)
        for repo in self.repos:
            todo |= both_ways(f"/home?repo={repo}")
            todo |= {f"/api/export?repo={repo}&agent={a}" for a in ("claude", "codex")}
        seen, bad, codes, missing = set(), {}, {}, []
        while todo:
            path = todo.pop()
            if path in seen:
                continue
            seen.add(path)
            self.assertLessEqual(len(seen), MAX_PAGES, "the crawl doesn't end: a link loop?")
            code, body, kind = self.get(path)
            codes[code] = codes.get(code, 0) + 1
            if code != 200:
                missing.append(path)
            self.assertEqual(code, 200, f"{path}: a link the site gives must answer: {body[:200]}")
            if found := self.hits(body):
                bad[path] = sorted(set(found))[:20]
            for h in links(body, kind) if code == 200 else ():
                todo |= both_ways(h) if not h.startswith("/api/export") else {h}
        REPORT.parent.mkdir(exist_ok=True)
        REPORT.write_text(json.dumps({  # counts and paths only: what a hit matched stays out of the file
            "run_id": RUN_ID, "pages": len(seen), "status_codes": {str(k): v for k, v in sorted(codes.items())},
            "not_200": sorted(missing),
            "people_checked": len(self.people), "person_ids_checked": len(self.person_ids),
            "pages_with_a_hit": sorted(bad), "pass": not bad}, indent=1) + "\n", encoding="utf-8")
        self.assertFalse(bad, f"{len(bad)} of {len(seen)} pages name a person: "
                              f"{json.dumps(dict(list(bad.items())[:5]), indent=1)}")
        self.assertGreater(len(seen), len(SEEDS) * 2, "the crawl found nothing past its seeds")


if __name__ == "__main__":
    unittest.main()
