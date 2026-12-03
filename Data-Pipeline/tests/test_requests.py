"""The website's "Retire an API" requests (meridian/requests.py): merged into the config, pulled from the bucket."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from meridian import requests as R
from meridian.common import CONFIG, load_config


def cfg():
    return {"datasets": {"django": {"repos": [{"repo": "django/django"}], "symbols": [{"name": "url", "module": "m"}]},
                         "spark": {"repos": [{"repo": "apache/spark"}]}}}


class Merge(unittest.TestCase):
    def test_a_request_joins_its_repos_dataset(self):
        out = R.merge(cfg(), [{"repo": "apache/spark", "name": "parquetFile", "module": "pyspark.sql.context"}])
        self.assertEqual(out["datasets"]["spark"]["symbols"],
                         [{"name": "parquetFile", "module": "pyspark.sql.context"}])

    def test_nothing_changes_for_a_known_name_an_unknown_repo_or_a_bad_field(self):
        for r in ({"repo": "django/django", "name": "url", "module": "other"},       # already tracked
                  {"repo": "no/such", "name": "x", "module": "m"},                   # no dataset collects it
                  {"repo": "apache/spark", "name": "x; rm -rf", "module": "m"},      # not a name
                  {"repo": "apache/spark", "name": "x", "module": "a..b"}, "text"):  # not a module
            self.assertEqual(R.merge(cfg(), [r]), cfg(), r)

    def test_the_order_of_requests_doesnt_change_the_config(self):
        a = {"repo": "apache/spark", "name": "a", "module": "m"}
        b = {"repo": "apache/spark", "name": "b", "module": "m"}
        self.assertEqual(R.merge(cfg(), [a, b]), R.merge(cfg(), [b, a]))

    def test_load_config_reads_the_requests_file(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "requests.json"
            f.write_text(json.dumps([{"repo": "apache/spark", "name": "parquetFile", "module": "pyspark.sql"}]))
            with mock.patch.dict(os.environ, {"MERIDIAN_REQUESTS": str(f)}):
                spark = [ds for ds in load_config(CONFIG)["datasets"].values()
                         if any(r["repo"] == "apache/spark" for r in ds.get("repos", []))]
            self.assertIn({"name": "parquetFile", "module": "pyspark.sql"}, spark[0]["symbols"])
            f.write_text("not json")
            with mock.patch.dict(os.environ, {"MERIDIAN_REQUESTS": str(f)}):
                load_config(CONFIG)   # a broken file is ignored, never a failed run


class Pull(unittest.TestCase):
    def test_no_bucket_pulls_nothing(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("MERIDIAN_REQUESTS_BUCKET", None)
            self.assertIsNone(R.pull())

    def test_pull_keeps_only_the_request_fields(self):
        answers = {"?prefix=": {"items": [{"name": "requests/retire/1.json"}, {"name": "requests/retire/x.txt"}]},
                   "?alt=media": {"repo": "a/b", "name": "n", "module": "m", "who": "never kept"}}
        get = lambda url: json.dumps(next(v for k, v in answers.items() if k in url)).encode()   # noqa: E731
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"MERIDIAN_REQUESTS": f"{d}/r.json"}):
            self.assertEqual(R.pull("bucket", get), 1)
            got = json.loads(Path(d, "r.json").read_text())
        self.assertEqual(got, [{"asked": None, "due": None, "module": "m", "name": "n", "repo": "a/b",
                                "replacement": None}])


if __name__ == "__main__":
    unittest.main()
