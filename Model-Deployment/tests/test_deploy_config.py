"""deploy.toml (contract D4): it parses, its names fit Google Cloud's rules, its thresholds are the plan's, phase 2's
copies of the same names agree with it, and the Terraform takes every name from it instead of typing it.

    python -m unittest discover -s Model-Deployment/tests -v
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

DEPLOY = Path(__file__).resolve().parents[1]
REPO = DEPLOY.parent
sys.path.insert(0, str(DEPLOY))
import deploy_config  # noqa: E402

TERRAFORM = REPO / "infra" / "terraform"
LABEL_LINE = re.compile(r'^\s*(resource|data|variable|output|provider|module|dynamic)\s+"[^"]*"(\s+"[^"]*")?\s*\{\s*$')


def run_names(cfg):
    return [cfg["services"]["risk"]["name"], cfg["services"]["views"]["name"], cfg["jobs"]["refresh"]["name"]]


class Names(unittest.TestCase):
    def setUp(self):
        self.cfg = deploy_config.load(use_env=False)

    def test_project_is_filled_in(self):
        for name in self.cfg["buckets"].values():
            self.assertNotIn("{project}", name)
            self.assertTrue(name.startswith(self.cfg["gcp"]["project"] + "-"))

    def test_another_project(self):
        cfg = deploy_config.load(project="fresh-project-123", use_env=False)
        self.assertEqual(cfg["gcp"]["project"], "fresh-project-123")
        self.assertEqual(cfg["gcp"]["team_project"], self.cfg["gcp"]["project"])
        self.assertEqual(cfg["buckets"]["monitor"], "fresh-project-123-meridian-monitor")
        self.assertIsNone(cfg["gcp"]["project_number"])  # deploy.toml knows only its own project's number

    def test_bucket_names_fit_for_any_project(self):
        # 3 to 63 characters, lowercase letters, digits and dashes, a letter or digit at each end, never "goog".
        # Project ids run 6 to 30 characters, so the longest one must still fit
        for project in (self.cfg["gcp"]["project"], "p" * 30):
            for name in deploy_config.load(project=project, use_env=False)["buckets"].values():
                self.assertRegex(name, r"^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$")
                self.assertNotIn("goog", name)

    def test_service_account_ids(self):
        for account in self.cfg["service_accounts"].values():
            self.assertRegex(account, r"^[a-z][a-z0-9-]{4,28}[a-z0-9]$")  # 6 to 30 characters
        self.assertEqual(len(set(self.cfg["service_accounts"].values())), len(self.cfg["service_accounts"]))

    def test_cloud_run_and_scheduler_names(self):
        for name in run_names(self.cfg):
            self.assertRegex(name, r"^[a-z]([-a-z0-9]{0,47}[a-z0-9])?$")  # up to 49 characters
        self.assertLessEqual(len(self.cfg["jobs"]["refresh"]["name"] + "-daily"), 500)

    def test_registry_image_and_secret_names(self):
        for name in (self.cfg["registry"]["models"], self.cfg["registry"]["images"]):
            self.assertRegex(name, r"^[a-z]([a-z0-9-]{0,61}[a-z0-9])?$")
        for name in self.cfg["images"].values():
            self.assertRegex(name, r"^[a-z0-9]+([._-][a-z0-9]+)*$")
        for name in self.cfg["secrets"].values():
            self.assertRegex(name, r"^[A-Za-z0-9_-]{1,255}$")

    def test_project_number(self):
        self.assertRegex(self.cfg["gcp"]["project_number"], r"^[0-9]{6,20}$")

    def test_schedule(self):
        self.assertEqual(len(self.cfg["schedule"]["cron"].split()), 5)
        self.assertIsInstance(self.cfg["schedule"]["paused"], bool)

    def test_the_plans_numbers(self):
        # PLAN §4 (the service), §5 (retrain thresholds) and §6 (pass bars), as signed off. Changing one is a PR
        # that changes the plan too
        keys = ("services", "drift", "decay", "service_alerts", "budget")
        risk, drift, decay, alerts, budget = (self.cfg[k] for k in keys)
        self.assertEqual((risk["risk"]["min_instances"], risk["risk"]["max_instances"], risk["risk"]["public"]),
                         (0, 2, True))
        self.assertGreater(risk["risk"]["max_request_kb"], 0)
        # the cap the service enforces is serve/app.py's MAX_BODY: deploy.toml says the same (REPORT §12, Dec 1)
        app = (Path(__file__).resolve().parents[1] / "serve" / "app.py").read_text(encoding="utf-8")
        self.assertIn(f"MAX_BODY = {risk['risk']['max_request_kb']} * 1024", app)
        self.assertEqual((drift["psi"], drift["dataset_share"], drift["window_days"]), (0.25, 0.5, 30))
        self.assertEqual((drift["reference"], drift["share_retrains"]), ("latest_year", False))
        self.assertEqual(drift["top_features"], ["la", "nf", "prior_bug_fixes", "nd", "ld"])
        self.assertEqual((decay["window"], decay["min_positives"], decay["min_paired_lower"],
                          decay["label_window_days"]), ("half", 100, 0.0, 365))
        self.assertNotIn("max_drop", decay)
        self.assertEqual((alerts["error_rate"], alerts["error_window_min"], alerts["p95_latency_s"],
                          alerts["cold_start_s"]), (0.01, 10, 2, 15))
        self.assertEqual((budget["amount_usd"], budget["alert_at"], budget["phase_target_usd"]),
                         (25, [0.5, 0.9, 1.0], 10))

    def test_the_budget_covers_the_phase(self):
        # Work starts Wed Nov 18, and the phase is due Mon Dec 7 (PLAN §11)
        start, end = (date.fromisoformat(self.cfg["budget"][k]) for k in ("start", "end"))
        self.assertLessEqual(start, date(2026, 11, 18))
        self.assertGreaterEqual(end, date(2026, 12, 7))

    def test_history_pkl_is_kept_away_from_the_names(self):
        # deploy.yml bakes history.pkl into the image, and the deploy account never reads the block's real names
        # (Aniket, Nov 22). iam.tf grants deploy only history.pkl's folder in this bucket
        self.assertNotEqual(self.cfg["serve_history"]["bucket"], "block")


class Derived(unittest.TestCase):
    def test_names_built_from_the_rest(self):
        cfg = deploy_config.load(use_env=False)
        d, project, region = cfg["derived"], cfg["gcp"]["project"], cfg["gcp"]["region"]
        self.assertEqual(d["service_accounts"]["deploy"], f"meridian-deploy@{project}.iam.gserviceaccount.com")
        self.assertEqual(d["images"]["risk"], f"{region}-docker.pkg.dev/{project}/meridian-images/risk")
        self.assertEqual(d["models_repo"], f"{region}-generic.pkg.dev/{project}/meridian-models")
        self.assertEqual(d["workload_identity_provider"],
                         f"projects/{cfg['gcp']['project_number']}/locations/global/workloadIdentityPools/github"
                         f"/providers/meridian")

    def test_another_project_needs_its_number(self):
        cfg = deploy_config.load(project="fresh-project-123", use_env=False)
        self.assertIsNone(cfg["derived"]["workload_identity_provider"])
        with self.assertRaises(KeyError):
            deploy_config.get(cfg, "derived.workload_identity_provider")
        cfg = deploy_config.load(project="fresh-project-123", project_number="123456789", use_env=False)
        self.assertTrue(cfg["derived"]["workload_identity_provider"].startswith("projects/123456789/"))


class InsideCloudRun(unittest.TestCase):
    def test_the_containers_project_comes_from_its_env(self):
        with mock.patch.dict(os.environ, {"MERIDIAN_DEPLOY_PROJECT": "fresh-project-123"}):
            self.assertEqual(deploy_config.load()["buckets"]["block"], "fresh-project-123-meridian-block")
            team = deploy_config.load(use_env=False)["gcp"]["project"]
            self.assertEqual(deploy_config.load(use_env=False)["gcp"]["project"], team)

    def test_terraform_never_reads_the_env(self):
        env = {**os.environ, "MERIDIAN_DEPLOY_PROJECT": "fresh-project-123"}
        r = subprocess.run([sys.executable, str(DEPLOY / "deploy_config.py"), "--terraform"],
                           input=json.dumps({"project": ""}), capture_output=True, text=True, env=env)
        cfg = json.loads(json.loads(r.stdout)["json"])
        self.assertEqual(cfg["gcp"]["project"], cfg["gcp"]["team_project"])


class Phase2AgreesWithIt(unittest.TestCase):
    """Phase 2's registry settings, model.yml's sign-in and its Slack secret predate deploy.toml. They must agree."""

    def setUp(self):
        self.cfg = deploy_config.load(use_env=False)

    def test_model_toml_registry(self):
        with open(REPO / "Model-Pipeline" / "model.toml", "rb") as f:
            reg = deploy_config.tomllib.load(f)["registry"]
        self.assertEqual((reg["project"], reg["location"], reg["repository"], reg["package"], reg["pointer"]),
                         (self.cfg["gcp"]["project"], self.cfg["gcp"]["region"], self.cfg["registry"]["models"],
                          self.cfg["registry"]["model_package"], self.cfg["registry"]["pointer_package"]))

    def test_model_yml_sign_in(self):
        text = (REPO / ".github" / "workflows" / "model.yml").read_text()
        provider = re.search(r"workload_identity_provider:\s*(\S+)", text).group(1)
        account = re.search(r"service_account:\s*(\S+)", text).group(1)
        self.assertEqual(provider, self.cfg["derived"]["workload_identity_provider"])
        self.assertEqual(account, self.cfg["derived"]["service_accounts"]["ci"])

    def test_the_slack_secret_has_d4s_name(self):
        # D4: MERIDIAN_SLACK_WEBHOOK in GitHub and in Secret Manager; model.yml reads the GitHub one
        name = self.cfg["secrets"]["slack_webhook"]
        self.assertEqual(name, "MERIDIAN_SLACK_WEBHOOK")
        self.assertIn("secrets." + name, (REPO / ".github" / "workflows" / "model.yml").read_text())


class Cli(unittest.TestCase):
    def cli(self, *args, stdin="", cwd=None):
        env = {k: v for k, v in os.environ.items() if k not in ("MERIDIAN_DEPLOY_PROJECT", "TF_DATA_DIR")}
        return subprocess.run([sys.executable, str(DEPLOY / "deploy_config.py"), *args], input=stdin,
                              capture_output=True, text=True, env=env, cwd=cwd)

    def workdir(self, bucket, kind="gcs"):
        # a directory whose Terraform state is `bucket`, the way `terraform init` records it
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d)
        (d / ".terraform").mkdir()
        backend = {"backend": {"type": kind, "config": {"bucket": bucket, "prefix": "terraform"}}}
        (d / ".terraform" / "terraform.tfstate").write_text(json.dumps(backend))
        return d

    def test_terraform_refuses_another_projects_state(self):
        # a fresh project's run left on the team's state stops before any plan, targeted or not
        team_state = deploy_config.load(use_env=False)["buckets"]["tfstate"]
        r = self.cli("--terraform", stdin=json.dumps({"project": "fresh-project-123"}), cwd=self.workdir(team_state))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("gs://fresh-project-123-tfstate", r.stderr)
        self.assertEqual(r.stdout, "")

    def test_terraform_runs_on_its_own_state(self):
        team_state = deploy_config.load(use_env=False)["buckets"]["tfstate"]
        for query, bucket, kind in (({"project": ""}, team_state, "gcs"),
                                    ({"project": "fresh-project-123"}, "fresh-project-123-tfstate", "gcs"),
                                    ({"project": "fresh-project-123"}, team_state, "local")):  # a local dry run
            r = self.cli("--terraform", stdin=json.dumps(query), cwd=self.workdir(bucket, kind))
            self.assertEqual(r.returncode, 0, r.stderr)

    def test_get_a_string(self):
        r = self.cli("--get", "services.risk.name")
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "meridian-risk"))

    def test_get_a_list_prints_json(self):
        r = self.cli("--get", "drift.top_features")
        self.assertEqual(json.loads(r.stdout), ["la", "nf", "prior_bug_fixes", "nd", "ld"])

    def test_get_a_derived_name(self):
        r = self.cli("--get", "derived.service_accounts.deploy")
        self.assertTrue(r.stdout.strip().startswith("meridian-deploy@"))

    def test_get_with_another_project(self):
        r = self.cli("--get", "buckets.block", "--project", "fresh-project-123")
        self.assertEqual(r.stdout.strip(), "fresh-project-123-meridian-block")

    def test_a_missing_key_fails_clearly(self):
        r = self.cli("--get", "services.nope.name")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("services.nope.name", r.stderr)

    def test_terraform_protocol(self):
        # Terraform's external data source sends its query on stdin and wants a map of strings back
        team = deploy_config.load(use_env=False)["gcp"]["project"]
        for query, project in (({"project": ""}, team), ({"project": "fresh-project-123"}, "fresh-project-123")):
            r = self.cli("--terraform", stdin=json.dumps(query))
            out = json.loads(r.stdout)
            self.assertEqual(list(out), ["json"])
            self.assertIsInstance(out["json"], str)
            cfg = json.loads(out["json"])
            self.assertEqual((cfg["gcp"]["project"], cfg["gcp"]["team_project"]), (project, team))
            self.assertEqual(cfg["buckets"]["cache"], f"{project}-meridian-cache")


class ServiceAlerts(unittest.TestCase):
    """S6 (monitoring.tf): every alert threshold comes from [service_alerts], within Google's limits."""

    def setUp(self):
        self.cfg = deploy_config.load(use_env=False)
        self.alerts = self.cfg["service_alerts"]
        self.tf = (TERRAFORM / "monitoring.tf").read_text()

    def test_monitoring_tf_reads_each_threshold(self):
        # The assignments themselves, so a number typed into the .tf file fails here. cold_start_s is a dashboard
        # chart (Wed), not an alert
        for pattern in (r"threshold_value\s*=\s*local\.alerts\.error_rate\n",
                        r"threshold_value\s*=\s*local\.alerts\.p95_latency_s \* 1000\s",
                        r'window\s*=\s*"\$\{local\.alerts\.error_window_min \* 60\}s"',
                        r'period\s*=\s*"\$\{local\.alerts\.uptime_period_s\}s"',
                        r"selected_regions\s*=\s*local\.alerts\.uptime_regions\n"):
            self.assertRegex(self.tf, pattern)
        # the 5xx alert (both halves of its ratio), the p95 alert and the job alert all use that window
        self.assertEqual(len(re.findall(r"alignment_period\s*=\s*local\.window\n", self.tf)), 4)

    def test_the_sparse_alerts_close_so_the_next_failure_pages(self):
        # Google keeps an incident open 7 days once its data stops, unless no data counts as resolved, which it
        # honours only with a duration of at least 60 s
        for name in ("errors", "slow", "job_failed"):
            block = self.tf.split(f'resource "google_monitoring_alert_policy" "{name}"', 1)[1].split("\nresource ")[0]
            self.assertRegex(block, r'evaluation_missing_data\s*=\s*"EVALUATION_MISSING_DATA_INACTIVE"', name)
            self.assertRegex(block, r'duration\s*=\s*"60s"', name)
            self.assertRegex(block, r'auto_close\s*=\s*"1800s"', name)

    def test_the_uptime_check_fits_googles_limits(self):
        # Google: a period of 1, 5, 10 or 15 minutes, a timeout of at most 60 s and within it, at least 3 locations
        period = self.alerts["uptime_period_s"]
        self.assertIn(period, (60, 300, 600, 900))
        for service in ("risk", "views"):
            self.assertLessEqual(self.cfg["services"][service]["timeout_s"], min(60, period), service)
        regions = set(self.alerts["uptime_regions"])
        self.assertLessEqual(regions, {"USA", "USA_OREGON", "USA_IOWA", "USA_VIRGINIA", "EUROPE", "SOUTH_AMERICA",
                                       "ASIA_PACIFIC"})
        self.assertGreaterEqual(len(regions), 3)

    def test_every_alert_pages_the_channels(self):
        # each policy pages local.alert_channels, never a list of its own: an empty one would page nobody
        self.assertEqual(len(re.findall(r'^resource "google_monitoring_alert_policy"', self.tf, re.M)), 6)
        self.assertEqual(len(re.findall(r"notification_channels\s*=\s*local\.alert_channels\n", self.tf)), 6)

    def test_the_website_has_its_own_uptime_check_and_alert(self):
        # views.yml's smoke test's call, which needs the block; its answer must be the real block's, never the
        # fixture's (views.py's meta.data), and not tied to the run_id: a change of block applies before views.yml
        # ships it, so a run_id match would page in between
        check = self.tf.split('resource "google_monitoring_uptime_check_config" "views"', 1)[1].split("\nresource ")[0]
        self.assertRegex(check, r'path\s*=\s*"/api/home"')
        self.assertIn('caller(url, "/api/home"', (DEPLOY / "views_smoke.py").read_text(encoding="utf-8"))
        self.assertRegex(check, r'content\s*=\s*"\\"data\\": \\"real\\""')
        views = (REPO / "Data-Pipeline" / "meridian" / "views.py").read_text(encoding="utf-8")
        self.assertIn('"data": "fixture" if self.fixture else "real"', views)
        self.assertNotIn("run_id", check)
        self.assertRegex(check, r'timeout\s*=\s*"\$\{local\.views\.timeout_s\}s"')
        self.assertIn('trimprefix(google_cloud_run_v2_service.views.uri, "https://")', check)
        # its alert reads only that check, so the endpoint's /health can't hide a broken website, and it fires the way
        # the endpoint's does (2 or more regions)
        alert = self.tf.split('resource "google_monitoring_alert_policy" "views_down"', 1)[1].split("\nresource ")[0]
        self.assertIn("google_monitoring_uptime_check_config.views.uptime_check_id", alert)
        self.assertNotIn("google_monitoring_uptime_check_config.health", alert)

        def condition(name):
            block = self.tf.split(f'resource "google_monitoring_alert_policy" "{name}"', 1)[1].split("\nresource ")[0]
            return re.search(r"condition_threshold \{.*?\n    \}", block, re.S).group(0)
        self.assertEqual(condition("views_down").replace("config.views.", "config.health."), condition("down"))

    def test_the_drift_alert_matches_the_jobs_log_line(self):
        # D5: the refresh job logs event "drift" with D2's retrain flag; the log-based alert matches both fields
        job = (DEPLOY / "refresh" / "job.py").read_text()
        self.assertRegex(job, r'self\.event\(\s*"drift"[^)]*event="drift"[^)]*retrain=')
        self.assertIn('jsonPayload.event = \\"drift\\"', self.tf)
        self.assertIn("jsonPayload.retrain = true", self.tf)


