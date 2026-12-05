"""Retire an API, from an issue to meridian.toml (meridian/retire_request.py, .github/workflows/retire.yml)."""
import io
import json
import os
import tempfile
import tomllib
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from meridian import retire_request as R

CONFIG = Path(__file__).resolve().parents[1] / "meridian.toml"
PLAN = CONFIG.parent / "retirements.toml"
WORKFLOW = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "retire.yml"


def body(**req):
    req = {"repo": "wagtail/wagtail", "name": "patterns", "module": "django.conf.urls", **req}
    return f"Please track this API.\n\n<!-- meridian-retire {json.dumps(req)} -->\n"


class Parse(unittest.TestCase):
    def test_the_request(self):
        got = R.parse(body(replacement="django.urls.path", due="2027-03-01"))
        self.assertEqual(got, {"repo": "wagtail/wagtail", "name": "patterns", "module": "django.conf.urls",
                               "replacement": "django.urls.path", "due": "2027-03-01"})

    def test_every_field_is_checked(self):
        for bad in ({"name": "bad name"}, {"name": 'x" }]\n[evil]'}, {"module": "django..urls"},
                    {"repo": "not a repo"}, {"replacement": "a b"}, {"due": "soon"},
                    {"due": "2027-02-30"}, {"due": "2027-13-01"}):
            with self.subTest(bad=bad), self.assertRaises(R.Refused):
                R.parse(body(**bad))

    def test_no_request(self):
        for text in ("", "just words", "<!-- meridian-retire {not json} -->", "<!-- meridian-retire [1] -->"):
            with self.subTest(text=text), self.assertRaises(R.Refused):
                R.parse(text)


class Add(unittest.TestCase):
    text = CONFIG.read_text(encoding="utf-8")

    def added(self, **req):
        new, ds = R.add(self.text, R.parse(body(**req)))
        return new, ds, tomllib.loads(new)

    def test_one_line_symbols(self):   # [datasets.django_packages] symbols = [{ ... }]
        new, ds, cfg = self.added()
        self.assertEqual(ds, "django_packages")
        self.assertEqual(cfg["datasets"][ds]["symbols"][-1], {"name": "patterns", "module": "django.conf.urls"})
        self.assertEqual(len(new.splitlines()), len(self.text.splitlines()))   # the same line, grown

    def test_one_entry_a_line(self):   # [datasets.django]: a new line before the closing ]
        new, ds, cfg = self.added(repo="django/django", name="force_text", module="django.utils.encoding")
        self.assertEqual(ds, "django")
        self.assertEqual(cfg["datasets"][ds]["symbols"][-1], {"name": "force_text", "module": "django.utils.encoding"})
        self.assertEqual(len(new.splitlines()), len(self.text.splitlines()) + 1)
        self.assertIn('  { name = "force_text", module = "django.utils.encoding" },\n', new)

    def test_nothing_else_changes(self):
        new, ds, cfg = self.added()
        before = tomllib.loads(self.text)
        cfg["datasets"][ds]["symbols"].pop()
        self.assertEqual(cfg, before)
        self.assertEqual([ln for ln in new.splitlines() if ln.startswith("#")],
                         [ln for ln in self.text.splitlines() if ln.startswith("#")])   # comments stay

    def test_refused(self):
        for req, why in (({"name": "url"}, "already tracked"), ({"repo": "apache/spark"}, "isn't set up"),
                         ({"repo": "someone/else"}, "doesn't collect"),
                         ({"name": "url", "module": "django.conf.url"}, "already tracks url from django.conf.urls")):
            with self.subTest(req=req), self.assertRaisesRegex(R.Refused, why):
                self.added(**req)


