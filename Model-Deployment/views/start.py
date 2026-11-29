"""S9: the views service's start (Cloud Run service meridian-views). Copies the block from the private block bucket,
then runs phase 2's views on it, read-only, with the website and the system panel (views/system.py):

    MERIDIAN_BLOCK_URI=gs://<project>-meridian-block/blocks/<run_id>/meridian.sqlite MERIDIAN_RUN_ID=<run_id> \
        python /app/Model-Deployment/views/start.py

The block never goes in the image: it holds real names, so it stays in the private bucket and is read at start by
the service's own account (the metadata server's token, the standard library only). The copy lands on Cloud Run's
in-memory disk, so the service's memory holds it ([services.views] memory). A failed copy stops the start: Cloud
Run keeps the old revision serving, and the log says why. Names never leave: views.py renders teams only, and
Data-Pipeline/tests/test_views_no_names.py checks every page on the real block.
"""
import json
import os
import sys
import time
import urllib.request
from pathlib import Path
from urllib.parse import quote

APP = Path(__file__).resolve().parents[2]
TOKEN_URL = "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token"
CHUNK = 8 << 20


def log(msg):
    print(f"views start: {msg}", flush=True)


def token():
    req = urllib.request.Request(TOKEN_URL, headers={"Metadata-Flavor": "Google"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.load(r)["access_token"]


def split(uri):
    if not uri.startswith("gs://") or "/" not in uri[5:]:
        raise SystemExit(f"MERIDIAN_BLOCK_URI={uri!r}: expected gs://<bucket>/<object>")
    bucket, _, name = uri[5:].partition("/")
    return bucket, name


def fetch(uri, dest):
    """The object at uri to dest, streamed; returns its size. Written to dest.part first, so a cut copy is never read
    as a block."""
    bucket, name = split(uri)
    url = f"https://storage.googleapis.com/storage/v1/b/{bucket}/o/{quote(name, safe='')}?alt=media"
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token()}"})
    part, size = dest.with_suffix(".part"), 0
    with urllib.request.urlopen(req, timeout=60) as r, open(part, "wb") as f:
        while chunk := r.read(CHUNK):
            f.write(chunk)
            size += len(chunk)
    part.replace(dest)
    return size


def main():
    env = os.environ
    uri, run_id = env.get("MERIDIAN_BLOCK_URI"), env.get("MERIDIAN_RUN_ID")
    if not uri or not run_id:
        raise SystemExit("set MERIDIAN_BLOCK_URI and MERIDIAN_RUN_ID")
    dest = Path(env.get("MERIDIAN_BLOCK_PATH", "/tmp/block/meridian.sqlite"))
    dest.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.monotonic()
    size = fetch(uri, dest)
    log(f"block {run_id}: {size / 1e6:.0f} MB from the block bucket in {time.monotonic() - t0:.1f} s")
    os.chdir(APP / "Data-Pipeline")
    argv = [sys.executable, "-m", "meridian.views", "--run-id", run_id, "--db", str(dest),
            "--serve", env.get("PORT", "8080"), "--host", "0.0.0.0", "--site", str(APP / "site"),
            "--extra", "views.system"]   # /api/system, the system panel: Model-Deployment/ goes on the path for it
    os.environ["PYTHONPATH"] = os.pathsep.join(p for p in (str(APP / "Model-Deployment"), env.get("PYTHONPATH")) if p)
    os.execv(sys.executable, argv)


if __name__ == "__main__":
    main()
