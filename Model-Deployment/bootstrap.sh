#!/usr/bin/env bash
# S8 (Model-Deployment/PLAN.md §6, §9): Meridian's phase-3 system on a fresh GCP project, from a clone, with only the
# login and the project id typed by hand. DEPLOY.md says what each step does and why.
#
#   Model-Deployment/bootstrap.sh <project-id>             # infra, the champion's image, a revision, traffic, smoke test
#   Model-Deployment/bootstrap.sh <project-id> --dry-run   # print every command, run none (local reads only)
#   Model-Deployment/bootstrap.sh <project-id> --destroy   # terraform destroy (it asks before deleting)
#
# Optional, from the environment: PROJECT_ID (instead of the argument), ALERT_EMAILS (comma-separated, default: your
# gcloud account), MERIDIAN_SLACK_WEBHOOK (stored in Secret Manager once), SLACK_CHANNEL (a Slack channel's display
# name in Cloud Monitoring, once connected in the console), REDEPLOY=1 (deploy even if the champion already serves,
# e.g. to bake in a new history.pkl).
#
# Re-running is safe: a done step is skipped (logins, the state bucket, a champion already serving) or is a no-op
# (API enabling, terraform apply). Every name comes from deploy.toml through deploy_config.py (D4), never typed here.
set -euo pipefail

usage() { sed -n '2,15p' "$0" | sed 's/^# \{0,1\}//'; }
die() { printf 'bootstrap: %s\n' "$*" >&2; exit 1; }
say() { printf '\n== %s\n' "$*"; }
note() { printf '   %s\n' "$*"; }

DRY_RUN=0
DESTROY=0
PROJECT_ID=${PROJECT_ID:-}
for arg in "$@"; do
  case "$arg" in
    --dry-run) DRY_RUN=1 ;;
    --destroy) DESTROY=1 ;;
    -h|--help) usage; exit 0 ;;
    -*) die "unknown option $arg (try --help)" ;;
    *) PROJECT_ID=$arg ;;
  esac
done

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
ROOT=$(dirname "$HERE")
TF=$ROOT/infra/terraform
VENV=$ROOT/.venv
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT

# A command that touches GCP, Docker or Terraform: printed under --dry-run, run otherwise
run() {
  if [ "$DRY_RUN" = 1 ]; then printf '+'; printf ' %q' "$@"; printf '\n'; else "$@"; fi
}
# The same, with stdout to a file
run_to() {
  local out=$1; shift
  if [ "$DRY_RUN" = 1 ]; then printf '+'; printf ' %q' "$@"; printf ' > %q\n' "$out"; else "$@" > "$out"; fi
}
# True only for real when it's already done; under --dry-run nothing is, so every step prints
done_already() { [ "$DRY_RUN" = 0 ] && "$@" >/dev/null 2>&1; }
# a >= b, for versions like 1.16.4 or 29.0.1 (major.minor compared)
ver_ge() {
  python3 -c 'import sys
v = [tuple(int("".join(c for c in p if c.isdigit()) or 0) for p in s.split(".")[:2]) for s in sys.argv[1:]]
sys.exit(v[0] < v[1])' "$1" "$2"
}

# --- 1. Tools --------------------------------------------------------------------------------------------------------
say "1. Tools"
need() { command -v "$1" >/dev/null 2>&1 || die "$1 isn't installed. $2"; }
need python3 "Python 3.11 or later (deploy_config.py reads deploy.toml with tomllib)"
python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' \
  || die "python3 is $(python3 -V 2>&1); deploy_config.py and smoke.py need 3.11 or later"
need gcloud "Install the Google Cloud CLI (Cloud Shell has it): https://cloud.google.com/sdk/docs/install"
need terraform "Terraform 1.7 or later; infra/terraform/README.md installs a pinned one (Cloud Shell no longer has it)"
need curl "curl, for /health"
tf_v=$(terraform version | sed -n '1s/^Terraform v//p')
ver_ge "$tf_v" 1.7 || die "terraform is $tf_v; infra/terraform/main.tf needs 1.7 or later"
note "python3 $(python3 -c 'import platform; print(platform.python_version())'), terraform $tf_v, $(gcloud --version 2>/dev/null | head -n1)"
if [ "$DESTROY" = 0 ]; then
  need docker "Docker, to build the serving image (Cloud Shell has it)"
  docker_v=$(docker version --format '{{.Server.Version}}' 2>/dev/null) || die "docker's daemon isn't running"
  ver_ge "$docker_v" 23.0 || die "docker is $docker_v; the build needs BuildKit (Docker 23+) for serve/Dockerfile.dockerignore"
  note "docker $docker_v"
