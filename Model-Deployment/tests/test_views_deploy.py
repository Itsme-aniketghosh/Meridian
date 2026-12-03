"""views.yml (the website's deploy) and views_smoke.py: meridian-views gets traffic only after /api/home shows the
block deploy.toml names and / is the site, with rollback and Slack as deploy.yml has them. Standard library and
PyYAML only, so views.yml runs it before the build.

    python -m unittest discover -s Model-Deployment/tests -p "test_views_deploy.py" -v
"""
import importlib.util
import io
import sys
import tomllib
import unittest
import urllib.error
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

try:
    import yaml
except ModuleNotFoundError:
    yaml = None

DEPLOY = Path(__file__).resolve().parents[1]
REPO = DEPLOY.parent
sys.path.insert(0, str(DEPLOY))
import notify as N  # noqa: E402
import views_smoke as V  # noqa: E402
import views_warm as W  # noqa: E402

VIEWS_YML = REPO / ".github" / "workflows" / "views.yml"
RUN_ID = "c5118b019d642a9b"
HOME = {"meta": {"run_id": RUN_ID, "data": "real", "note": ""}, "sections": [{"title": "Retirements"}]}
SITE = '<!doctype html><html lang="en"><head><title>Meridian</title></head><body><div id="root"></div></body></html>'


def fake(home=(200, HOME), site=(200, SITE), fail_first=0):
    """(caller, pager) answering /api/home and / like views.py; the first fail_first calls are refused."""
    n = {"calls": 0}

    def caller(url, path, body=None, timeout=60):
        n["calls"] += 1
        if n["calls"] <= fail_first:
            raise urllib.error.URLError("connection refused")
        return home[0], home[1], 0.2

    def pager(url, path, timeout):
        return site[0], site[1], 0.01
    return caller, pager


def run(args, caller, pager):
    with redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()) as err:
        code = V.main(args, caller=caller, pager=pager, sleep=lambda s: None)
    return code, out.getvalue() + err.getvalue()


class Smoke(unittest.TestCase):
    def test_the_real_block_and_the_site_pass(self):
        code, text = run(["--url", "u", "--run-id", RUN_ID, "--data", "real"], *fake())
        self.assertEqual(code, 0, text)
        self.assertIn(f"block {RUN_ID}", text)

    def test_another_block_fails(self):
        code, text = run(["--url", "u", "--run-id", "0000000000000000"], *fake())
        self.assertEqual(code, 1)
        self.assertIn(f"shows block {RUN_ID}, deploy.toml says 0000000000000000", text)

    def test_the_fixture_where_the_real_block_was_expected_fails(self):
        home = {**HOME, "meta": {**HOME["meta"], "data": "fixture"}}
        code, text = run(["--url", "u", "--data", "real"], *fake(home=(200, home)))
        self.assertEqual(code, 1)
        self.assertIn("expected 'real'", text)

    def test_no_run_id_no_sections_or_an_error_fails(self):
        for home, want in (((200, {"meta": {}, "sections": [1]}), "no run_id"),
                           ((200, {"meta": {"run_id": RUN_ID}, "sections": []}), "no sections"),
                           ((500, {"error": "boom"}), "answered 500")):
            code, text = run(["--url", "u", "--tries", "1"], *fake(home=home))
            self.assertEqual(code, 1, want)
            self.assertIn(want, text)

    def test_a_missing_site_fails(self):
        code, text = run(["--url", "u"], *fake(site=(404, "not found")))
        self.assertEqual(code, 1)
        self.assertIn("without the website's index.html", text)

    def test_an_email_in_either_answer_fails(self):
        home = {**HOME, "sections": [{"owner": "someone@example.com"}]}
        code, text = run(["--url", "u"], *fake(home=(200, home)))
        self.assertEqual(code, 1)
        self.assertIn("looks like an email", text)
        code, text = run(["--url", "u"], *fake(site=(200, SITE.replace("Meridian", "a@b.org"))))
        self.assertEqual(code, 1)

    def test_it_waits_while_the_block_is_copied(self):
        code, text = run(["--url", "u", "--tries", "5"], *fake(fail_first=3))
        self.assertEqual(code, 0, text)
        code, text = run(["--url", "u", "--tries", "3"], *fake(fail_first=3))
        self.assertEqual(code, 1)
        self.assertIn("no answer after 3 tries", text)


