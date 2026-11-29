"""The smoke test views.yml runs on meridian-views before a revision gets traffic (S9's service, the website).

Against a URL: the image on the runner (every run, started on the fixture acme/shop, since the block stays in its
private bucket) or a Cloud Run revision's tag URL and then the service's own URL (main, on the real block):
- GET /api/home answers 200 with JSON whose meta.run_id is the block's (deploy.toml [services.views] run_id on
  main; the fixture's on the runner), and with sections, so the views read the block
- GET / answers 200 with the website's index.html (the S11 site, built into the image)
- neither names a person: nothing in either answer looks like an email (Data-Pipeline's no-names test crawls every page
  on the real block; this is the deploy's last look)

A failed check exits 1 and nothing moves. The first call is retried while the revision starts: start.py copies the
block (~640 MB) before views.py listens. Standard library only.

    python Model-Deployment/views_smoke.py --url http://localhost:8080 --data fixture
    python Model-Deployment/views_smoke.py --url "$TAG_URL" --run-id c5118b019d642a9b --github-output "$GITHUB_OUTPUT"
"""
import argparse
import re
import sys
import time
import urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from smoke import call  # noqa: E402  the same HTTP call as the risk service's smoke test

EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[a-z]{2,}", re.I)


def page(url, path, timeout):
    """(status, text, seconds) for a GET that may not be JSON."""
    import urllib.request
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(url.rstrip("/") + path, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "replace"), time.perf_counter() - t0
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace"), time.perf_counter() - t0


def home(url, timeout, tries, wait, caller=call, sleep=time.sleep):
    """/api/home, retried while the server starts (a refused connection, a 5xx): the last answer."""
    for attempt in range(1, tries + 1):
        try:
            status, reply, seconds = caller(url, "/api/home", timeout=timeout)
            if status < 500 or attempt == tries:
                return status, reply, seconds
        except (urllib.error.URLError, ConnectionError, TimeoutError, OSError):
            if attempt == tries:
                raise
        sleep(wait)


def check(url, run_id=None, data=None, timeout=60, tries=12, wait=5.0, caller=call, pager=page, sleep=time.sleep):
    """(problems, seen): every check's failure in words, and what was seen."""
    problems, seen = [], {}
    try:
        status, reply, seconds = home(url, timeout, tries, wait, caller, sleep)
    except (urllib.error.URLError, ConnectionError, TimeoutError, OSError) as e:
        return [f"/api/home: no answer after {tries} tries ({e})"], seen
    seen["home_status"], seen["home_s"] = status, round(seconds, 3)
    meta = (reply or {}).get("meta") if isinstance(reply, dict) else None
    if status != 200 or not isinstance(meta, dict):
        problems.append(f"/api/home answered {status} without meta: {str(reply)[:200]}")
    else:
        seen["run_id"], seen["data"] = meta.get("run_id"), meta.get("data")
        if not meta.get("run_id"):
            problems.append("/api/home's meta has no run_id")
        elif run_id and meta["run_id"] != run_id:
            problems.append(f"/api/home shows block {meta['run_id']}, deploy.toml says {run_id}")
        if data and meta.get("data") != data:
            problems.append(f"/api/home's data is {meta.get('data')!r}, expected {data!r}")
        if not reply.get("sections"):
            problems.append("/api/home has no sections: the views read nothing from the block")
        if EMAIL.search(str(reply)):
            problems.append("/api/home's answer contains something that looks like an email")

    try:
        status, text, seconds = pager(url, "/", timeout)
    except (urllib.error.URLError, ConnectionError, TimeoutError, OSError) as e:
        return problems + [f"/: no answer ({e})"], seen
    seen["site_status"], seen["site_s"] = status, round(seconds, 3)
    if status != 200 or "<html" not in text.lower():
        problems.append(f"/ answered {status} without the website's index.html")
    elif EMAIL.search(text):
        problems.append("the website's index.html contains something that looks like an email")
    return problems, seen


def main(argv=None, caller=call, pager=page, sleep=time.sleep):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--url", required=True, help="the server: http://localhost:8080, a tag URL or the service's URL")
    ap.add_argument("--run-id", help="the block /api/home must show (deploy.toml [services.views] run_id)")
    ap.add_argument("--data", choices=["real", "fixture"], help="what /api/home's meta.data must say")
    ap.add_argument("--tries", type=int, default=12, help="/api/home tries while the server starts")
    ap.add_argument("--wait", type=float, default=5.0, help="seconds between tries")
    ap.add_argument("--github-output", type=Path, help="append the results as smoke_* lines")
    a = ap.parse_args(argv)
    problems, seen = check(a.url, a.run_id, a.data, tries=a.tries, wait=a.wait, caller=caller, pager=pager,
                           sleep=sleep)
    if a.github_output:
        with open(a.github_output, "a", encoding="utf-8") as f:
            f.writelines(f"smoke_{k}={v}\n" for k, v in seen.items())
            f.write(f"smoke_passed={str(not problems).lower()}\n")
    for p in problems:
        print(f"views smoke: {p}", file=sys.stderr)
    if problems:
        return 1
    print(f"views smoke: passed. /api/home {seen['home_s']} s (block {seen['run_id']}, {seen['data']}), "
          f"/ {seen['site_s']} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
