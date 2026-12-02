"""The on-call console (ops/console.py): offline, every outside answer faked; the real block's pipeline only where a
block is (tests.test_views covers pipeline() itself on the fixture)."""
import json
import threading
import unittest
import urllib.request
from pathlib import Path

import deploy_config
from ops import console as C

CFG = deploy_config.load(use_env=False)
PAGE = Path(C.__file__).resolve().parent / "page.html"


def fake(answers):
    """get(url, ...) answering from {url prefix: (status, body, headers)}; calls are recorded."""
    calls = []

    def get(url, method="GET", body=None, headers=None, timeout=None):
        calls.append({"url": url, "method": method, "body": body, "headers": headers or {}})
        for prefix, (status, b, h) in answers.items():
            if url.startswith(prefix):
                return {"ok": 200 <= status < 300, "status": status, "ms": 7, "body": b, "headers": h, "error": None}
        return {"ok": False, "status": 0, "ms": 1, "body": None, "headers": {}, "error": "unreachable"}
    get.calls = calls
    return get


URLS = {"views": "https://views.example", "risk": "https://risk.example"}


class Urls(unittest.TestCase):
    def test_cloud_runs_fixed_urls_from_deploy_toml(self):
        u = C.service_urls(CFG)
        num, region = CFG["gcp"]["project_number"], CFG["gcp"]["region"]
        self.assertEqual(u["views"], f"https://{CFG['services']['views']['name']}-{num}.{region}.run.app")
        self.assertEqual(u["risk"], f"https://{CFG['services']['risk']['name']}-{num}.{region}.run.app")

    def test_no_project_number_no_urls(self):
        cfg = {**CFG, "gcp": {**CFG["gcp"], "project_number": None}}
        self.assertEqual(C.service_urls(cfg), {})


class Website(unittest.TestCase):
    def test_reads_only_the_listed_paths(self):
        get = fake({"https://views.example/api/home": (200, {"meta": {"run_id": "r"}}, {})})
        c = C.Console(CFG, URLS, get=get)
        self.assertEqual(c.website("/api/home?repo=a%2Fb")["body"], {"meta": {"run_id": "r"}})
        for bad in ("/api/export?repo=x", "/../secret", "https://elsewhere.example/api/home", "/"):
            with self.subTest(bad):
                self.assertEqual(c.website(bad)["status"], 400)
        self.assertEqual([x["url"] for x in get.calls], ["https://views.example/api/home?repo=a%2Fb"])


class Score(unittest.TestCase):
    def test_sends_the_websites_origin_and_reads_cors(self):
        ok = {"risk": 0.49, "model": {"version": "85b4684"}}
        get = fake({"https://risk.example/score": (200, ok, {"Access-Control-Allow-Origin": "https://views.example"})})
        r = C.Console(CFG, URLS, get=get).score()
        self.assertTrue(r["ok"] and r["cors"])
        call = get.calls[0]
        self.assertEqual((call["method"], call["headers"]["Origin"]), ("POST", "https://views.example"))
        self.assertEqual(call["body"]["sha"], CFG["smoke"]["sha"])

    def test_an_answer_without_cors_for_the_website_is_flagged(self):
        get = fake({"https://risk.example/score": (200, {"risk": 0.49}, {})})
        r = C.Console(CFG, URLS, get=get).score()
        self.assertTrue(r["ok"])
        self.assertFalse(r["cors"])


class GitHub(unittest.TestCase):
    RUN = {"path": ".github/workflows/ci.yml", "name": "ci", "status": "completed", "conclusion": "success",
           "created_at": "2026-12-02T06:01:00Z", "event": "push", "run_number": 9, "html_url": "https://github.com/x",
           "actor": {"login": "someone"}, "head_commit": {"author": {"email": "a@b.c", "name": "A Person"}}}

    def test_read_once_per_ttl_and_no_people_kept(self):
        get = fake({"https://api.github.com/": (200, {"workflow_runs": [self.RUN]}, {})})
        c = C.Console(CFG, URLS, get=get)
        first, second = c.github(), c.github()
        self.assertEqual(len(get.calls), 1)
        self.assertIs(first, second)
        self.assertTrue(get.calls[0]["url"].startswith(f"https://api.github.com/repos/{CFG['github']['repository']}/"))
        text = json.dumps(first)
        for leak in ("someone", "a@b.c", "A Person", "actor", "head_commit"):
            self.assertNotIn(leak, text)

    def test_the_rate_limit_says_so(self):
        r = C.Console(CFG, URLS, get=fake({"https://api.github.com/": (403, {"message": "rate limit"}, {})})).github()
        self.assertFalse(r["ok"])
        self.assertIn("hourly limit", r["error"])


class Pipeline(unittest.TestCase):
    def test_without_a_block_it_says_how_to_give_one(self):
        r = C.Console(CFG, URLS, get=fake({})).pipeline()
        self.assertFalse(r["ok"])
        self.assertIn("--block", r["error"])


class Server(unittest.TestCase):
    def test_this_machine_only_and_the_page(self):
        srv = C.serve(C.Console(CFG, URLS, get=fake({})), 0)
        self.assertEqual(srv.server_address[0], "127.0.0.1")
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        try:
            with urllib.request.urlopen(base + "/", timeout=10) as r:
                self.assertIn(b"Meridian on-call", r.read())
            with urllib.request.urlopen(base + "/ops/config", timeout=10) as r:
                cfg = json.load(r)
            self.assertEqual(cfg["smoke"]["sha"], CFG["smoke"]["sha"])
            self.assertEqual(cfg["slow_ms"], CFG["canary"]["max_p95_ms"])
            with self.assertRaises(urllib.error.HTTPError):
                urllib.request.urlopen(base + "/ops/elsewhere", timeout=10)
        finally:
            srv.shutdown()
            srv.server_close()


class Page(unittest.TestCase):
    def test_reads_only_the_console(self):
        html = PAGE.read_text(encoding="utf-8")
        for path in ("/ops/config", "/ops/website", "/ops/score", "/ops/github", "/ops/pipeline"):
            self.assertIn(path, html)
        self.assertNotIn("api.github.com", html)   # the server reads GitHub, once per TTL, not every browser


if __name__ == "__main__":
    unittest.main()
