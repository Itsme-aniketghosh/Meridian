"""The website's system panel (PLAN §16, "The system, live"): GET /api/system on meridian-views, as JSON.

    the model in production   meridian-risk's own /health: the version and md5 it serves
    the deploys               meridian-risk's revisions: when, the champion (c-) or planted test (p-) tag, traffic now
    drift and retrain         the last D2 reports in the monitor bucket: retrain or not, and why
    links                     Cloud Monitoring's dashboards, the risk service
    refresh                   the data pipeline's job (meridian-refresh): when its last run started and ended, and
                              whether one is running now

POST /api/retire asks Meridian to track an API (the Retirements page's "Retire an API"): one small JSON object per
request under requests/retire/ in the monitor bucket, every field checked here, no person stored. GET /api/requests
lists them for the page. The data pipeline pulls them (meridian.requests) and tracks them on its next run: nobody
edits meridian.toml.

POST /api/update starts that job, the website's "Run now" button: at most one run at a time, and none within
COOLDOWN_S of the last start, so a crowd pressing it costs one run (about a cent; deploy.toml [jobs.refresh]).

Read live from GCP with the service's own token (the metadata server; the standard library only, the token kept
until a minute before it expires), and kept for TTL_S, so a crowd at the expo costs a few API calls a minute. Each
call waits at most TIMEOUT_S, so a refresh never holds the panel for long. One source failing shows on its own
section as a short public note ("unavailable"); the detail (status, URL) goes to the service's log only, since the
page is public.

No names: every field is copied by name from what these sources say (an allowlist). Cloud Run's service carries its
creator's and last modifier's emails; they are never read. D2 reports hold numbers and thresholds only.

Served by views.py through --extra views.system (ROUTES); views/start.py passes it on Cloud Run.
"""
import hashlib
import json
import os
import re
import sys
import threading
import time
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import quote

HERE = Path(__file__).resolve().parents[1]   # Model-Deployment/
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import deploy_config  # noqa: E402

TTL_S = 60
TIMEOUT_S = 4      # per call; a refresh makes at most 5 (token, service, revisions, /health, the listing) + reports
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


def post_json(url, body=None):
    req = urllib.request.Request(url, data=json.dumps(body or {}).encode(), method="POST",
                                 headers={"Authorization": f"Bearer {token()}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
        return json.load(r)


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
           "links": {"monitoring": f"https://console.cloud.google.com/monitoring/dashboards?project={p}"}}
    run = f"https://run.googleapis.com/v2/projects/{p}/locations/{region}/services/{risk_name}"
    service = None
    try:
        service = get(run)
        out["links"]["risk"] = service.get("uri")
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


def job_url(cfg):
    return (f"https://run.googleapis.com/v2/projects/{cfg['gcp']['project']}/locations/{cfg['gcp']['region']}"
            f"/jobs/{cfg['jobs']['refresh']['name']}")


_lock, _kept = threading.Lock(), {"at": 0.0, "value": None}


def system():
    with _lock:
        if _kept["value"] is None or time.monotonic() - _kept["at"] > TTL_S:
            _kept["value"] = build(deploy_config.load())
            _kept["at"] = time.monotonic()
        return _kept["value"]


COOLDOWN_S = 3600   # one run an hour at most from the website; the nightly schedule runs it anyway
_run_lock = threading.Lock()


def update(body=None, cfg=None, get=get_json, post=post_json, now=None):
    """POST /api/update: start the data pipeline's job unless one runs or one started within COOLDOWN_S."""
    cfg = cfg or deploy_config.load()
    with _run_lock:   # two presses at once start one run
        try:
            last = last_run(get(job_url(cfg)))
            if last["running"]:
                return {"started": False, "why": "An update is already running.", "refresh": last}
            age = ((now or datetime.now(timezone.utc)) - datetime.fromisoformat(last["started"].replace("Z", "+00:00"))
                   ).total_seconds() if last["started"] else None
            if age is not None and age < COOLDOWN_S:
                why = f"The last update started {max(1, int(age // 60))} min ago: one an hour at most."
                return {"started": False, "why": why,
                        "refresh": last}
            post(job_url(cfg) + ":run")
        except Exception as e:
            failed({"errors": {}}, "update", e)
            return {"started": False, "why": "The update couldn't start. Try again in a few minutes."}
        _kept["value"] = None   # the panel reads the new run on its next call
        return {"started": True}


# ---- Retire an API: requests to track one, from the website ----

REQUESTS = "requests/retire/"
MAX_REQUESTS = 50   # a public form: the list stays short enough to read, and to review by hand
REPO = re.compile(r"[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}")
NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,99}")
DOTTED = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*){0,19}")
FIELDS = ("repo", "name", "module", "replacement", "due", "asked")


