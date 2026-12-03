"""The website's system panel (PLAN §16, "The system, live"): GET /api/system on meridian-views, as JSON.

    the model in production   meridian-risk's own /health: the version and md5 it serves
    the deploys               meridian-risk's revisions: when, the champion (c-) or planted test (p-) tag, traffic now
    drift and retrain         the last D2 reports in the monitor bucket: retrain or not, and why
    links                     Cloud Monitoring's dashboards, the risk service, the data pipeline job's page in Google
                              Cloud (its "Run now": Google's sign-in, and only people with run.developer on the job, S4)
                              and a new issue in this repository (the website's "Retire an API": GitHub's sign-in)
    refresh                   the data pipeline job (meridian-refresh): when its last run started and ended, whether one
                              runs now, and the nightly schedule (deploy.toml [schedule])

The website never writes: both actions are links to a place that signs the person in and checks their access.

Read live from GCP with the service's own token (the metadata server; the standard library only, the token kept
until a minute before it expires), and kept for TTL_S, so a crowd at the expo costs a few API calls a minute. Each
call waits at most TIMEOUT_S, so a refresh never holds the panel for long. One source failing shows on its own
section as a short public note ("unavailable"); the detail (status, URL) goes to the service's log only, since the
page is public.

No names: every field is copied by name from what these sources say (an allowlist). Cloud Run's service carries its
creator's and last modifier's emails; they are never read. D2 reports hold numbers and thresholds only.

Served by views.py through --extra views.system (ROUTES); views/start.py passes it on Cloud Run.
"""
import json
import os
import sys
import threading
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

HERE = Path(__file__).resolve().parents[1]   # Model-Deployment/
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import deploy_config  # noqa: E402

TTL_S = 60
TIMEOUT_S = 4      # per call; a refresh makes at most 6 (token, service, revisions, /health, the job, the listing)
#                    and the reports
N_REPORTS = 5
N_DEPLOYS = 8
TOKEN_URL = "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token"
D2_FIELDS = ("run_id", "at", "retrain", "why", "simulated", "n_new")


_token = {"value": None, "until": 0.0}


def token(clock=time.monotonic):
    """The service account's access token, fetched again a minute before it expires."""
    if _token["value"] is None or clock() >= _token["until"]:
        req = urllib.request.Request(TOKEN_URL, headers={"Metadata-Flavor": "Google"})
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
            got = json.load(r)
        _token["value"] = got["access_token"]
        _token["until"] = clock() + max(0, int(got.get("expires_in", 300)) - 60)
    return _token["value"]


def get_json(url, auth=True):
    headers = {"Authorization": f"Bearer {token()}"} if auth else {}
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=TIMEOUT_S) as r:
        return json.load(r)


def failed(out, section, e):
    """A source failed: the public page says only that; the log line says why (D5 style, one JSON object)."""
    out["errors"][section] = "unavailable"
    print(json.dumps({"severity": "WARNING", "event": "system_panel", "section": section,
                      "error": f"{type(e).__name__}: {e}"[:300]}), file=sys.stderr, flush=True)


# ---- the pure parts: what a source says -> what the panel shows ----

def d2_summary(r):
    """One D2 report as the panel shows it: the decision, and each signal's flag, number and why."""
    out = {k: r.get(k) for k in D2_FIELDS}
    drift, decay = r.get("drift") or {}, r.get("decay") or {}
    top = ((r.get("thresholds") or {}).get("drift") or {}).get("top_features") or []
    psi = drift.get("psi") or {}
    window = drift.get("window") or {}
    out["drift"] = {"flag": drift.get("flag"), "why": drift.get("why"),
                    "psi_top": {f: psi[f] for f in top if isinstance(psi.get(f), (int, float))},
                    "window": {k: window.get(k) for k in ("current_from", "current_to", "reference", "days")}}
    out["decay"] = {k: decay.get(k) for k in ("flag", "why", "window", "pr_auc", "lines_x_files", "positives")}
    return out


