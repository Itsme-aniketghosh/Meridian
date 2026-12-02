"""The on-call console: every part of Meridian on one page, for the engineers who keep it up (README.md here).

    # from the repo root:
    python Model-Deployment/ops/console.py                                     # http://127.0.0.1:8090/
    python Model-Deployment/ops/console.py --block out/<run_id>/meridian.sqlite --run-id <run_id>

Private by construction: it listens on 127.0.0.1 only and isn't deployed anywhere. It reads what a visitor can read
(the live website and scoring service, their URLs worked out from deploy.toml), GitHub Actions on this public
repository, and, given a block on this machine, what every pipeline step left for every client. No Google Cloud
login yet: the sources that need one are listed in README.md as the next step.

The browser asks this server, never the services: so the page has no CORS of its own to need, the GitHub limit (60
calls an hour per address, unauthenticated) is spent once per TTL, and the scoring check can send the website's
Origin and read back whether CORS lets it in, as a visitor's browser would.
"""
import argparse
import http.server
import json
import sqlite3
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

HERE = Path(__file__).resolve().parent
DEPLOY = HERE.parent                      # Model-Deployment/
ROOT = DEPLOY.parent
for p in (DEPLOY, ROOT / "Data-Pipeline"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
import deploy_config  # noqa: E402

PAGE = HERE / "page.html"
WEBSITE_PATHS = ("/api/home", "/api/system", "/api/scopes")   # what the console reads from the website: GET only
GITHUB_TTL_S = 300
TIMEOUT_S = 20


def service_urls(cfg):
    """Cloud Run's fixed URLs, https://<service>-<project number>.<region>.run.app, for the two services."""
    num, region = cfg["gcp"].get("project_number"), cfg["gcp"]["region"]
    if not num:
        return {}
    return {k: f"https://{cfg['services'][k]['name']}-{num}.{region}.run.app" for k in ("views", "risk")}


def fetch(url, method="GET", body=None, headers=None, timeout=TIMEOUT_S):
    """{ok, status, ms, body (JSON or None), headers, error}. Never raises: one source down is its own error."""
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "User-Agent": "meridian-ops-console", **({"Content-Type": "application/json"} if data else {}),
        **(headers or {})})
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw, status, hdrs = r.read(), r.status, dict(r.headers)
    except urllib.error.HTTPError as e:
        raw, status, hdrs = e.read(), e.code, dict(e.headers or {})
    except Exception as e:  # unreachable, timed out, TLS: the source's error, not the console's
        ms = round((time.perf_counter() - t0) * 1000)
        error = f"{type(e).__name__}: {e}"[:200]
        return {"ok": False, "status": 0, "ms": ms, "body": None, "headers": {}, "error": error}
    ms = round((time.perf_counter() - t0) * 1000)
    try:
        parsed = json.loads(raw) if raw else None
    except ValueError:
        parsed = None
    return {"ok": 200 <= status < 300, "status": status, "ms": ms, "body": parsed, "headers": hdrs, "error": None}


class BlockInfo:
    """What views.pipeline() reads of a block, without building the views' Block (its texts take a while)."""

    def __init__(self, db, cfg, run_id):
        self.db, self.cfg = db, cfg
        row = db.execute("SELECT run_id, snapshot_at, status, repo_shas FROM run WHERE run_id = ?",
                         (run_id,)).fetchone()
        if not row:
            raise LookupError(f"the block has no run {run_id}")
        self.run_id, self.at, self.status, shas = row
        self.shas = json.loads(shas or "{}")

    def meta(self):
        return {"run_id": self.run_id, "snapshot_at": self.at, "status": self.status, "data": "real", "note": ""}


