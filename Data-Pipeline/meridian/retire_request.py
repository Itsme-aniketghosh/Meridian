"""Retire an API, from the website to a config change: .github/workflows/retire.yml runs this on a GitHub issue.

The website's Retirements page (Retire an API, leads only) opens an issue whose body carries the request in a hidden
comment, <!-- meridian-retire {"repo": ..., "name": ..., "module": ..., "replacement": ..., "due": ...} -->. This reads
it, checks every field, and adds { name, module } to the symbols of the dataset that collects that repository in
meridian.toml. A replacement or a removal date goes to retirements.toml, the plan the website shows (an API already
tracked can be sent again to set or change them: then only the plan changes). A teammate approves the PR the workflow
opens; nothing reaches the pipeline or the website before that.

It edits the text, so the file's comments and layout stay, then parses the result and stops unless the only change is
that one symbol added. It never stores a person: the request names an API and a repository.

    python -m meridian.retire_request --config meridian.toml --plan retirements.toml   (issue body: $ISSUE_BODY)

Outputs ($GITHUB_OUTPUT): dataset, title and body (a file with the PR's text) when a file was changed, or refused
(one line, why) when none was. Either way it exits 0, so the workflow can say which on the issue.
"""
import argparse
import copy
import json
import os
import re
import sys
import tempfile
import tomllib
from datetime import date
from pathlib import Path

MARK = re.compile(r"<!--\s*meridian-retire\s+(\{.*?\})\s*-->", re.S)
REPO = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
IDENT = re.compile(r"^[A-Za-z_]\w*$")
DOTTED = re.compile(r"^[A-Za-z_]\w*(\.[A-Za-z_]\w*)*$")
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class Refused(Exception):
    """A request this won't turn into a config change; the message is said on the issue as it is."""


class Tracked(Refused):
    """The API is already tracked: refused unless the request sets its replacement or removal date."""


def parse(body):
    """The request in an issue body: {repo, name, module, replacement?, due?}, every field checked."""
    m = MARK.search(body or "")
    if not m:
        raise Refused("the issue has no request from the website's Retire an API form.")
    try:
        got = json.loads(m.group(1))
    except ValueError:
        raise Refused("the request in the issue isn't readable. Open it again from the website.") from None
    if not isinstance(got, dict):
        raise Refused("the request in the issue isn't readable. Open it again from the website.")
    req = {k: str(got.get(k) or "").strip() for k in ("repo", "name", "module", "replacement", "due")}
    checks = [("repo", REPO, "the repository is owner/name, like wagtail/wagtail."),
              ("name", IDENT, "the API name is one Python name, like url."),
              ("module", DOTTED, "the module is a dotted Python path, like django.conf.urls.")]
    for key, rx, why in checks:
        if not rx.match(req[key]):
            raise Refused(why)
    if req["replacement"] and not DOTTED.match(req["replacement"]):
        raise Refused("the replacement is a dotted Python path, like django.urls.re_path.")
    if req["due"] and not real_date(req["due"]):
        raise Refused("the removal date is YYYY-MM-DD.")
    return req


def real_date(s):
    """YYYY-MM-DD and a day the calendar has (not 2027-02-30)."""
    try:
        return bool(DATE.match(s)) and bool(date.fromisoformat(s))
    except ValueError:
        return False


def dataset_of(cfg, repo):
    """The dataset that collects repo; Refused when none does, or that one doesn't track retiring APIs."""
    for name, ds in (cfg.get("datasets") or {}).items():
        if any(isinstance(r, dict) and r.get("repo") == repo for r in ds.get("repos") or ()):
            if "symbols" not in ds:
                raise Refused(f"{repo} isn't set up for retirements in Meridian. Ask the platform team.")
            return name
    raise Refused(f"Meridian doesn't collect {repo}. Ask the platform team to add the repository first.")


def add(text, req):
    """meridian.toml's text with {name, module} added to the dataset's symbols, and that dataset's name."""
    cfg = tomllib.loads(text)
    ds = dataset_of(cfg, req["repo"])
    sym = {"name": req["name"], "module": req["module"]}
    if sym in cfg["datasets"][ds]["symbols"]:
        raise Tracked(f"{req['module']}.{req['name']} is already tracked for {req['repo']}.")
    other = next((s["module"] for s in cfg["datasets"][ds]["symbols"] if s.get("name") == req["name"]), None)
    if other:   # the website keys an API by its name in a repository: a second module would be a mistyped duplicate
        raise Refused(f"{req['repo']} already tracks {req['name']} from {other}, not {req['module']}. "
                      f"Check the module and open it again.")
    entry = f'{{ name = "{req["name"]}", module = "{req["module"]}" }}'
    lines = text.splitlines(keepends=True)
    head = next(i for i, ln in enumerate(lines) if ln.strip() == f"[datasets.{ds}]")
    end = next((i for i in range(head + 1, len(lines)) if lines[i].startswith("[")), len(lines))
    at = next((i for i in range(head + 1, end) if re.match(r"\s*symbols\s*=\s*\[", lines[i])), None)
    if at is None:
        raise Refused("Meridian's config isn't laid out as expected. Ask the platform team.")
    code = lines[at].split("#", 1)[0].rstrip()
    if code.endswith("]"):   # one line: symbols = [{ ... }]
        cut = lines[at].index(code) + len(code) - 1
        inner = code[code.index("[") + 1:-1].strip()
        lines[at] = lines[at][:cut] + (", " if inner else "") + entry + lines[at][cut:]
    else:                    # one entry a line, then a line with the closing ]
        close = next((i for i in range(at + 1, end) if lines[i].strip().startswith("]")), None)
        if close is None:
            raise Refused("Meridian's config isn't laid out as expected. Ask the platform team.")
        indent = re.match(r"\s*", lines[close - 1]).group(0) if close - 1 > at else "  "
        lines.insert(close, f"{indent}{entry},\n")
    out = "".join(lines)
    want = copy.deepcopy(cfg)
    want["datasets"][ds]["symbols"].append(sym)
    if tomllib.loads(out) != want:   # the one symbol added, nothing else
        raise Refused("Meridian couldn't add it to its config safely. Ask the platform team.")
    return out, ds