class Slack(unittest.TestCase):
    def message(self, kind, *extra):
        a = type("A", (), {"what": "site", "version": "a" * 40, "md5": "", "pr_auc": "", "revision": "r2",
                           "url": "https://v", "serving": "r1", "why": "", "health": "", "step": "", "percent": "",
                           "run_url": "RUN"})()
        return N.message(kind, a)

    def test_the_website_says_so(self):
        subject, lines = self.message("deployed")
        self.assertEqual(subject, "Meridian: new website deployed")
        self.assertTrue(lines[0].startswith("site aaaaaaaaaaaa"), lines)
        subject, _ = self.message("stopped")
        self.assertEqual(subject, "Meridian (website): deploy stopped, no traffic moved")

    def test_the_risk_models_messages_are_unchanged(self):
        a = type("A", (), {"what": "model", "version": "a" * 40, "md5": "m", "pr_auc": "", "revision": "r2",
                           "url": "u", "serving": "", "why": "", "health": "", "step": "", "percent": "",
                           "run_url": "RUN"})()
        self.assertEqual(N.message("deployed", a)[0], "Meridian: new model deployed")


@unittest.skipUnless(yaml, "needs PyYAML")
class Workflow(unittest.TestCase):
    def setUp(self):
        self.text = VIEWS_YML.read_text(encoding="utf-8")
        doc = yaml.safe_load(self.text)
        self.on = doc.get("on", doc.get(True))
        self.job = doc["jobs"]["views"]
        self.steps = {s.get("id") or s.get("name"): s for s in self.job["steps"]}
        self.order = [s.get("id") or s.get("name") for s in self.job["steps"]]

    def test_a_pr_dry_run_and_by_hand_only(self):
        self.assertEqual(set(self.on), {"pull_request", "workflow_dispatch"})
        self.assertIn("Data-Pipeline/site/**", self.on["pull_request"]["paths"])

    def test_the_order_traffic_only_after_the_revisions_smoke_test(self):
        want = ["build", "smoke_local", "push", "revision", "smoke", "traffic", "smoke_live", "rollback", "slack"]
        self.assertEqual([s for s in self.order if s in want], want)

    def test_main_only_steps(self):
        for sid in ("push", "revision", "smoke"):
            self.assertIn("env.ON_MAIN == 'true'", self.steps[sid]["if"], sid)
        self.assertIn("env.MOVE_TRAFFIC == 'true'", self.steps["traffic"]["if"])

    def test_the_runner_uses_the_fixture_and_the_revision_the_real_block(self):
        self.assertIn("--fixture", self.steps["smoke_local"]["run"])
        self.assertIn("--data fixture", self.steps["smoke_local"]["run"])
        for sid in ("smoke", "smoke_live"):
            self.assertIn('--run-id "${{ steps.cfg.outputs.run_id }}"', self.steps[sid]["run"], sid)

    def test_the_revision_gets_no_traffic_and_deploy_tomls_block(self):
        run = self.steps["revision"]["run"]
        self.assertIn("--no-traffic", run)
        self.assertIn("MERIDIAN_RUN_ID=$RUN_ID,MERIDIAN_BLOCK_URI=$BLOCK_URI", run)
        cfg = self.steps["cfg"]["run"]
        self.assertIn("services.views.run_id", cfg)
        self.assertIn("gs://$(get buckets.block)/$(get services.views.block_object)", cfg)

    def test_rollback_after_a_failed_move_and_slack_on_main_only(self):
        cond = self.steps["rollback"]["if"]
        self.assertIn("steps.traffic.outputs.moved == 'true'", cond)
        self.assertIn("steps.smoke_live.outcome == 'failure'", cond)
        slack = self.steps["slack"]
        self.assertIn("env.ON_MAIN == 'true'", slack["if"])
        self.assertTrue(slack["continue-on-error"])
        self.assertIn("--what site", slack["run"])
        rest = self.text.replace(self.text[self.text.index("- name: Slack"):self.text.index("- name: Summary")], "")
        self.assertNotIn("secrets.MERIDIAN_SLACK_WEBHOOK", rest)   # no other step sees the webhook

    def test_deploy_toml_names_a_block_the_block_bucket_holds(self):
        with open(DEPLOY / "deploy.toml", "rb") as f:
            views = tomllib.load(f)["services"]["views"]
        self.assertEqual(views["block_object"], f"blocks/{views['run_id']}/meridian.sqlite")

    def test_the_site_is_built_with_the_risk_services_url(self):
        # Score it calls meridian-risk from the browser: without the URL the site calls /risk, a dev-server proxy
        risk = self.steps["risk"]
        self.assertIn("env.ON_MAIN == 'true'", risk["if"])
        self.assertIn("services.risk.name", self.steps["cfg"]["run"])
        self.assertIn("exit 1", risk["run"])
        self.assertLess(self.order.index("risk"), self.order.index("build"))
        self.assertIn('--build-arg "VITE_RISK_URL=$RISK_URL"', self.steps["build"]["run"])
        self.assertEqual(self.steps["build"]["env"]["RISK_URL"], "${{ steps.risk.outputs.url }}")
        dockerfile = (DEPLOY / "views" / "Dockerfile").read_text(encoding="utf-8")
        self.assertLess(dockerfile.index("ARG VITE_RISK_URL"), dockerfile.index("RUN npm run build"))
        lib = (REPO / "Data-Pipeline" / "site" / "src" / "lib.js").read_text(encoding="utf-8")
        self.assertIn("import.meta.env.VITE_RISK_URL", lib)