def deploys(service, revisions):
    """meridian-risk's revisions, newest first: name, created, its tag (c-<version>: a champion; p-: a planted test),
    and its share of traffic now."""
    traffic = {}
    for t in service.get("trafficStatuses") or service.get("traffic") or ():
        name = t.get("revision") or (service.get("latestReadyRevision", "").rsplit("/", 1)[-1]
                                     if t.get("type") == "TRAFFIC_TARGET_ALLOCATION_TYPE_LATEST" else None)
        if name:
            row = traffic.setdefault(name, {"percent": 0, "tags": []})
            row["percent"] += t.get("percent") or 0
            if t.get("tag"):
                row["tags"].append(t["tag"])
    out = []
    for rev in revisions:
        name = rev.get("name", "").rsplit("/", 1)[-1]
        tags = traffic.get(name, {}).get("tags", [])
        kind = ("planted test" if any(t.startswith("p-") for t in tags) else
                "champion" if any(t.startswith("c-") for t in tags) else None)
        out.append({"revision": name, "created": rev.get("createTime"), "tags": sorted(tags), "kind": kind,
                    "traffic_percent": traffic.get(name, {}).get("percent", 0)})
    out.sort(key=lambda d: d["created"] or "", reverse=True)
    return out[:N_DEPLOYS]


def last_run(job):
    """The job's latest execution as the website shows it: started, ended (None while it runs), how it ended."""
    e = job.get("latestCreatedExecution") or {}
    return {"started": e.get("createTime"), "ended": e.get("completionTime"),
            "running": bool(e) and not e.get("completionTime"),
            "outcome": (e.get("completionStatus") or "").replace("EXECUTION_", "").lower() or None}


def job_url(cfg):
    return (f"https://run.googleapis.com/v2/projects/{cfg['gcp']['project']}/locations/{cfg['gcp']['region']}"
            f"/jobs/{cfg['jobs']['refresh']['name']}")


def newest_reports(listing):
    """The newest N_REPORTS D2 report objects under reports/ (by when each was written)."""
    items = [o for o in listing.get("items", ()) if o.get("name", "").endswith(".json")]
    items.sort(key=lambda o: o.get("updated", ""), reverse=True)
    return [o["name"] for o in items[:N_REPORTS]]


# ---- the live part ----

def build(cfg, get=get_json):
    p, region = cfg["gcp"]["project"], cfg["gcp"]["region"]
    risk_name = cfg["services"]["risk"]["name"]
    out = {"at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "errors": {},
           "links": {"monitoring": f"https://console.cloud.google.com/monitoring/dashboards?project={p}",
                     "run_refresh": "https://console.cloud.google.com/run/jobs/details/"
                                    f"{region}/{cfg['jobs']['refresh']['name']}/executions?project={p}",
                     "new_issue": f"https://github.com/{cfg['github']['repository']}/issues/new"},
           "schedule": {k: cfg["schedule"][k] for k in ("cron", "time_zone", "paused")}}
    run = f"https://run.googleapis.com/v2/projects/{p}/locations/{region}/services/{risk_name}"
    service = None
    try:
        service = get(run)
        if str(service.get("uri") or "").startswith("https://"):   # the page puts it in an href: never javascript:
            out["links"]["risk"] = service["uri"]
        out["deploys"] = deploys(service, get(run + "/revisions?pageSize=50").get("revisions", []))
    except Exception as e:  # one source failing is that section's error, never the panel's
        failed(out, "deploys", e)
    try:  # the model's own word, apart from the deploys: a cold or slow /health never hides them
        if not (service or {}).get("uri"):
            raise LookupError("no service URL to ask /health")
        health = get(service["uri"] + "/health", auth=False)
        out["model"] = {k: (health.get("model") or {}).get(k) for k in ("version", "md5")}
    except Exception as e:
        failed(out, "model", e)
    try:
        out["refresh"] = last_run(get(job_url(cfg)))
    except Exception as e:
        failed(out, "refresh", e)
    bucket = cfg["buckets"]["monitor"]
    gcs = f"https://storage.googleapis.com/storage/v1/b/{bucket}/o"
    try:
        names = newest_reports(get(f"{gcs}?prefix=reports/&fields=items(name,updated)"))
        out["reports"] = [d2_summary(get(f"{gcs}/{quote(n, safe='')}?alt=media")) for n in names]
    except Exception as e:
        failed(out, "reports", e)
    return out


_lock, _kept = threading.Lock(), {"at": 0.0, "value": None}


def system():
    with _lock:
        if _kept["value"] is None or time.monotonic() - _kept["at"] > TTL_S:
            _kept["value"] = build(deploy_config.load())
            _kept["at"] = time.monotonic()
        return _kept["value"]


ROUTES = {"/api/system": system}

if __name__ == "__main__":  # print the panel's JSON with your own credentials' token is not supported: Cloud Run only
    print(json.dumps(build(deploy_config.load()), indent=1) if os.environ.get("K_SERVICE") else
          "runs on Cloud Run (the metadata server's token); tests/test_system.py covers it offline")