class SloAndCostPanel(unittest.TestCase):
    """S6, part 2 (dashboard.tf): the SLOs are the plan's bars, the cost panel reads deploy.toml's list prices, and the
    log-based metrics match the D5 lines the service and the job write. product.tf's one dashboard charts them."""

    def setUp(self):
        self.cfg = deploy_config.load(use_env=False)
        self.tf = (TERRAFORM / "dashboard.tf").read_text()

    def test_the_slos_are_the_plans_bars(self):
        slo, alerts = self.cfg["slo"], self.cfg["service_alerts"]
        self.assertAlmostEqual(slo["availability_goal"], 1 - alerts["error_rate"])   # the 5xx alert's 1% as a budget
        self.assertEqual(slo["latency_goal"], 0.95)                                    # the 95 in p95_latency_s
        self.assertTrue(1 <= slo["window_days"] <= 30, "Google's rolling windows are 1 to 30 days")
        for pattern in (r"goal\s*=\s*local\.slo\.availability_goal\n", r"goal\s*=\s*local\.slo\.latency_goal\n",
                        r"max = local\.alerts\.p95_latency_s \* 1000\s"):
            self.assertRegex(self.tf, pattern)
        self.assertEqual(len(re.findall(r"rolling_period_days\s*=\s*local\.slo\.window_days\n", self.tf)), 2)

    def test_the_cost_panel_and_the_lines_read_deploy_toml(self):
        cost = self.cfg["cost"]
        self.assertEqual(set(cost), {"vcpu_second_usd", "gib_second_usd", "million_requests_usd"})
        self.assertTrue(all(0 < v < 1 for v in cost.values()))
        for key in cost:
            self.assertIn(f"local.cost.{key}", self.tf)
        # the service's size comes from [services.risk]; the charts' lines are ProductDashboard's
        self.assertIn("tonumber(local.risk.cpu) * local.cost.vcpu_second_usd", self.tf)

    def test_the_log_metrics_match_the_d5_lines(self):
        app = (DEPLOY / "serve" / "app.py").read_text()
        job = (DEPLOY / "refresh" / "job.py").read_text()
        # the service: a "score" line with its status and model version, the job: "refresh" lines with a step and an
        # outcome, a failed step with outcome "failed", and S5's "drift" line with its retrain verdict
        self.assertRegex(app, r'log\(event="score", status=status, model_version=scorer\.version')
        self.assertRegex(job, r'def event\(self, step, ms, event="refresh"')
        self.assertRegex(job, r'self\.event\("done", [^\n]*outcome=')
        self.assertRegex(job, r'severity="ERROR", outcome="failed"')
        self.assertRegex(job, r'self\.event\(\s*"drift"[^)]*event="drift"[^)]*retrain=')
        self.assertRegex(job, r'self\.event\("drift", 0, event="drift_psi"[^)]*feature=feature, psi=psi\)')
        for match in ('jsonPayload.event = \\"score\\" AND jsonPayload.status = 200',
                      'jsonPayload.step = \\"done\\" OR jsonPayload.outcome = \\"failed\\"',
                      'jsonPayload.event = \\"drift\\"', 'jsonPayload.event = \\"drift_psi\\"',
                      "EXTRACT(jsonPayload.psi)", "EXTRACT(jsonPayload.feature)", "EXTRACT(jsonPayload.model_version)",
                      "EXTRACT(jsonPayload.outcome)", "EXTRACT(jsonPayload.retrain)",
                      "EXTRACT(jsonPayload.latency_ms)"):
            self.assertIn(match, self.tf)

    def test_there_is_one_dashboard(self):
        dashboards = [f.name for f in TERRAFORM.glob("*.tf")
                      if 'resource "google_monitoring_dashboard"' in f.read_text(encoding="utf-8")]
        self.assertEqual(dashboards, ["product.tf"])


