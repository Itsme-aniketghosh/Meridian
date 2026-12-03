"""The system panel's data (views/system.py, GET /api/system): offline, every GCP answer faked."""
import io
import json
import unittest
from datetime import datetime
from contextlib import redirect_stderr
from unittest import mock

import deploy_config
from views import system as S

CFG = deploy_config.load(use_env=False)
RUN = (f"https://run.googleapis.com/v2/projects/{CFG['gcp']['project']}/locations/{CFG['gcp']['region']}"
       f"/services/{CFG['services']['risk']['name']}")
GCS = f"https://storage.googleapis.com/storage/v1/b/{CFG['buckets']['monitor']}/o"
URI = "https://meridian-risk-x.a.run.app"
JOB = S.job_url(CFG)
DONE = {"latestCreatedExecution": {"name": "e1", "createTime": "2026-12-03T03:00:05Z",
                                   "completionTime": "2026-12-03T03:06:20Z",
                                   "completionStatus": "EXECUTION_SUCCEEDED"}}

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
         GCS + "?prefix=reports/": LISTING, GCS + "/reports%2F": D2, JOB: DONE}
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

    def build_logged(self, over):
        err = io.StringIO()
        with redirect_stderr(err):
            out = S.build(CFG, get=fake(answers(**over)))
        return out, err.getvalue()

    def test_one_source_down_leaves_the_rest(self):
        out, log = self.build_logged({RUN: PermissionError("403 run.services.get")})
        self.assertEqual(out["errors"], {"deploys": "unavailable", "model": "unavailable"})   # no URL, no /health
        self.assertNotIn("deploys", out)
        self.assertEqual(len(out["reports"]), 2)
        self.assertIn("403", log)   # the why is in the log, not on the public page
        out, log = self.build_logged({GCS + "?prefix=reports/": OSError("bucket gone")})
        self.assertEqual(out["errors"], {"reports": "unavailable"})
        self.assertIn("bucket gone", log)
        self.assertEqual(out["model"]["version"], "85b4684")

    def test_a_slow_health_hides_only_the_model(self):
        out, log = self.build_logged({URI + "/health": TimeoutError("timed out")})
        self.assertEqual(out["errors"], {"model": "unavailable"})
        self.assertNotIn("model", out)
        self.assertEqual(len(out["deploys"]), 3)
        self.assertEqual(json.loads(log.splitlines()[0])["section"], "model")

    def test_no_error_detail_reaches_the_page(self):
        out, _ = self.build_logged({RUN: PermissionError(f"403 on {RUN}"), GCS + "?prefix=reports/": OSError(GCS)})
        text = json.dumps(out)
        self.assertNotIn(CFG["buckets"]["monitor"], text)
        self.assertNotIn("403", text)


class Token(unittest.TestCase):
    def test_the_token_is_kept_until_a_minute_before_it_expires(self):
        reply = mock.MagicMock()
        reply.__enter__.return_value = io.BytesIO(b'{"access_token": "t1", "expires_in": 3599}')
        now = [1000.0]
        with mock.patch.object(S, "_token", {"value": None, "until": 0.0}), \
                mock.patch.object(S.urllib.request, "urlopen", return_value=reply) as opened:
            self.assertEqual(S.token(clock=lambda: now[0]), "t1")
            now[0] += 3000
            self.assertEqual(S.token(clock=lambda: now[0]), "t1")
            self.assertEqual(opened.call_count, 1)
            now[0] += 600   # past expires_in - 60
            reply.__enter__.return_value = io.BytesIO(b'{"access_token": "t2", "expires_in": 3599}')
            self.assertEqual(S.token(clock=lambda: now[0]), "t2")
            self.assertEqual(opened.call_count, 2)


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
        self.assertIs(S.ROUTES["POST /api/update"], S.update)
        self.assertIs(S.ROUTES["POST /api/retire"], S.retire)
        self.assertIs(S.ROUTES["/api/requests"], S.requests_list)