fi
command -v gh >/dev/null 2>&1 || note "gh isn't installed: not needed here (only for deploy.yml by hand, DEPLOY.md)"

# --- 2. The project id -----------------------------------------------------------------------------------------------
if [ -z "$PROJECT_ID" ]; then
  [ -t 0 ] || die "no project id: bootstrap.sh <project-id>, or PROJECT_ID=<project-id>"
  read -r -p "GCP project id: " PROJECT_ID
fi
[[ "$PROJECT_ID" =~ ^[a-z][a-z0-9-]{4,28}[a-z0-9]$ ]] || die "'$PROJECT_ID' isn't a project id (6-30 of a-z, 0-9, -)"
P=$PROJECT_ID
cfg() { python3 "$HERE/deploy_config.py" --project "$P" --get "$1"; }
TEAM=$(cfg gcp.team_project)
[ "$P" != "$TEAM" ] || die "$P is the team's own project (deploy.toml [gcp]): Terraform runs there from infra/terraform/README.md and deploys from deploy.yml, never from here"
R=$(cfg gcp.region)
STATE=$(cfg buckets.tfstate)
SERVICE=$(cfg services.risk.name)
WHERE=(--region "$R" --project "$P")
VARS=bootstrap-$P.tfvars.json   # in infra/terraform, ignored by git: the billing account and the emails stay out
say "2. Project $P, region $R, service $SERVICE"

# --- 3. Sign in (only if not already) --------------------------------------------------------------------------------
say "3. Sign in"
ACCOUNT=""
if [ "$DRY_RUN" = 1 ]; then
  note "(each only if not signed in already)"
  run gcloud auth login
  run gcloud auth application-default login
  ACCOUNT="<your gcloud account>"
else
  ACCOUNT=$(gcloud auth list --filter=status:ACTIVE --format='value(account)' | head -n1)
  if [ -z "$ACCOUNT" ]; then
    gcloud auth login
    ACCOUNT=$(gcloud auth list --filter=status:ACTIVE --format='value(account)' | head -n1)
  fi
  # Terraform signs in with application-default credentials, not gcloud's own
  done_already gcloud auth application-default print-access-token || gcloud auth application-default login
  note "signed in as $ACCOUNT"
fi

# --- 4. The project and its billing ----------------------------------------------------------------------------------
say "4. Project and billing"
BILLING="<billing-account>"
if [ "$DRY_RUN" = 1 ]; then
  run gcloud projects describe "$P" --format='value(projectId)'
  run gcloud billing projects describe "$P" --format='value(billingEnabled,billingAccountName)'