class Main(unittest.TestCase):
    def run_on(self, issue_body, with_plan=False):
        with tempfile.TemporaryDirectory() as d:
            cfg = Path(d) / "meridian.toml"
            cfg.write_text(CONFIG.read_text(encoding="utf-8"), encoding="utf-8")
            plan = Path(d) / "retirements.toml"
            plan.write_text(PLAN.read_text(encoding="utf-8"), encoding="utf-8")
            out = Path(d) / "out"
            env = {"ISSUE_BODY": issue_body, "ISSUE": "42", "GITHUB_OUTPUT": str(out), "RUNNER_TEMP": d}
            with mock.patch.dict(os.environ, env), redirect_stdout(io.StringIO()):
                self.assertEqual(R.main(["--config", str(cfg)]), 0)
            got = dict(ln.split("=", 1) for ln in out.read_text().splitlines())
            pr = Path(got["body"]).read_text() if "body" in got else None
            out = got, cfg.read_text(encoding="utf-8"), pr
            return out + (plan.read_text(encoding="utf-8"),) if with_plan else out

    def test_a_request_becomes_a_change(self):
        got, text, pr = self.run_on(body(due="2027-03-01"))
        self.assertEqual((got["dataset"], got["title"]),
                         ("django_packages", "Retire django.conf.urls.patterns in wagtail/wagtail"))
        self.assertIn('{ name = "patterns", module = "django.conf.urls" }', text)
        self.assertIn("Closes #42", pr)
        self.assertIn("Removal date: 2027-03-01", pr)

    def test_a_date_goes_to_the_plan_not_meridian_toml(self):
        got, text, pr, plan = self.run_on(body(replacement="django.urls.path", due="2027-03-01"), with_plan=True)
        want = {"repo": "wagtail/wagtail", "module": "django.conf.urls", "name": "patterns",
                "replacement": "django.urls.path", "due": "2027-03-01"}
        self.assertEqual(tomllib.loads(plan)["api"], [want])
        self.assertNotIn("2027", text)
        self.assertIn("retirements.toml", pr)

    def test_a_tracked_api_can_get_or_change_its_date(self):
        got, text, pr, plan = self.run_on(body(name="url", due="2027-03-01"), with_plan=True)
        self.assertEqual(got["title"], "Plan the retirement of django.conf.urls.url in wagtail/wagtail")
        self.assertEqual(text, CONFIG.read_text(encoding="utf-8"))   # meridian.toml untouched
        self.assertEqual(tomllib.loads(plan)["api"][-1]["due"], "2027-03-01")
        self.assertIn("after its next deploy", pr)

    def test_a_new_date_replaces_the_old_one(self):
        old = R.plan("# head\n", {"repo": "a/b", "module": "m", "name": "n", "replacement": "", "due": "2027-01-01"})
        old = R.plan(old, {"repo": "c/d", "module": "m", "name": "n", "replacement": "", "due": "2027-02-01"})
        new = R.plan(old, {"repo": "a/b", "module": "m", "name": "n", "replacement": "m.x", "due": "2027-05-01"})
        self.assertTrue(new.startswith("# head\n"))
        self.assertEqual([(e["repo"], e["due"]) for e in tomllib.loads(new)["api"]],
                         [("c/d", "2027-02-01"), ("a/b", "2027-05-01")])

    def test_setting_one_field_keeps_the_other(self):
        req = {"repo": "a/b", "module": "m", "name": "n"}
        old = R.plan("", {**req, "replacement": "m.x", "due": ""})
        new = R.plan(old, {**req, "replacement": "", "due": "2027-05-01"})
        self.assertEqual(tomllib.loads(new)["api"], [{**req, "replacement": "m.x", "due": "2027-05-01"}])
        new = R.plan(new, {**req, "replacement": "m.y", "due": ""})
        self.assertEqual(tomllib.loads(new)["api"], [{**req, "replacement": "m.y", "due": "2027-05-01"}])

    def test_an_unexpected_failure_is_said_on_the_issue(self):
        with mock.patch.object(R, "add", side_effect=KeyError("x")):
            got, text, pr = self.run_on(body())
        self.assertIn("Ask the platform team", got["refused"])
        self.assertEqual(text, CONFIG.read_text(encoding="utf-8"))
        self.assertIsNone(pr)

    def test_a_refusal_changes_nothing(self):
        got, text, pr = self.run_on(body(name="url"))
        self.assertIn("already tracked", got["refused"])
        self.assertEqual(text, CONFIG.read_text(encoding="utf-8"))
        self.assertIsNone(pr)


class Workflow(unittest.TestCase):
    """retire.yml: only the repository's own people, and no ${{ }} inside a command (the issue's text goes by env)."""
    text = WORKFLOW.read_text(encoding="utf-8")

    def commands(self):
        """Every run: line and the lines of its block."""
        out, lines = [], self.text.splitlines()
        for i, ln in enumerate(lines):
            if ln.strip().startswith("run:"):
                out.append(ln)
                indent = len(ln) - len(ln.lstrip())
                for x in lines[i + 1:]:
                    if x.strip() and len(x) - len(x.lstrip()) <= indent:
                        break
                    out.append(x)
        return out

    def test_only_the_repositorys_people(self):
        gate = "contains(fromJSON('[\"OWNER\",\"MEMBER\",\"COLLABORATOR\"]'), github.event.issue.author_association)"
        self.assertIn(gate, self.text)

    def test_no_expression_inside_a_command(self):
        cmds = self.commands()
        self.assertTrue(any("retire_request" in c for c in cmds))
        self.assertEqual([c for c in cmds if "${{" in c], [])
        self.assertIn("ISSUE_BODY: ${{ github.event.issue.body }}", self.text)

    def test_it_runs_this_script_from_main(self):
        self.assertIn("ref: main", self.text)


if __name__ == "__main__":
    unittest.main()