def put_object(bucket, name, value):
    url = (f"https://storage.googleapis.com/upload/storage/v1/b/{bucket}/o?uploadType=media"
           f"&name={quote(name, safe='')}&ifGenerationMatch=0")   # never overwrite a request
    req = urllib.request.Request(url, data=json.dumps(value).encode(), method="POST",
                                 headers={"Authorization": f"Bearer {token()}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
        return json.load(r)


def checked(body):
    """(the request's fields, None), or (None, a sentence saying what to fix): the page is public."""
    body = body if isinstance(body, dict) else {}
    want = {k: str(body.get(k) or "").strip()[:200] for k in FIELDS[:-1]}
    if not REPO.fullmatch(want["repo"]):
        return None, "Pick a repository."
    if not NAME.fullmatch(want["name"]):
        return None, "The API's name: letters, digits and _ only, like url."
    if not DOTTED.fullmatch(want["module"]):
        return None, "The module it lives in, like django.conf.urls."
    if want["replacement"] and not DOTTED.fullmatch(want["replacement"]):
        return None, "The replacement: a dotted name, like django.urls.re_path."
    if want["due"]:
        try:
            date.fromisoformat(want["due"])
        except ValueError:
            return None, "The removal date: a date, like 2027-03-01."
    return want, None


_req_lock, _req_kept = threading.Lock(), {"at": 0.0, "value": None}


def read_requests(cfg, get=get_json):
    gcs = f"https://storage.googleapis.com/storage/v1/b/{cfg['buckets']['monitor']}/o"
    names = [o["name"] for o in get(f"{gcs}?prefix={REQUESTS}&fields=items(name)").get("items", ())
             if o.get("name", "").endswith(".json")]
    rows = [get(f"{gcs}/{quote(n, safe='')}?alt=media") for n in names[:MAX_REQUESTS]]
    rows = [{k: r.get(k) for k in FIELDS} for r in rows if isinstance(r, dict)]   # an allowlist, like the panel's
    return sorted(rows, key=lambda r: r.get("asked") or "", reverse=True)


def requests_list(cfg=None, get=get_json):
    """GET /api/requests: the APIs people asked to track, newest first, kept TTL_S."""
    with _req_lock:
        if _req_kept["value"] is None or time.monotonic() - _req_kept["at"] > TTL_S:
            out = {"errors": {}, "requests": []}
            try:
                out["requests"] = read_requests(cfg or deploy_config.load(), get)
            except Exception as e:
                failed(out, "requests", e)
            _req_kept["value"], _req_kept["at"] = out, time.monotonic()
        return _req_kept["value"]


def retire(body=None, cfg=None, get=get_json, put=put_object, now=None):
    """POST /api/retire: save one request to track an API, unless it's invalid, already asked, or the list is full."""
    want, why = checked(body)
    if why:
        return {"saved": False, "why": why}
    cfg = cfg or deploy_config.load()
    with _req_lock:
        try:
            have = read_requests(cfg, get)
            if any(r["repo"] == want["repo"] and r["name"] == want["name"] for r in have):
                return {"saved": False, "why": f"{want['name']} in {want['repo']} is already requested."}
            if len(have) >= MAX_REQUESTS:
                return {"saved": False, "why": "The request list is full. Ask the platform team to clear it."}
            row = {**want, "asked": (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")}
            key = hashlib.sha256(f"{want['repo']} {want['name']}".encode()).hexdigest()[:16]
            put(cfg["buckets"]["monitor"], f"{REQUESTS}{key}.json", row)
        except Exception as e:
            failed({"errors": {}}, "retire", e)
            return {"saved": False, "why": "It couldn't be saved. Try again in a few minutes."}
        _req_kept["value"] = None   # the list shows it on the next read
        return {"saved": True, "request": row}


ROUTES = {"/api/system": system, "POST /api/update": update, "/api/requests": requests_list, "POST /api/retire": retire}

if __name__ == "__main__":  # print the panel's JSON with your own credentials' token is not supported: Cloud Run only
    print(json.dumps(build(deploy_config.load()), indent=1) if os.environ.get("K_SERVICE") else
          "runs on Cloud Run (the metadata server's token); tests/test_system.py covers it offline")
