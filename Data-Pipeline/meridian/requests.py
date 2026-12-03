"""Requests to track an API, made on the website (Retirements, "Retire an API"): nobody edits meridian.toml.

    python -m meridian.requests pull      # copy them from the monitor bucket to <data root>/requests.json

The website saves each request as requests/retire/<id>.json in the monitor bucket ($MERIDIAN_REQUESTS_BUCKET). `pull`
copies them into requests.json with the VM's own token (the metadata server; standard library only). meridian.status
pulls first, so the update DAG's anything_new sees a new request as a changed config and runs.

load_config (common.py) adds each request's API to the symbols of the dataset that collects its repository. A request
for a repository no dataset collects, a name the dataset already tracks, or a malformed field changes nothing. The
merged config is what collect hashes, so the run that tracks a new API is a new run.
"""
import json
import os
import re
import sys
import urllib.request
from pathlib import Path
from urllib.parse import quote

NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,99}")
DOTTED = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*){0,19}")
PREFIX = "requests/retire/"
TOKEN_URL = "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token"


def path():
    from meridian.common import data_root
    return Path(os.environ.get("MERIDIAN_REQUESTS") or data_root() / "requests.json")


def merge(cfg, requests):
    """cfg with each valid request's {name, module} added to the dataset that lists its repo. Sorted, so the same
    requests always give the same config."""
    rows = [r for r in requests if isinstance(r, dict)]
    for r in sorted(rows, key=lambda r: (str(r.get("repo")), str(r.get("name")))):
        name, module = str(r.get("name") or ""), str(r.get("module") or "")
        if not (NAME.fullmatch(name) and DOTTED.fullmatch(module)):
            continue
        for ds in cfg.get("datasets", {}).values():
            if any(x.get("repo") == r.get("repo") for x in ds.get("repos", [])):
                symbols = ds.setdefault("symbols", [])
                if all(s.get("name") != name for s in symbols):
                    symbols.append({"name": name, "module": module})
    return cfg


def load():
    p = path()
    try:
        got = json.loads(p.read_text(encoding="utf-8")) if p.exists() else []
    except ValueError:
        print(f"requests: {p} isn't JSON; no requests used", file=sys.stderr)
        return []
    return got if isinstance(got, list) else []


def pull(bucket=None, get=None):
    """Copy the website's requests to requests.json. No bucket set (a laptop): nothing to pull, the file stays."""
    bucket = bucket or os.environ.get("MERIDIAN_REQUESTS_BUCKET")
    if not bucket:
        return None
    get = get or _get
    gcs = f"https://storage.googleapis.com/storage/v1/b/{bucket}/o"
    names = sorted(o["name"] for o in json.loads(get(f"{gcs}?prefix={PREFIX}&fields=items(name)")).get("items", ())
                   if o.get("name", "").endswith(".json"))
    rows = [json.loads(get(f"{gcs}/{quote(n, safe='')}?alt=media")) for n in names]
    keep = [{k: r.get(k) for k in ("repo", "name", "module", "replacement", "due", "asked")} for r in rows]
    path().write_text(json.dumps(keep, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return len(keep)


def _get(url):
    req = urllib.request.Request(TOKEN_URL, headers={"Metadata-Flavor": "Google"})
    with urllib.request.urlopen(req, timeout=5) as r:
        token = json.load(r)["access_token"]
    with urllib.request.urlopen(urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"}),
                                timeout=20) as r:
        return r.read()


if __name__ == "__main__":
    if sys.argv[1:] != ["pull"]:
        raise SystemExit("usage: python -m meridian.requests pull")
    n = pull()
    print("requests: no MERIDIAN_REQUESTS_BUCKET, nothing pulled" if n is None else f"requests: {n} pulled to {path()}")