class ProductDashboard(unittest.TestCase):
    """product.tf: the one dashboard for the whole product (the website, scoring, data, drift, Airflow, the SLOs and
    cost), its bars from deploy.toml, every alert's incidents on it, and the detail in collapsed groups."""

    def setUp(self):
        self.tf = (TERRAFORM / "product.tf").read_text(encoding="utf-8")
        self.monitoring = (TERRAFORM / "monitoring.tf").read_text(encoding="utf-8")

    def test_it_covers_every_part_of_the_product(self):
        for name in ("local.site_name", "local.risk_name", "local.job_filter", "local.airflow.name",
                     "google_monitoring_uptime_check_config.views", "google_monitoring_uptime_check_config.health",
                     "google_logging_metric.refresh_runs", "google_logging_metric.drift_checks",
                     "run.googleapis.com/container/startup_latencies", "compute.googleapis.com/instance/uptime",
                     "google_logging_metric.drift_psi", "local.budget.error", "local.cost_per_1000"):
            self.assertIn(name, self.tf)

    def test_the_top_rows_fit_on_a_screen_and_the_rest_is_collapsed(self):
        tiles = [tuple(int(v) for v in t) for t in
                 re.findall(r"\{ x = (\d+), y = (\d+), w = (\d+), h = (\d+), widget = ", self.tf)]
        groups = [(y, y + h) for x, y, w, h in tiles
                  if re.search(rf"\{{ x = {x}, y = {y}, w = {w}, h = {h}, widget = local\.group\.", self.tf)]
        self.assertEqual(len(groups), 3)
        self.assertIn("collapsibleGroup = { collapsed = true }", self.tf)
        top = [t for t in tiles if t[1] < groups[0][0]]
        self.assertLessEqual(len(top), 12)               # the page you see without opening anything
        for x, y, w, h in tiles:
            self.assertLessEqual(x + w, 48)
            if y >= groups[0][0]:                        # every detail tile sits inside one group
                self.assertTrue(any(a <= y and y + h <= b for a, b in groups), (x, y, w, h))

    def test_drift_is_on_top_with_deploy_tomls_bar(self):
        self.assertIn("local.drift.top_features", self.tf)
        self.assertIn("value = local.drift.psi", self.tf)

    def test_the_incident_list_has_every_alert(self):
        policies = set(re.findall(r'resource "google_monitoring_alert_policy" "(\w+)"', self.monitoring))
        listed = set(re.findall(r"google_monitoring_alert_policy\.(\w+)", self.tf))
        self.assertTrue(policies)
        self.assertEqual(policies, listed)
        self.assertIn('regex("alertPolicies/[^/]+$", p.name)', self.tf)

    def test_the_bars_come_from_deploy_toml(self):
        for line in ("local.alerts.p95_latency_s * 1000", "local.views.timeout_s * 1000",
                     "local.alerts.cold_start_s * 1000", "value = local.alerts.error_rate",
                     "local.cfg.warm.instances > 0 ?"):
            self.assertIn(line, self.tf)
        self.assertNotRegex(self.tf, r"label = [^,]+, value = \d")   # no chart line typed in

    def test_the_run_time_metric_reads_the_jobs_done_line(self):
        job = (DEPLOY / "refresh" / "job.py").read_text(encoding="utf-8")
        self.assertRegex(job, r'self\.event\("done", int\(\(time\.monotonic\(\) - started\) \* 1000\)')
        self.assertIn('jsonPayload.step = \\"done\\"', self.tf)
        self.assertIn("EXTRACT(jsonPayload.latency_ms)", self.tf)

    def test_tiles_leave_out_zero_positions_and_the_guard_holds_it(self):
        self.assertIn("{ for k, v in { xPos = t.x, yPos = t.y } : k => v if v > 0 }", self.tf)
        guard = (TERRAFORM / "guard.tf").read_text(encoding="utf-8")
        for r in ("google_monitoring_dashboard.product", "google_logging_metric.refresh_duration"):
            self.assertIn(r, guard)