class Update(unittest.TestCase):
    """POST /api/update, the website's Run now: one run at a time, none within the cooldown."""
    def run_at(self, job, now):
        posts = []
        with redirect_stderr(io.StringIO()):
            out = S.update(CFG, get=fake({JOB: job}), post=lambda url, body=None: posts.append(url),
                           now=datetime.fromisoformat(now))
        return out, posts

    def test_the_panel_shows_the_last_run(self):
        self.assertEqual(S.build(CFG, get=fake(answers()))["refresh"],
                         {"started": "2026-12-03T03:00:05Z", "ended": "2026-12-03T03:06:20Z", "running": False,
                          "outcome": "succeeded"})

    def test_starts_when_the_last_run_is_old(self):
        out, posts = self.run_at(DONE, "2026-12-03T05:00:00+00:00")
        self.assertEqual((out, posts), ({"started": True}, [JOB + ":run"]))

    def test_never_while_one_runs(self):
        running = {"latestCreatedExecution": {"createTime": "2026-12-01T03:00:00Z"}}
        out, posts = self.run_at(running, "2026-12-03T05:00:00+00:00")
        self.assertEqual((out["started"], posts), (False, []))
        self.assertIn("already running", out["why"])

    def test_never_within_the_cooldown(self):
        out, posts = self.run_at(DONE, "2026-12-03T03:20:00+00:00")
        self.assertEqual((out["started"], posts), (False, []))
        self.assertIn("19 min ago", out["why"])

    def test_a_failure_says_so_without_detail(self):
        out, posts = self.run_at(RuntimeError("403 https://run.googleapis.com/secret"), "2026-12-03T05:00:00+00:00")
        self.assertEqual(out["started"], False)
        self.assertNotIn("googleapis", out["why"])


class Retire(unittest.TestCase):
    """POST /api/retire and GET /api/requests: the website's "Retire an API"."""
    OK = {"repo": "apache/spark", "name": "parquetFile", "module": "pyspark.sql.context", "due": "2027-03-01"}

    def save(self, body, have=()):
        put = []
        listing = {"items": [{"name": f"requests/retire/{k}.json"} for k in range(len(have))]}
        rows = iter(have)
        get = fake({GCS + "?prefix=requests/": listing, GCS + "/requests%2F": None})
        get_rows = (lambda url, auth=True: next(rows) if "alt=media" in url else get(url))
        with redirect_stderr(io.StringIO()):
            out = S.retire(body, CFG, get=get_rows, put=lambda b, n, v: put.append((b, n, v)),
                           now=datetime.fromisoformat("2026-12-03T05:00:00+00:00"))
        return out, put

    def test_a_good_request_is_saved_with_no_person(self):
        out, put = self.save({**self.OK, "who": "someone@example.com"})
        self.assertTrue(out["saved"])
        (bucket, name, row), = put
        self.assertEqual(bucket, CFG["buckets"]["monitor"])
        self.assertRegex(name, r"^requests/retire/[0-9a-f]{16}\.json$")
        self.assertEqual(row, {**self.OK, "replacement": "", "asked": "2026-12-03T05:00:00Z"})

    def test_bad_fields_are_refused_with_a_reason(self):
        for bad in ({"repo": "x"}, {**self.OK, "name": "a b"}, {**self.OK, "module": "a..b"},
                    {**self.OK, "replacement": "<script>"}, {**self.OK, "due": "soon"}, "not an object"):
            out, put = self.save(bad)
            self.assertEqual((out["saved"], put), (False, []), bad)
            self.assertTrue(out["why"])

    def test_the_same_api_twice_is_refused(self):
        out, put = self.save(self.OK, have=[{**self.OK, "asked": "2026-12-01T00:00:00Z"}])
        self.assertEqual((out["saved"], put), (False, []))
        self.assertIn("already requested", out["why"])

    def test_a_storage_failure_says_nothing_internal(self):
        with redirect_stderr(io.StringIO()):
            out = S.retire(self.OK, CFG, get=fake({GCS: RuntimeError("403 secret-bucket")}), put=None)
        self.assertEqual(out["saved"], False)
        self.assertNotIn("secret", out["why"])

    def test_the_list_keeps_only_request_fields_newest_first(self):
        rows = iter([{**self.OK, "asked": "2026-12-01T00:00:00Z", "who": "x"},
                     {**self.OK, "name": "b", "asked": "2026-12-02T00:00:00Z"}])
        listing = {"items": [{"name": "requests/retire/1.json"}, {"name": "requests/retire/2.json"}]}
        get = (lambda url, auth=True: listing if "prefix=" in url else next(rows))
        got = S.read_requests(CFG, get)
        self.assertEqual([r["name"] for r in got], ["b", "parquetFile"])
        self.assertNotIn("who", got[1])


if __name__ == "__main__":
    unittest.main()