else
  gcloud projects describe "$P" --format='value(projectId)' >/dev/null \
    || die "can't see project $P: create it (console.cloud.google.com/projectcreate) or sign in as its owner"
  enabled="" account_name=""
  read -r enabled account_name < <(gcloud billing projects describe "$P" \
    --format='value(billingEnabled,billingAccountName)' 2>/dev/null || true) || true
  if [ "$enabled" = True ] && [ -n "$account_name" ]; then
    BILLING=${account_name#billingAccounts/}
    note "billing account $BILLING"
  elif [ "$DESTROY" = 1 ]; then
    BILLING=none; note "no billing on $P: destroying anyway"
  else
    die "billing isn't enabled on $P: link a billing account (console.cloud.google.com/billing/linkedaccount?project=$P), then run this again. Nothing was created"
  fi
fi

if [ "$DESTROY" = 0 ]; then
  # --- 5. The two APIs Terraform needs before it can enable the rest (infra/terraform/README.md, "A fresh project")
  say "5. APIs Terraform needs first"
  run gcloud services enable serviceusage.googleapis.com cloudresourcemanager.googleapis.com --project "$P"

  # --- 6. Terraform's state bucket, made once before init: private, versioned (deploy.toml [buckets] tfstate)
  say "6. State bucket gs://$STATE"
  if done_already gcloud storage buckets describe "gs://$STATE" --project "$P"; then
    note "there already"
  else
    run gcloud storage buckets create "gs://$STATE" --project "$P" --location "$R" \
      --uniform-bucket-level-access --public-access-prevention
    run gcloud storage buckets update "gs://$STATE" --versioning
  fi
fi

# --- 7. Terraform's inputs: the billing account and who hears the alerts. Every setting a team checkout's
# terraform.tfvars may hold is set here too, so none of the team's people or its Slack channel reach this project
say "7. Terraform inputs: infra/terraform/$VARS"
EMAILS=${ALERT_EMAILS:-$ACCOUNT}
tfvars=$(python3 -c 'import json, sys
print(json.dumps({"billing_account": sys.argv[1],
                  "alert_emails": [e.strip() for e in sys.argv[2].split(",") if e.strip()],
                  "slack_channel": sys.argv[3], "refresh_developers": [], "airflow_users": []}, indent=2))'   "$BILLING" "$EMAILS" "${SLACK_CHANNEL:-}")
if [ "$DRY_RUN" = 1 ]; then
  note "would write:"; printf '%s\n' "$tfvars" | sed 's/^/     /'
else
  printf '%s\n' "$tfvars" > "$TF/$VARS"
fi

# --- 8. Terraform on the project's own state: -reconfigure, never -migrate-state, which would copy another
# project's state (infra/terraform/README.md, "Tear it down")
say "8. terraform init"
run terraform -chdir="$TF" init -input=false -reconfigure -backend-config="bucket=$STATE"

if [ "$DESTROY" = 1 ]; then
  say "9. terraform destroy (Terraform asks before it deletes anything: type yes)"
  run terraform -chdir="$TF" destroy -var "project_id=$P" -var-file="$VARS"
  say "Left behind on purpose"
  note "gs://$STATE (Terraform's state), the APIs, and $(cfg registry.models) (deletion_policy ABANDON) if it holds anything."
  note "Everything at once, billing included: gcloud projects delete $P"
  exit 0
fi

say "9. terraform apply"
# A fresh project's first apply can stop once at the Airflow VM (infra/terraform/README.md, A fresh project): once more
if ! run terraform -chdir="$TF" apply -input=false -auto-approve -var "project_id=$P" -var-file="$VARS"; then
  note "The apply stopped. A fresh project's first one can stop once at the Airflow VM; applying again"
  run terraform -chdir="$TF" apply -input=false -auto-approve -var "project_id=$P" -var-file="$VARS"
fi

# --- 10. Optional: the Slack webhook into Secret Manager, once (the value is never printed or written to disk)
SECRET=$(cfg secrets.slack_webhook)
if [ -n "${MERIDIAN_SLACK_WEBHOOK:-}" ]; then
  say "10. Slack webhook into Secret Manager ($SECRET)"
  if [ "$DRY_RUN" = 1 ]; then
    # shellcheck disable=SC2016  # the variable's name is printed, never its value
    printf '+ printf %%s "$MERIDIAN_SLACK_WEBHOOK" | gcloud secrets versions add %q --data-file=- --project %q\n' \
      "$SECRET" "$P"
  elif [ -n "$(gcloud secrets versions list "$SECRET" --project "$P" --limit 1 --format='value(name)')" ]; then
    note "it already has a value"
  else
    printf %s "$MERIDIAN_SLACK_WEBHOOK" | gcloud secrets versions add "$SECRET" --data-file=- --project "$P"
  fi
else
  say "10. Slack: skipped (set MERIDIAN_SLACK_WEBHOOK to store it in $SECRET)"
fi

# --- 11. The champion: the committed Model-Pipeline/registry/, md5-checked (champion.py). A fresh project's
# meridian-models has no registry pointer yet, and deploy.yml reads the committed registry off main the same way
say "11. The champion"
python3 "$HERE/champion.py" --source committed --github-output "$TMP/champion.out"
VERSION=$(sed -n 's/^version=//p' "$TMP/champion.out")
MD5=$(sed -n 's/^md5=//p' "$TMP/champion.out")
IMAGE=$(cfg derived.images.risk):$VERSION
TAG=c-${VERSION:0:12}   # deploy.yml's revision tag

# smoke.py scores [smoke] sha with the champion to know the risk /score must give: it needs the image's packages
if done_already "$VENV/bin/python" -c 'import joblib, pandas, pyarrow, sklearn'; then
  note "smoke test's packages: in $VENV"
else
  run python3 -m venv "$VENV"
  run "$VENV/bin/pip" install --quiet -r "$HERE/serve/requirements.txt"
fi

health_of() {  # "<version> <md5>" that a URL's /health names, or nothing
  curl -s --max-time 60 "$1/health" | python3 -c 'import json, sys
m = json.load(sys.stdin).get("model") or {}
print(m.get("version", ""), m.get("md5", ""))' 2>/dev/null || true
}
smoke() { run "$VENV/bin/python" "$HERE/smoke.py" --url "$1" --version "$VERSION" --md5 "$MD5"; }

URL="<service-url>"
NOW=""
if [ "$DRY_RUN" = 0 ]; then
  URL=$(gcloud run services describe "$SERVICE" "${WHERE[@]}" --format='value(status.url)')
  NOW=$(health_of "$URL")
fi

if [ "$NOW" = "$VERSION $MD5" ] && [ "${REDEPLOY:-0}" != 1 ]; then
  say "12. ${VERSION:0:12} already serves at $URL: nothing to build or deploy (REDEPLOY=1 to do it anyway)"
else
  # --- 12. history.pkl, for pushes: the refresh job writes it ([serve_history]); a fresh project has none until it
  # runs, and the image then scores known SHAs only (as deploy.yml says off main)
  say "12. history.pkl"
  HISTORY="gs://$(cfg "buckets.$(cfg serve_history.bucket)")/$(cfg serve_history.object)"
  if run gcloud storage cp "$HISTORY" "$HERE/serve/history.pkl"; then
    HAS_HISTORY=1
  elif [ -f "$HERE/serve/history.pkl" ]; then
    HAS_HISTORY=1; note "no $HISTORY: baking in the local Model-Deployment/serve/history.pkl"
  else
    HAS_HISTORY=0; note "no $HISTORY yet: the image scores known SHAs only, not new pushes (DEPLOY.md, Next steps)"
  fi

  # --- 13. Build and push the serving image, with deploy.yml's build args. linux/amd64: what Cloud Run runs
  say "13. Build and push $IMAGE"
  run docker build --platform linux/amd64 -f "$HERE/serve/Dockerfile" \
    --build-arg MODEL_VERSION="$VERSION" --build-arg MODEL_MD5="$MD5" -t "$IMAGE" "$ROOT"
  run gcloud auth configure-docker "${IMAGE%%/*}" --quiet
  run docker push "$IMAGE"
  DIGEST="<image-digest>"
  [ "$DRY_RUN" = 1 ] || DIGEST=$(docker image inspect --format '{{index .RepoDigests 0}}' "$IMAGE")

  # --- 14. deploy.yml's steps on main: a revision with no traffic, its smoke test at its tag URL, then traffic.
  # deploy.yml itself can't do this here: it signs in to deploy.toml's project only (DEPLOY.md)
  say "14. A revision with no traffic, tagged $TAG"
  run_to "$TMP/before.json" gcloud run services describe "$SERVICE" "${WHERE[@]}" --format=json
  PREVIOUS="<previous-revision>"
  [ "$DRY_RUN" = 1 ] || PREVIOUS=$(python3 "$HERE/traffic.py" serving "$TMP/before.json" --key previous \
    | sed -n 's/^previous_revision=//p')
  run gcloud run deploy "$SERVICE" "${WHERE[@]}" --image "$DIGEST" --no-traffic --tag "$TAG" --quiet
  run_to "$TMP/service.json" gcloud run services describe "$SERVICE" "${WHERE[@]}" --format=json
  REVISION="<new-revision>"; TAG_URL="<tag-url>"
  if [ "$DRY_RUN" = 0 ]; then
    python3 "$HERE/traffic.py" tagged "$TMP/service.json" "$TAG" > "$TMP/tagged.out"
    REVISION=$(sed -n 's/^name=//p' "$TMP/tagged.out")
    TAG_URL=$(sed -n 's/^url=//p' "$TMP/tagged.out")
  fi

  say "15. Smoke test, the revision ($TAG_URL)"
  smoke "$TAG_URL" || die "$REVISION failed its smoke test and has no traffic: $PREVIOUS keeps serving"

  # deploy.yml moves no traffic to an image without history.pkl. Here the one serving is Terraform's placeholder,
  # which can't score at all, so known SHAs beat nothing; the canary is skipped for the same reason
  say "16. All traffic to $REVISION"
  [ "$HAS_HISTORY" = 1 ] || note "without history.pkl: known SHAs score, new pushes are refused"
  run gcloud run services update-traffic "$SERVICE" "${WHERE[@]}" --to-revisions "$REVISION=100" --quiet
fi

say "17. Smoke test, the service ($URL)"
smoke "$URL" || die "the service fails its smoke test. To go back: gcloud run services update-traffic $SERVICE --region $R --project $P --to-revisions <previous revision>=100"

DASHBOARD="<dashboard-url>"
[ "$DRY_RUN" = 1 ] || DASHBOARD=$(terraform -chdir="$TF" output -raw dashboard_url)
SHA=$(cfg smoke.sha)
say "Done: $URL"
cat <<EOF
   curl -s $URL/health
   curl -s -X POST $URL/score -H 'Content-Type: application/json' \\
        -d '{"repo": "apache/spark", "sha": "$SHA"}'
   Dashboard: $DASHBOARD
   Next steps (Model-Deployment/DEPLOY.md): the refresh job's image and history.pkl, Slack in Cloud Monitoring,
   and tearing it down with: Model-Deployment/bootstrap.sh $P --destroy
EOF