class TeamGuard(unittest.TestCase):
    """guard.tf: on the team's project, a destroy, a run pointed at another project, or a replacement of CI's sign-in
    stops at the guard before anything goes."""

    def setUp(self):
        self.guard = (TERRAFORM / "guard.tf").read_text()

    def listed(self, name):
        # the entries of `name = [...]`, closed by a line of its own, comments stripped
        m = re.search(rf"^\s*{name}\s*=\s*\[\n(.*?)^\s*\]", self.guard, re.M | re.S)
        self.assertIsNotNone(m, f"guard.tf has no {name}")
        body = "\n".join(line.split("#", 1)[0] for line in m.group(1).splitlines())
        return {entry.strip() for entry in body.split(",") if entry.strip()}

    def test_every_resource_waits_for_the_guard(self):
        # exactly the resources in the .tf files: one left out could be deleted around the guard
        resources = {f"{kind}.{name}" for tf in TERRAFORM.glob("*.tf")
                     for kind, name in re.findall(r'^resource\s+"([^"]+)"\s+"([^"]+)"', tf.read_text(), re.M)}
        resources.discard("terraform_data.team_guard")
        self.assertGreater(len(resources), 20)
        self.assertEqual(self.listed("depends_on"), resources)

    def test_what_cant_be_rebuilt_stops_at_the_guard(self):
        self.assertEqual(self.listed("replace_triggered_by"), {
            "google_iam_workload_identity_pool.github.id", "google_iam_workload_identity_pool_provider.github.id",
            'google_service_account.sa["ci"].id', 'google_service_account_iam_member.github["ci"].id',
            'google_artifact_registry_repository_iam_member.models["ci"].id',
            "google_artifact_registry_repository.models.id", 'google_storage_bucket.data["block"].id',
            'google_storage_bucket.data["monitor"].id', 'google_storage_bucket.data["cache"].id'})
        self.assertRegex(self.guard, r"triggers_replace\s*=\s*local\.project\n")   # a run pointed at another project

    def test_the_guard_refuses_on_the_team_project(self):
        # the part that refuses: a destroy-time command that fails while armed, and no `on_failure` to swallow it
        self.assertRegex(self.guard, r"input\s*=\s*length\(local\.adopt\) > 0 && !var\.allow_team_destroy")
        self.assertRegex(self.guard, r"when\s*=\s*destroy\n")
        self.assertRegex(self.guard, r'command\s*=\s*self\.input \? "[^"]*&& exit 1" : "exit 0"\n')
        self.assertNotIn("on_failure", self.guard)


