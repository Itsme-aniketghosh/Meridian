"""Warm meridian-views: open each page the website asks for once, so the first visitor after a deploy or a cold start
isn't the one who waits while it's built (the Overview ~11 s, an export ~13 s; a kept answer ~0.1 s). The server keeps
every answer, so one visit per instance is enough. views.yml runs it after the live smoke test, and EXPO.md on Dec 7
once the warm instance is up. It only reads, and a page that fails is a warning, never a failed deploy.

    python Model-Deployment/views_warm.py --url https://meridian-views-541739670966.us-east1.run.app
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from views_smoke import page  # noqa: E402


def paths(home):
    """The pages to open, from /api/home's JSON: every repository's Overview (its links), the lists, and the first
    repository's two exports (the Overview's buttons), spelled as the website asks for them."""
    links = [href for _, href in json.loads(home)["links"]]
    first = links[0].split("?", 1)[1] if links else ""
    return (["/api" + h for h in links] + ["/api/staff", "/api/tickets", "/api/push", "/api/scopes"]
            + [f"/api/export?{first}&agent={a}".replace("?&", "?") for a in ("claude", "codex")])


def warm(url, pager=page, timeout=120):
    """Opens each page; returns the problems in words."""
    status, text, seconds = pager(url, "/api/home", timeout)
    print(f"{status} {seconds:5.1f} s  /api/home", flush=True)
    if status != 200:
        return [f"/api/home answered {status}"]
    problems = []
    for p in paths(text):
        try:
            status, _, seconds = pager(url, p, timeout)
        except OSError as e:  # a timeout or a dropped connection: the next visitor builds this page instead
            problems.append(f"{p}: {e}")
            continue
        print(f"{status} {seconds:5.1f} s  {p}", flush=True)
        if status != 200:
            problems.append(f"{p} answered {status}")
    return problems


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--url", required=True, help="the service's URL")
    for p in warm(ap.parse_args(argv).url):
        print(f"::warning::views_warm: {p}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