def plan(text, req):
    """retirements.toml's text with this API's entry for this repository set: an earlier one replaced (keeping a
    replacement or date this request leaves empty), appended otherwise. Every value was checked by parse(), so none
    can break out of its quotes."""
    key = (req["repo"], req["module"], req["name"])
    same = lambda e: (e.get("repo"), e.get("module"), e.get("name")) == key  # noqa: E731
    before = tomllib.loads(text).get("api", [])
    starts = [i for i, ln in enumerate(text.splitlines(keepends=True)) if ln.strip() == "[[api]]"]
    lines = text.splitlines(keepends=True)
    blocks = [lines[a:b] for a, b in zip(starts, starts[1:] + [len(lines)])]
    keep = lines[:starts[0]] if starts else lines
    for blk in blocks:
        if not same((tomllib.loads("".join(blk)).get("api") or [{}])[0]):
            keep += blk
    entry = {"repo": req["repo"], "module": req["module"], "name": req["name"]}
    old = next((e for e in before if same(e)), {})
    entry.update({k: req[k] or str(old[k]) for k in ("replacement", "due") if req[k] or old.get(k)})   # keep the other
    out = "".join(keep)
    out = out + ("" if not out or out.endswith("\n\n") else "\n" if out.endswith("\n") else "\n\n")
    out += "[[api]]\n" + "".join(f'{k} = "{v}"\n' for k, v in entry.items())
    if tomllib.loads(out).get("api") != [e for e in before if not same(e)] + [entry]:
        raise Refused("Meridian couldn't add it to the retirement plan safely. Ask the platform team.")
    return out


def pr_text(req, ds, issue, tracked=False):
    head = ("Sets the retirement plan of an API Meridian already tracks." if tracked
            else "Approve and merge to start tracking it.")
    lines = [f"From the website's **Retire an API** (#{issue}). {head}", "",
             f"- Repository: {req['repo']}", f"- API: `{req['name']}` from `{req['module']}`"]
    if req["replacement"]:
        lines.append(f"- Replacement: `{req['replacement']}`")
    if req["due"]:
        lines.append(f"- Removal date: {req['due']}")
    lines.append("")
    if not tracked:
        lines += [f"Adds it to the `symbols` of `[datasets.{ds}]` in `Data-Pipeline/meridian.toml`, so every "
                  f"repository that dataset collects is searched for it.", ""]
    if req["replacement"] or req["due"]:
        lines += ["Sets its entry in `Data-Pipeline/retirements.toml`, the plan the website shows on Retirements and "
                  "in the tickets it drafts. No pipeline step reads that file, so this part re-runs nothing.", ""]
    lines += (["Once merged, the website shows it after its next deploy."] if tracked else
              ["Once merged, the next full pipeline run finds every call site, by team. The website shows it once "
               "that run's data is deployed."])
    lines += ["", f"Closes #{issue}"]
    return "\n".join(lines) + "\n"


def output(**kv):
    """Each key=value to $GITHUB_OUTPUT (stdout without one), one line each."""
    text = "".join(f"{k}={str(v).replace(chr(10), ' ')}\n" for k, v in kv.items())
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write(text)
    else:
        sys.stdout.write(text)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--config", type=Path, default=Path("meridian.toml"))
    ap.add_argument("--plan", type=Path, help="retirements.toml (default: next to --config)")
    a = ap.parse_args(argv)
    a.plan = a.plan or a.config.parent / "retirements.toml"
    issue = os.environ.get("ISSUE", "?")
    try:
        req = parse(os.environ.get("ISSUE_BODY", ""))
        text, tracked = a.config.read_text(encoding="utf-8"), False
        try:
            new, ds = add(text, req)
        except Tracked:
            if not (req["replacement"] or req["due"]):
                raise
            new, ds, tracked = None, dataset_of(tomllib.loads(text), req["repo"]), True
        old_plan = a.plan.read_text(encoding="utf-8") if a.plan.is_file() else ""
        new_plan = plan(old_plan, req) if req["replacement"] or req["due"] else None
        if tracked and new_plan == old_plan:
            raise Refused(f"{req['module']}.{req['name']} already has that replacement and removal date.")
    except Refused as e:
        output(refused=str(e))
        return 0
    except Exception as e:   # said on the issue too, not a silent failed run
        output(refused=f"Meridian failed on it ({type(e).__name__}). Ask the platform team.")
        return 0
    if new is not None:
        a.config.write_text(new, encoding="utf-8")
    if new_plan is not None:
        a.plan.write_text(new_plan, encoding="utf-8")
    fd, body = tempfile.mkstemp(prefix="retire-", suffix=".md", dir=os.environ.get("RUNNER_TEMP"))
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(pr_text(req, ds, issue, tracked))
    what = "Plan the retirement of" if tracked else "Retire"
    output(dataset=ds, title=f"{what} {req['module']}.{req['name']} in {req['repo']}", body=body)
    return 0


if __name__ == "__main__":
    sys.exit(main())