class StartAgrees(unittest.TestCase):
    def test_start_py_reads_the_two_settings_views_yml_sets(self):
        spec = importlib.util.spec_from_file_location("views_start", DEPLOY / "views" / "start.py")
        text = Path(spec.origin).read_text(encoding="utf-8")
        for name in ("MERIDIAN_BLOCK_URI", "MERIDIAN_RUN_ID"):
            self.assertIn(name, text)


class Warm(unittest.TestCase):
    """views_warm.py opens every page the website asks for, spelled as it asks, and never fails a deploy."""
    HOME = '{"links": [["acme/shop", "/home?repo=acme%2Fshop"], ["acme/web", "/home?repo=acme%2Fweb"]]}'

    def test_every_overview_the_lists_and_the_first_repositorys_exports(self):
        self.assertEqual(W.paths(self.HOME), [
            "/api/home?repo=acme%2Fshop", "/api/home?repo=acme%2Fweb", "/api/staff", "/api/tickets", "/api/push",
            "/api/scopes", "/api/export?repo=acme%2Fshop&agent=claude", "/api/export?repo=acme%2Fshop&agent=codex"])
        self.assertEqual(W.paths('{"links": []}')[-1], "/api/export?agent=codex")

    def test_a_failed_page_is_a_warning_not_a_failure(self):
        seen = []

        def pager(url, path, timeout):
            seen.append(path)
            if path == "/api/push":
                raise TimeoutError("timed out")
            return (200, self.HOME, 0.1) if path == "/api/home" else (500 if path == "/api/staff" else 200, "", 0.1)
        with redirect_stdout(io.StringIO()):
            problems = W.warm("http://x", pager)
        self.assertEqual(problems, ["/api/staff answered 500", "/api/push: timed out"])
        self.assertEqual(len(seen), 9)


if __name__ == "__main__":
    unittest.main()
