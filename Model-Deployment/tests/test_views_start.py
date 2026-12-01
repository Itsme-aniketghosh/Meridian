"""S9: views/start.py, the views service's start. No GCS: the token and the object are faked."""
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from views import start as S


class Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


class Split(unittest.TestCase):
    def test_a_gs_uri(self):
        self.assertEqual(S.split("gs://p-meridian-block/blocks/r/meridian.sqlite"),
                         ("p-meridian-block", "blocks/r/meridian.sqlite"))

    def test_anything_else_stops(self):
        for bad in ("p-meridian-block/x", "gs://bucket-only", "https://storage.googleapis.com/b/o"):
            with self.subTest(bad), self.assertRaises(SystemExit):
                S.split(bad)


class Fetch(unittest.TestCase):
    def test_copies_the_object_and_leaves_no_part(self):
        body, seen = b"SQLite format 3\x00" + b"x" * (S.CHUNK + 5), []

        def urlopen(req, timeout):
            seen.append(req)
            return Response(b'{"access_token": "t"}' if "metadata" in req.full_url else body)

        with tempfile.TemporaryDirectory() as d, mock.patch.object(S.urllib.request, "urlopen", urlopen):
            dest = Path(d) / "meridian.sqlite"
            self.assertEqual(S.fetch("gs://b/blocks/r/meridian.sqlite", dest), len(body))
            self.assertEqual(dest.read_bytes(), body)
            self.assertFalse(dest.with_suffix(".part").exists())
        gcs = seen[-1]
        self.assertIn("/b/b/o/blocks%2Fr%2Fmeridian.sqlite?alt=media", gcs.full_url)
        self.assertEqual(gcs.get_header("Authorization"), "Bearer t")

    def test_a_failed_copy_leaves_no_block(self):
        def urlopen(req, timeout):
            if "metadata" in req.full_url:
                return Response(b'{"access_token": "t"}')
            raise S.urllib.error.HTTPError(req.full_url, 403, "Forbidden", {}, None)

        with tempfile.TemporaryDirectory() as d, mock.patch.object(S.urllib.request, "urlopen", urlopen):
            dest = Path(d) / "meridian.sqlite"
            with self.assertRaises(S.urllib.error.HTTPError):
                S.fetch("gs://b/blocks/r/meridian.sqlite", dest)
            self.assertFalse(dest.exists())


class Main(unittest.TestCase):
    def test_needs_both_settings(self):
        with mock.patch.dict(S.os.environ, {"MERIDIAN_RUN_ID": "r"}, clear=True), self.assertRaises(SystemExit):
            S.main()

    def test_runs_the_views_on_the_copy_on_all_addresses(self):
        env = {"MERIDIAN_RUN_ID": "r", "MERIDIAN_BLOCK_URI": "gs://b/o", "PORT": "9000"}
        d = tempfile.mkdtemp()
        env["MERIDIAN_BLOCK_PATH"] = str(Path(d) / "m.sqlite")  # start.py passes str(Path), so \ on Windows
        with mock.patch.dict(S.os.environ, env, clear=True), \
                mock.patch.object(S, "fetch", return_value=1) as fetch, \
                mock.patch.object(S.os, "chdir"), mock.patch.object(S.os, "execv") as execv:
            S.main()
            pythonpath = S.os.environ["PYTHONPATH"].split(S.os.pathsep)
        fetch.assert_called_once()
        argv = execv.call_args[0][1]
        self.assertEqual(argv[1:5], ["-m", "meridian.views", "--run-id", "r"])
        for flag, value in (("--serve", "9000"), ("--host", "0.0.0.0"), ("--db", str(Path(d) / "m.sqlite"))):
            self.assertEqual(argv[argv.index(flag) + 1], value)
        self.assertIn("--site", argv)
        self.assertEqual(argv[argv.index("--extra") + 1], "views.system")   # /api/system, the panel
        self.assertTrue(pythonpath[0].endswith("Model-Deployment"))


if __name__ == "__main__":
    unittest.main()