class TerraformReadsDeployToml(unittest.TestCase):
    def test_no_name_is_typed_into_a_tf_file(self):
        # Comments may mention a name, and block labels (resource "…" "github") are Terraform's own names; every
        # value must come from deploy.toml (local.cfg)
        cfg = deploy_config.load(use_env=False)
        names = {*run_names(cfg), *cfg["service_accounts"].values(), cfg["registry"]["models"],
                 cfg["registry"]["images"], *cfg["secrets"].values(), *cfg["buckets"].values(),
                 cfg["workload_identity"]["pool"], cfg["workload_identity"]["provider"], cfg["gcp"]["project"],
                 cfg["gcp"]["project_number"], cfg["gcp"]["region"], cfg["github"]["repository"],
                 cfg["budget"]["start"], cfg["budget"]["end"]}
        files = sorted(TERRAFORM.glob("*.tf"))
        self.assertTrue(files, "no .tf files found")
        for tf in files:
            if tf.name.endswith("_override.tf"):
                continue
            code = "\n".join(line.split("#", 1)[0] for line in tf.read_text().splitlines()
                             if not LABEL_LINE.match(line))
            for name in names:
                self.assertNotIn(f'"{name}"', code, f"{tf.name} types {name!r}: read it from deploy.toml")


class People(unittest.TestCase):
    """iam.tf: whoever deploys the refresh job by hand (refresh_developers in terraform.tfvars) gets that job and what
    deploying it needs, never the project or the service, and their emails never reach git."""

    def blocks(self, kind):
        # each `resource "<kind>" "<name>" {...}` in the .tf files: {name: body}
        return {name: body for tf in TERRAFORM.glob("*.tf")
                for name, body in re.findall(rf'^resource "{kind}" "([^"]+)" \{{\n(.*?)^\}}', tf.read_text(),
                                             re.M | re.S)}

    def test_project_wide_roles_only_read_logs_or_write_metrics(self):
        # a project-wide run.developer would let the people on the list change meridian-risk too. The one other
        # project-wide grant is the Airflow VM's schedule: start and stop, to Compute Engine's own service agent
        # (AirflowVm.test_the_schedule_may_only_start_and_stop)
        grants = self.blocks("google_project_iam_member")
        window = grants.pop("airflow_window")
        roles = sorted(re.search(r'role\s*=\s*"([^"]+)"', body).group(1) for body in grants.values())
        self.assertEqual(roles, ["roles/logging.viewer", "roles/monitoring.metricWriter"])
        self.assertRegex(window, r"role\s*=\s*google_project_iam_custom_role\.airflow_window\.name\n")

    def test_people_get_the_job_its_account_the_images_and_the_cache(self):
        on = {"google_cloud_run_v2_job_iam_member": ("roles/run.developer", "google_cloud_run_v2_job.refresh.name"),
              "google_service_account_iam_member": ("roles/iam.serviceAccountUser",
                                                    'google_service_account.sa["refresh"]'),
              "google_artifact_registry_repository_iam_member": ("roles/artifactregistry.writer",
                                                                 "google_artifact_registry_repository.images.name"),
              "google_storage_bucket_iam_member": ("roles/storage.objectViewer", 'google_storage_bucket.data["cache"]'),
              "google_project_iam_member": ("roles/logging.viewer", "local.project"),
              "google_secret_manager_secret_iam_member": ("roles/secretmanager.secretVersionAdder",
                                                          "google_secret_manager_secret.secret[")}
        for kind, (role, resource) in on.items():
            body = self.blocks(kind).get("refresh_developers")
            self.assertIsNotNone(body, f"iam.tf has no {kind} for refresh_developers")
            self.assertRegex(body, rf'role\s*=\s*"{re.escape(role)}"\n', kind)
            self.assertIn(resource, body, kind)
        # those six grants are the only ones the list gets
        code = "\n".join(tf.read_text() for tf in TERRAFORM.glob("*.tf"))
        self.assertEqual(len(re.findall(r"local\.refresh_developers\b", code)), 6)

    def test_emails_stay_out_of_git(self):
        # terraform.tfvars holds them, and git ignores it; the files git keeps name example.com only
        self.assertRegex((TERRAFORM / ".gitignore").read_text(), r"(?m)^terraform\.tfvars$")
        for f in [*TERRAFORM.glob("*.tf"), TERRAFORM / "terraform.tfvars.example"]:
            for email in re.findall(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", f.read_text()):
                self.assertTrue(email.endswith("@example.com"), f"{f.name} has an email in it: {email}")


class Views(unittest.TestCase):
    """views.tf, from deploy.toml [services.views]: the website (S9, S11). Public like the endpoint, at most 2
    instances, running as its own account, which reads only what the site needs. Plus the expo's warm switch."""

    def setUp(self):
        self.cfg = deploy_config.load(use_env=False)
        self.v = self.cfg["services"]["views"]
        # comments stripped, so a commented-out line never counts
        self.code = {tf.name: "\n".join(line.split("#", 1)[0] for line in tf.read_text().splitlines())
                     for tf in TERRAFORM.glob("*.tf")}
        self.blocks = {(kind, name): body for text in self.code.values()
                       for kind, name, body in re.findall(r'^resource "([^"]+)" "([^"]+)" \{\n(.*?)^\}', text,
                                                          re.M | re.S)}

    def block(self, file, kind, name):
        found = re.search(rf'^resource "{kind}" "{name}" \{{\n(.*?)^\}}', self.code[file], re.M | re.S)
        self.assertIsNotNone(found, f'{file} has no resource "{kind}" "{name}"')
        return found.group(1)

    def test_public_with_at_most_two_instances_and_deploys_own_the_rest(self):
        self.assertEqual((self.v["min_instances"], self.v["max_instances"], self.v["public"]), (0, 2, True))
        self.assertRegex(self.block("views.tf", "google_cloud_run_v2_service_iam_member", "views_public"),
                         r'member\s*=\s*"allUsers"\n')
        body = self.block("views.tf", "google_cloud_run_v2_service", "views")
        self.assertRegex(body, r'service_account\s*=\s*google_service_account\.sa\["views"\]\.email\n')
        # views.yml's image, its two variables (MERIDIAN_RUN_ID, MERIDIAN_BLOCK_URI) and traffic stay
        for ignored in ("traffic", "template[0].containers[0].image", "template[0].containers[0].env"):
            self.assertRegex(body, rf"\n\s*{re.escape(ignored)},\n")

    def test_its_account_reads_only_what_the_site_needs(self):
        # its block (deploy.toml block_object, that one object), the monitor bucket's reports and meridian-risk
        # (the system panel)
        mine = {name: body for (kind, name), body in self.blocks.items()
                if re.search(r'member\s*=\s*local\.sa(\.views|\["views"\])\n', body)}
        # and the data pipeline job's last run (the sidebar's data line): read only, never run.invoker
        self.assertEqual(set(mine), {"views_reads_block", "views_reads_reports", "views_reads_risk",
                                     "views_reads_refresh"})
        self.assertRegex(mine["views_reads_refresh"], r'role\s*=\s*"roles/run\.viewer"\n')
        self.assertTrue(self.v["block_object"].startswith("blocks/"))
        # exactly that object, as applied Nov 29: never a prefix, so no other block (real names) is readable
        self.assertIn('resource.name == \\"projects/_/buckets/${google_storage_bucket.data["block"].name}'
                      '/objects/${local.views.block_object}\\""', mine["views_reads_block"])
        self.assertNotIn("startsWith", mine["views_reads_block"])
        self.assertRegex(mine["views_reads_block"], r'role\s*=\s*"roles/storage\.objectViewer"\n')
        self.assertRegex(mine["views_reads_risk"], r'role\s*=\s*"roles/run\.viewer"\n')
        for body in mine.values():   # never the cache bucket (names, emails)
            self.assertNotIn('data["cache"]', body)

    def test_only_the_two_services_are_public_and_only_to_call_them(self):
        # allUsers may call the website and meridian-risk (run.invoker), nothing more: no public bucket, no public
        # read of a service's settings, never allAuthenticatedUsers
        public = {(kind, name): body for (kind, name), body in self.blocks.items()
                  if re.search(r'"all(Users|AuthenticatedUsers)"', body)}
        self.assertEqual(set(public), {("google_cloud_run_v2_service_iam_member", "views_public"),
                                       ("google_cloud_run_v2_service_iam_member", "public")})
        for body in public.values():
            self.assertRegex(body, r'role\s*=\s*"roles/run\.invoker"\n')
            self.assertRegex(body, r'member\s*=\s*"allUsers"\n')
        # ingress stays open only because there is no load balancer in front (Cloud Armor would need one)
        self.assertRegex(self.block("views.tf", "google_cloud_run_v2_service", "views"),
                         r'ingress\s*=\s*"INGRESS_TRAFFIC_ALL"\n')

    def test_no_secret_reaches_the_website(self):
        # the public site holds no secret: none in its env, no secret volume, no grant on a secret to its account
        body = self.block("views.tf", "google_cloud_run_v2_service", "views")
        for word in ("secret", "volumes", "volume_mounts"):
            self.assertNotIn(word, body)
        for (kind, _), grant in self.blocks.items():
            if kind.startswith("google_secret_manager"):
                self.assertNotRegex(grant, r"local\.sa(\.views|\[\"views\"\])")

    def test_the_website_runs_as_a_user_not_root(self):
        users = [x for x in (DEPLOY / "views" / "Dockerfile").read_text().splitlines() if x.startswith("USER ")]
        self.assertEqual(len(users), 1)
        self.assertNotIn(users[0].split()[1], ("root", "0"))

    def test_one_switch_keeps_both_services_warm_without_a_new_revision(self):
        # EXPO.md: one warm instance of each from the evening of Dec 7 to Dec 8, 2 PM. Service-level, outside the
        # template: a template change makes a revision that deploys never send traffic to, so it would warm nothing
        self.assertIn(self.cfg["warm"]["instances"], (0, 1))
        for file, name in (("run.tf", "risk"), ("views.tf", "views")):
            outside = self.block(file, "google_cloud_run_v2_service", name).split("\n  template {", 1)[0]
            self.assertRegex(outside, r"\n  scaling \{\n\s*min_instance_count\s*=\s*"
                                      r"local\.cfg\.warm\.instances\n", name)


class AirflowVm(unittest.TestCase):
    """airflow.tf and deploy.toml [airflow]: a private VM, on in a window around the DAGs, writing only its folder."""

    def setUp(self):
        self.cfg = deploy_config.load(use_env=False)
        self.a = self.cfg["airflow"]
        self.tf = (TERRAFORM / "airflow.tf").read_text()
        self.code = "\n".join(line.split("#", 1)[0] for line in self.tf.splitlines())

    @staticmethod
    def minutes(cron):   # "M H * * *" -> minutes after midnight
        m, h = cron.split()[:2]
        return int(h) * 60 + int(m)

    def dag_schedules(self):
        import tomllib
        with open(REPO / "Data-Pipeline" / "settings.toml", "rb") as f:
            dags = tomllib.load(f)["dags"]
        return {name: d["schedule"] for name, d in dags.items() if d.get("schedule")}

    def test_the_start_trusts_its_repo_and_leaves_the_rebuild_to_a_person(self):
        # Nov 29: AIRFLOW_UID owns the repo after the first start, and git refuses a repo another user owns, so each
        # git call on it trusts that one folder. The rebuild's first unpause starts a catch-up run at once, with nothing
        # to redo before the first publish: only the update DAG is unpaused, tried until the scheduler has its row
        script = (TERRAFORM / "airflow-startup.sh.tftpl").read_text()
        code = "\n".join(line for line in script.splitlines() if not line.lstrip().startswith("#"))
        self.assertIn('git_repo() { git -c safe.directory="$REPO" -C "$REPO" "$@"; }', code)
        self.assertEqual(re.findall(r"\bgit (?!clone\b|-c safe\.directory)\S+", code), [])
        self.assertNotIn("meridian_rebuild", code)
        self.assertRegex(code, r"if docker compose exec -T airflow-scheduler airflow dags unpause meridian_update "
                               r">/dev/null 2>&1; then\n")

    def test_the_window_holds_every_dag_start(self):
        start, stop = self.minutes(self.a["window_start"]), self.minutes(self.a["window_stop"])
        self.assertEqual(self.a["time_zone"], "Etc/UTC")   # settings.toml's schedules are UTC
        for name, cron in self.dag_schedules().items():
            self.assertTrue(start < self.minutes(cron) < stop, f"[dags.{name}] {cron} is outside the window")

    def test_it_writes_only_its_folder_never_the_jobs_pointer(self):
        prefix = self.a["publish_prefix"]
        self.assertTrue(prefix.endswith("/") and prefix not in ("/", ""))
        self.assertFalse("latest.json".startswith(prefix))
        self.assertIn("publish_prefix", self.code)
        self.assertIn("objects/${local.airflow.publish_prefix}", self.code)

    def test_no_public_ip_and_ssh_from_iap_only(self):
        self.assertNotIn("access_config", self.code)
        self.assertIn('"35.235.240.0/20"', self.code)
        self.assertNotIn("0.0.0.0/0", self.code)
        self.assertIn('ports    = ["22"]', self.code)
        self.assertIn('enable-oslogin = "TRUE"', self.code)

    def test_its_secrets_are_its_own(self):
        own = {self.a["admin_password_secret"], self.a["db_password_secret"]}
        self.assertFalse(own & set(self.cfg["secrets"].values()), "the refresh job would read the Airflow logins")
        for name in own:
            self.assertNotIn(f'"{name}"', self.code)   # read from deploy.toml, never typed

    def test_enough_memory_for_szz(self):
        self.assertIn(self.a["machine_type"], {"e2-standard-2", "e2-standard-4", "e2-highmem-2"})

    def block(self, kind, name):
        # comments stripped (self.code), so a commented-out line never counts
        found = re.search(rf'^resource "{kind}" "{name}" \{{\n(.*?)^\}}', self.code, re.M | re.S)
        self.assertIsNotNone(found, f'airflow.tf has no resource "{kind}" "{name}"')
        return found.group(1)

    def test_people_get_the_vm_not_the_project(self):
        # airflow.tf's one project-wide grant is the schedule's, to Compute Engine's service agent, never a person
        self.assertEqual(re.findall(r'^resource "google_project_iam_member" "([^"]+)"', self.tf, re.M),
                         ["airflow_window"])
        self.assertRegex(self.block("google_project_iam_member", "airflow_window"),
                         r'member\s*=\s*"serviceAccount:service-\$\{local\.project_number\}'
                         r'@compute-system\.iam\.gserviceaccount\.com"\n')

    def test_the_schedule_may_only_start_and_stop(self):
        # Google checks the service agent's start and stop when it makes a VM with the schedule attached, so the grant
        # is on the project and the VM waits for it: a grant on the VM could only come after the VM
        self.assertRegex(self.block("google_project_iam_custom_role", "airflow_window"),
                         r'permissions\s*=\s*\["compute\.instances\.start", "compute\.instances\.stop"\]\n')
        self.assertRegex(self.block("google_compute_instance", "airflow"),
                         r"depends_on\s*=\s*\[[^\]]*\bgoogle_project_iam_member\.airflow_window\b")
        self.assertNotIn('resource "google_compute_instance_iam_member" "airflow_window"', self.tf)


if __name__ == "__main__":
    unittest.main()
