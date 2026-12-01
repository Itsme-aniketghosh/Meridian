"""traffic.py (S3): deploy.yml reads who serves what from Cloud Run's own description of the service.

    python -m unittest discover -s Model-Deployment/tests -p "test_traffic.py" -v
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

DEPLOY = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DEPLOY))
import traffic as T  # noqa: E402

URL = "https://meridian-risk-abc-ue.a.run.app"


def service(traffic, latest="meridian-risk-00002-new"):
    return {"status": {"url": URL, "latestReadyRevisionName": latest, "traffic": traffic}}


PLACEHOLDER = service([{"latestRevision": True, "percent": 100}], latest="meridian-risk-00001-old")
NO_TRAFFIC = service([
    {"revisionName": "meridian-risk-00001-old", "percent": 100},
    {"revisionName": "meridian-risk-00002-new", "tag": "c-85b4684ae336", "url": "https://c-85b4684ae336---" + URL[8:]},
])
MOVED = service([
    {"revisionName": "meridian-risk-00002-new", "percent": 100},
    {"revisionName": "meridian-risk-00002-new", "tag": "c-85b4684ae336", "url": "https://c-85b4684ae336---" + URL[8:]},
])


class Traffic(unittest.TestCase):
    def run_main(self, doc, *args):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            path = Path(d) / "service.json"
            path.write_text(json.dumps(doc))
            return T.main([args[0], str(path), *args[1:]])

    def test_the_tagged_revision_has_no_traffic(self):
        lines = self.run_main(NO_TRAFFIC, "tagged", "c-85b4684ae336")
        self.assertEqual(lines, ["name=meridian-risk-00002-new", "url=https://c-85b4684ae336---" + URL[8:],
                                 "percent=0"])

    def test_a_missing_tag_fails(self):
        with self.assertRaises(SystemExit) as e:
            self.run_main(NO_TRAFFIC, "tagged", "c-000000000000")
        self.assertIn("no traffic entry is tagged", str(e.exception))

    def test_latest_is_resolved_to_a_revision_name(self):
        lines = self.run_main(PLACEHOLDER, "serving", "--key", "previous")
        self.assertEqual(lines, ["previous=meridian-risk-00001-old 100%", "previous_revision=meridian-risk-00001-old"])

    def test_the_old_revision_still_serves_before_the_move(self):
        self.assertEqual(T.serving(NO_TRAFFIC["status"]), {"meridian-risk-00001-old": 100})

    def test_after_the_move_the_new_revision_serves_all_and_the_service_url_is_given(self):
        lines = self.run_main(MOVED, "serving", "--expect", "meridian-risk-00002-new")
        self.assertIn("serving=meridian-risk-00002-new 100%", lines)
        self.assertIn(f"url={URL}", lines)

    def test_a_move_that_didnt_happen_fails(self):
        with self.assertRaises(SystemExit) as e:
            self.run_main(NO_TRAFFIC, "serving", "--expect", "meridian-risk-00002-new")
        self.assertIn("should carry 100%", str(e.exception))

    def test_the_canary_split_is_checked_by_its_percent(self):
        canary = service([{"revisionName": "meridian-risk-00001-old", "percent": 90},
                          {"revisionName": "meridian-risk-00002-new", "percent": 10}])
        lines = self.run_main(canary, "serving", "--key", "split", "--expect", "meridian-risk-00002-new",
                              "--percent", "10")
        self.assertIn("split=meridian-risk-00001-old 90%, meridian-risk-00002-new 10%", lines)
        with self.assertRaises(SystemExit) as e:
            self.run_main(NO_TRAFFIC, "serving", "--expect", "meridian-risk-00002-new", "--percent", "10")
        self.assertIn("should carry 10%", str(e.exception))

    def test_a_split_is_described_largest_first(self):
        st = service([{"revisionName": "a", "percent": 10}, {"revisionName": "b", "percent": 90}])["status"]
        self.assertEqual(T.describe(T.serving(st)), "b 90%, a 10%")


if __name__ == "__main__":
    unittest.main()


class Urls(unittest.TestCase):
    """deploy.yml lets every URL of meridian-views call /score (MERIDIAN_CORS_ORIGINS on meridian-risk)."""

    def run_main(self, doc, *args):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            path = Path(d) / "service.json"
            path.write_text(json.dumps(doc))
            return T.main(["urls", str(path), *args])

    def test_both_urls_once_each_without_a_trailing_slash(self):
        listed = ["https://meridian-views-541739670966.us-east1.run.app", "https://meridian-views-abc-ue.a.run.app/"]
        doc = {"metadata": {"annotations": {"run.googleapis.com/urls": json.dumps(listed)}},
               "status": {"url": "https://meridian-views-abc-ue.a.run.app"}}
        self.assertEqual(self.run_main(doc, "--key", "cors_origins"),
                         ["cors_origins=https://meridian-views-541739670966.us-east1.run.app,"
                          "https://meridian-views-abc-ue.a.run.app"])

    def test_status_url_alone_is_enough(self):
        self.assertEqual(T.urls({"status": {"url": "https://v-abc-ue.a.run.app"}}), ["https://v-abc-ue.a.run.app"])

    def test_a_bad_annotation_falls_back_to_status_url(self):
        doc = {"metadata": {"annotations": {"run.googleapis.com/urls": "not json"}},
               "status": {"url": "https://v-abc-ue.a.run.app"}}
        self.assertEqual(T.urls(doc), ["https://v-abc-ue.a.run.app"])

    def test_no_url_fails(self):
        with self.assertRaises(SystemExit):
            self.run_main({"status": {}})


class DeployYmlCors(unittest.TestCase):
    """deploy.yml's revision deploy puts meridian-views' URLs in MERIDIAN_CORS_ORIGINS, the env serve/app.py reads."""
    text = (DEPLOY.parent / ".github" / "workflows" / "deploy.yml").read_text(encoding="utf-8")

    def test_the_revision_gets_the_websites_origins(self):
        step = self.text[self.text.index("- name: Deploy a revision with no traffic (main)"):
                         self.text.index("- name: Smoke test, the revision (main)")]
        self.assertIn("VIEWS: ${{ steps.cfg.outputs.views_service }}", step)
        self.assertIn('traffic.py urls "$RUNNER_TEMP/views.json" --key cors_origins', step)
        self.assertIn('"^|^MERIDIAN_CORS_ORIGINS=$origins"', step)   # the list has commas: | separates
        self.assertIn('--no-traffic --tag "$tag" "${cors[@]}"', step)
        self.assertIn("services.views.name", self.text)
        app = (DEPLOY / "serve" / "app.py").read_text(encoding="utf-8")
        self.assertIn('"MERIDIAN_CORS_ORIGINS"', app)