class Console:
    def __init__(self, cfg, urls, block=None, run_id=None, get=fetch):
        self.cfg, self.urls, self.block, self.run_id, self.get = cfg, urls, block, run_id, get
        self.repo = cfg["github"]["repository"]
        self._github, self._pipeline, self.lock = {"at": 0.0, "value": None}, None, threading.Lock()

    def config(self):
        smoke = {"repo": self.cfg["smoke"].get("repo", "apache/spark"), "sha": self.cfg["smoke"]["sha"]}
        return {"urls": self.urls, "repository": self.repo, "smoke": smoke, "slow_ms": self.cfg["canary"]["max_p95_ms"],
                "block": bool(self.block), "run_id": self.run_id}

    def website(self, path):
        """GET one of the website's API paths (query kept), only those in WEBSITE_PATHS."""
        url = urlsplit(path)
        if url.scheme or url.netloc or not path.startswith("/") or url.path not in WEBSITE_PATHS:
            return {"ok": False, "status": 400, "error": f"not a path the console reads: {path}"}
        if "views" not in self.urls:
            return {"ok": False, "status": 0, "error": "the website's URL is unknown (no project number)"}
        r = self.get(self.urls["views"] + path)
        return {k: r[k] for k in ("ok", "status", "ms", "body", "error")}

    def score(self):
        """POST /score on the smoke commit with the website's Origin: does it answer, how fast, and does CORS let the
        website in (the header a visitor's browser would need)."""
        if "risk" not in self.urls:
            return {"ok": False, "status": 0, "error": "the scoring service's URL is unknown"}
        smoke = self.config()["smoke"]
        r = self.get(self.urls["risk"] + "/score", method="POST", body=smoke,
                     headers={"Origin": self.urls.get("views", "")})
        allowed = {k.lower(): v for k, v in r["headers"].items()}.get("access-control-allow-origin")
        return {**{k: r[k] for k in ("ok", "status", "ms", "body", "error")},
                "cors": allowed in (self.urls.get("views"), "*")}

    def github(self):
        """The last 100 workflow runs on main, read at most once per GITHUB_TTL_S."""
        with self.lock:
            if self._github["value"] is None or time.monotonic() - self._github["at"] > GITHUB_TTL_S:
                r = self.get(f"https://api.github.com/repos/{self.repo}/actions/runs?branch=main&per_page=100",
                             headers={"Accept": "application/vnd.github+json"})
                runs = (r["body"] or {}).get("workflow_runs") if r["ok"] else None
                if runs is not None:
                    keep = ("path", "name", "status", "conclusion", "created_at", "event", "run_number", "html_url")
                    self._github = {"at": time.monotonic(), "value": {
                        "ok": True, "read_at": time.time(), "runs": [{k: x.get(k) for k in keep} for x in runs]}}
                elif self._github["value"] is None:
                    limited = r["status"] in (403, 429)
                    return {"ok": False, "error": "GitHub's hourly limit for this network" if limited else
                            r["error"] or f"HTTP {r['status']}"}
            return self._github["value"]

    def pipeline(self):
        """views.pipeline() on the local block, worked out once (a block never changes)."""
        if not self.block:
            return {"ok": False, "error": "no block given: run with --block <meridian.sqlite> --run-id <run_id>"}
        with self.lock:
            if self._pipeline is None:
                from meridian import views as V
                from meridian.common import CONFIG, load_config
                try:
                    db = sqlite3.connect(Path(self.block).resolve().as_uri() + "?mode=ro", uri=True)
                    try:
                        info = BlockInfo(db, load_config(CONFIG), self.run_id)
                        self._pipeline = {"ok": True, "view": V.pipeline(info)}
                    finally:
                        db.close()
                except (sqlite3.Error, LookupError) as e:
                    return {"ok": False, "error": f"{type(e).__name__}: {e}"}
            return self._pipeline


def serve(console, port):
    routes = {"/ops/config": lambda q: console.config(), "/ops/score": lambda q: console.score(),
              "/ops/github": lambda q: console.github(), "/ops/pipeline": lambda q: console.pipeline(),
              "/ops/website": lambda q: console.website(q.get("path", [""])[0])}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            url = urlsplit(self.path)
            if url.path in ("/", "/index.html"):
                body, kind, code = PAGE.read_bytes(), "text/html; charset=utf-8", 200
            elif url.path == "/favicon.ico":   # browsers ask on their own; nothing to show
                body, kind, code = b"", "image/x-icon", 204
            elif url.path in routes:
                body = json.dumps(routes[url.path](parse_qs(url.query)), default=str).encode()
                kind, code = "application/json; charset=utf-8", 200
            else:
                body, kind, code = b"not found", "text/plain; charset=utf-8", 404
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)   # this machine only, never 0.0.0.0
    srv.daemon_threads = True
    return srv


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--port", type=int, default=8090)
    ap.add_argument("--block", type=Path, help="a block on this machine, for the pipeline by client and step")
    ap.add_argument("--run-id", help="the block's run_id (default: [services.views] run_id in deploy.toml)")
    ap.add_argument("--views-url", help="the website (default: Cloud Run's URL from deploy.toml)")
    ap.add_argument("--risk-url", help="the scoring service (default: Cloud Run's URL from deploy.toml)")
    a = ap.parse_args(argv)
    cfg = deploy_config.load(use_env=False)
    urls = service_urls(cfg)
    urls.update({k: v.rstrip("/") for k, v in (("views", a.views_url), ("risk", a.risk_url)) if v})
    if a.block and not a.block.is_file():
        raise SystemExit(f"--block {a.block}: no such file")
    console = Console(cfg, urls, a.block, a.run_id or cfg["services"]["views"]["run_id"])
    srv = serve(console, a.port)
    print(f"Meridian on-call console: http://127.0.0.1:{a.port}/  (website {urls.get('views', '?')}, "
          f"scoring {urls.get('risk', '?')}, block {a.block or 'none'})", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
