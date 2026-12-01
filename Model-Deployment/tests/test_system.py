"""The system panel's data (views/system.py, GET /api/system): offline, every GCP answer faked."""
import json
import unittest
from unittest import mock

import deploy_config
from views import system as S

CFG = deploy_config.load(use_env=False)
RUN = (f"https://run.googleapis.com/v2/projects/{CFG['gcp']['project']}/locations/{CFG['gcp']['region']}"
       f"/services/{CFG['services']['risk']['name']}")
GCS = f"https://storage.googleapis.com/storage/v1/b/{CFG['buckets']['monitor']}/o"
URI = "https://meridian-risk-x.a.run.app"

SERVICE = {  # Cloud Run v2's service, as it answers: it names who made and last changed it
    "name": "projects/p/locations/r/services/meridian-risk", "uri": URI,
    "creator": "someone@example.com", "lastModifier": "deployer@example.com",
    "latestReadyRevision": "projects/p/locations/r/services/meridian-risk/revisions/meridian-risk-00010-new",
    "trafficStatuses": [
        {"type": "TRAFFIC_TARGET_ALLOCATION_TYPE_REVISION", "revision": "meridian-risk-00009-rog", "percent": 100,
         "tag": "c-85b4684aaaaa"},
        {"type": "TRAFFIC_TARGET_ALLOCATION_TYPE_REVISION", "revision": "meridian-risk-00008-bad", "tag": "p-slow"},
    ]}
REVISIONS = {"revisions": [
    {"name": "projects/p/locations/r/services/meridian-risk/revisions/meridian-risk-00008-bad",
     "createTime": "2026-11-28T21:40:00Z", "creator": "someone@example.com"},
    {"name": "projects/p/locations/r/services/meridian-risk/revisions/meridian-risk-00009-rog",
     "createTime": "2026-11-28T21:52:00Z"},
    {"name": "projects/p/locations/r/services/meridian-risk/revisions/meridian-risk-00007-old",
     "createTime": "2026-11-20T10:00:00Z"},
]}
D2 = {"run_id": "2191749fabcdef01", "at": "2026-11-28T03:06:00Z", "retrain": True, "simulated": False, "n_new": 454,
      "why": "drift: PSI 0.3472 >= 0.25 on la", "unknown_field": "never shown",
      "drift": {"flag": True, "why": "PSI 0.3472 >= 0.25 on la", "psi": {"la": 0.3472, "nf": 0.0861, "exp": 0.76},
                "window": {"current_from": "a", "current_to": "b", "reference": "2024", "days": 30}},
      "decay": {"flag": False, "why": "ok", "window": "2025H1", "pr_auc": 0.21, "lines_x_files": 0.18,
                "positives": 103, "paired": [0.1, 0.2]},
      "thresholds": {"drift": {"top_features": ["la", "nf", "prior_bug_fixes", "nd", "ld"]}}}
LISTING = {"items": [{"name": "reports/old.json", "updated": "2026-11-26T00:00:00Z"},
                     {"name": "reports/2191749fabcdef01.json", "updated": "2026-11-28T03:06:00Z"},
                     {"name": "reports/notes.txt", "updated": "2026-11-29T00:00:00Z"}]}


def fake(answers):
    def get(url, auth=True):
        for prefix, value in answers.items():
            if url.startswith(prefix):
                if isinstance(value, Exception):
                    raise value
                return value
        raise AssertionError(f"unexpected call {url}")
    return get


def answers(**over):
    a = {RUN + "/revisions": REVISIONS, RUN: SERVICE, URI + "/health": {"ok": True, "model": {"version": "85b4684",
                                                                                              "md5": "2a0c"}},
         GCS + "?prefix=reports/": LISTING, GCS + "/reports%2F": D2}
    a.update(over)
    return a


class Build(unittest.TestCase):
    def test_the_panel(self):
        out = S.build(CFG, get=fake(answers()))
        self.assertEqual(out["errors"], {})
        self.assertEqual(out["model"], {"version": "85b4684", "md5": "2a0c"})
        self.assertEqual([d["revision"] for d in out["deploys"]],
                         ["meridian-risk-00009-rog", "meridian-risk-00008-bad", "meridian-risk-00007-old"])
        champ, planted, old = out["deploys"]
        self.assertEqual((champ["kind"], champ["traffic_percent"]), ("champion", 100))
        self.assertEqual((planted["kind"], planted["traffic_percent"]), ("planted test", 0))
        self.assertEqual((old["kind"], old["tags"]), (None, []))
        self.assertEqual(len(out["reports"]), 2)   # the .txt isn't a report
        r = out["reports"][0]
        self.assertEqual((r["retrain"], r["why"], r["n_new"]), (True, "drift: PSI 0.3472 >= 0.25 on la", 454))
        self.assertEqual(r["drift"]["psi_top"], {"la": 0.3472, "nf": 0.0861})   # top-5 only, as known
        self.assertEqual(r["decay"]["window"], "2025H1")
        self.assertEqual(out["links"]["risk"], URI)

    def test_no_email_or_unlisted_field_gets_through(self):
        text = json.dumps(S.build(CFG, get=fake(answers())))
        self.assertNotIn("@", text)
        for leak in ("creator", "lastModifier", "unknown_field", "paired"):
            self.assertNotIn(leak, text)

    def test_one_source_down_leaves_the_rest(self):
        out = S.build(CFG, get=fake(answers(**{RUN: PermissionError("403 run.services.get")})))
        self.assertIn("403", out["errors"]["deploys"])
        self.assertNotIn("deploys", out)
        self.assertEqual(len(out["reports"]), 2)
        out = S.build(CFG, get=fake(answers(**{GCS + "?prefix=reports/": OSError("bucket gone")})))
        self.assertIn("bucket gone", out["errors"]["reports"])
        self.assertEqual(out["model"]["version"], "85b4684")


class Kept(unittest.TestCase):
    def test_answers_are_kept_for_the_ttl(self):
        calls = []
        with mock.patch.object(S, "build", side_effect=lambda cfg: calls.append(1) or {"n": len(calls)}), \
                mock.patch.object(S, "_kept", {"at": 0.0, "value": None}), \
                mock.patch.object(S.time, "monotonic", side_effect=[1000.0, 1010.0, 1100.0, 1100.0]):
            self.assertEqual(S.system(), {"n": 1})
            self.assertEqual(S.system(), {"n": 1})   # 10 s later: kept
            self.assertEqual(S.system(), {"n": 2})   # 100 s later: read again
        self.assertEqual(len(calls), 2)

    def test_routes(self):
        self.assertIs(S.ROUTES["/api/system"], S.system)


if __name__ == "__main__":
    unittest.main()
