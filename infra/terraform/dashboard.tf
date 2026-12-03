# S6, part 2 (PLAN §5 and §6): metrics from the D5 log lines, the endpoint's two SLOs, and the cost per 1,000 scores.
# They're charted on the one product dashboard (product.tf), whose top row carries the SLO and cost panel the expo asks
# for. Every bar and price is deploy.toml's ([service_alerts], [slo], [cost]).
# Cost: $0. Google doesn't bill dashboards or SLOs. The 5 log-based metrics are custom metrics of a few MiB a month,
# within the 150 MiB each billing account gets free.

locals {
  slo        = local.cfg.slo
  cost       = local.cfg.cost
  job_filter = "resource.type = \"cloud_run_job\" AND resource.labels.job_name = \"${local.job_name}\""
  requests   = "${local.revisions} AND metric.type = \"run.googleapis.com/request_count\""
  latencies  = "${local.revisions} AND metric.type = \"run.googleapis.com/request_latencies\""

  # One second of one service instance, and one request, at deploy.toml's [cost] list prices
  risk_memory_gib     = endswith(local.risk.memory, "Gi") ? tonumber(trimsuffix(local.risk.memory, "Gi")) : tonumber(trimsuffix(local.risk.memory, "Mi")) / 1024
  instance_second_usd = tonumber(local.risk.cpu) * local.cost.vcpu_second_usd + local.risk_memory_gib * local.cost.gib_second_usd
  request_usd         = local.cost.million_requests_usd / 1000000
}

# D5 lines as metrics: the service writes one per call (serve/app.py), the job one per step (refresh/job.py)

resource "google_logging_metric" "scores" {
  name        = "meridian_scores"
  description = "Scores the service answered (D5 event score, status 200), by model version"
  filter      = "${local.revisions} AND jsonPayload.event = \"score\" AND jsonPayload.status = 200"
  metric_descriptor {
    metric_kind = "DELTA"
    value_type  = "INT64"
    unit        = "1"
    labels {
      key        = "model_version"
      value_type = "STRING"
    }
  }
  label_extractors = {
    model_version = "EXTRACT(jsonPayload.model_version)"
  }

  depends_on = [google_project_service.api]
}

resource "google_logging_metric" "score_latency" {
  name            = "meridian_score_latency"
  description     = "The service's own time per answered score (D5 latency_ms), without the network or Cloud Run's queue"
  filter          = "${local.revisions} AND jsonPayload.event = \"score\" AND jsonPayload.status = 200"
  value_extractor = "EXTRACT(jsonPayload.latency_ms)"
  metric_descriptor {
    metric_kind = "DELTA"
    value_type  = "DISTRIBUTION"
    unit        = "ms"
  }
  bucket_options {
    exponential_buckets { # 1 ms to about 17 minutes
      num_finite_buckets = 20
      growth_factor      = 2
      scale              = 1
    }
  }

  depends_on = [google_project_service.api]
}

resource "google_logging_metric" "refresh_runs" {
  name        = "meridian_refresh_runs"
  description = "Refresh-job runs that ended (D5 step done, or a failed step), by outcome: ok, nothing new, failed"
  filter      = "${local.job_filter} AND jsonPayload.event = \"refresh\" AND (jsonPayload.step = \"done\" OR jsonPayload.outcome = \"failed\")"
  metric_descriptor {
    metric_kind = "DELTA"
    value_type  = "INT64"
    unit        = "1"
    labels {
      key        = "outcome"
      value_type = "STRING"
    }
  }
  label_extractors = {
    outcome = "EXTRACT(jsonPayload.outcome)"
  }

  depends_on = [google_project_service.api]
}

resource "google_logging_metric" "drift_checks" {
  name        = "meridian_drift_checks"
  description = "Drift checks in the refresh job (D5 event drift, S5's verdict), by retrain: true or false"
  filter      = "${local.job_filter} AND jsonPayload.event = \"drift\""
  metric_descriptor {
    metric_kind = "DELTA"
    value_type  = "INT64"
    unit        = "1"
    labels {
      key        = "retrain"
      value_type = "STRING"
    }
  }
  label_extractors = {
    retrain = "EXTRACT(jsonPayload.retrain)"
  }

  depends_on = [google_project_service.api]
}

# One line per feature per run (refresh/job.py's drift_psi): the PSI the drift check measured, so the dashboard shows how
# close each top feature is to deploy.toml's [drift] psi, not only the verdict
resource "google_logging_metric" "drift_psi" {
  name            = "meridian_drift_psi"
  description     = "PSI per feature at each refresh's drift check (D5 event drift_psi), by feature"
  filter          = "${local.job_filter} AND jsonPayload.event = \"drift_psi\""
  value_extractor = "EXTRACT(jsonPayload.psi)"
  metric_descriptor {
    metric_kind = "DELTA"
    value_type  = "DISTRIBUTION"
    unit        = "1"
    labels {
      key        = "feature"
      value_type = "STRING"
    }
  }
  label_extractors = {
    feature = "EXTRACT(jsonPayload.feature)"
  }
  bucket_options {
    linear_buckets { # 0 to 1 in steps of 0.01: a read is within 0.01 of the PSI; above 1 is far past any bar
      num_finite_buckets = 100
      width              = 0.01
      offset             = 0
    }
  }

  depends_on = [google_project_service.api]
}

# The endpoint as a service in Cloud Monitoring, so its SLOs have a home. Both count every request, the uptime
# check's /health included (Cloud Run's metrics can't tell paths apart), over the last window_days

resource "google_monitoring_custom_service" "risk" {
  service_id   = local.risk_name
  display_name = local.risk_name

  depends_on = [google_project_service.api]
}

# The error budget: requests that aren't 5xx
resource "google_monitoring_slo" "availability" {
  service             = google_monitoring_custom_service.risk.service_id
  slo_id              = "availability"
  display_name        = format("%.4g%% of requests aren't 5xx, rolling %d days", local.slo.availability_goal * 100, local.slo.window_days)
  goal                = local.slo.availability_goal
  rolling_period_days = local.slo.window_days

  request_based_sli {
    good_total_ratio {
      bad_service_filter   = "${local.requests} AND metric.labels.response_code_class = \"5xx\""
      total_service_filter = local.requests
    }
  }
}

# The latency budget: requests answered within p95_latency_s
resource "google_monitoring_slo" "latency" {
  service             = google_monitoring_custom_service.risk.service_id
  slo_id              = "latency"
  display_name        = format("%.4g%% of requests within %g s, rolling %d days", local.slo.latency_goal * 100, local.alerts.p95_latency_s, local.slo.window_days)
  goal                = local.slo.latency_goal
  rolling_period_days = local.slo.window_days

  request_based_sli {
    distribution_cut {
      distribution_filter = local.latencies
      range {
        max = local.alerts.p95_latency_s * 1000 # ms
      }
    }
  }
}

locals {
  budget = {
    error   = "select_slo_budget_fraction(\"${google_monitoring_slo.availability.name}\")"
    latency = "select_slo_budget_fraction(\"${google_monitoring_slo.latency.name}\")"
  }

  # Cost per 1,000 scores over the last window_days, in PromQL (Google's names: the first / becomes :, the rest _):
  # the service's billable instance seconds and its requests at list price, over the scores it answered
  slo_window = "${local.slo.window_days}d"
  promql = {
    billable = "run_googleapis_com:container_billable_instance_time{monitored_resource=\"cloud_run_revision\",service_name=\"${local.risk_name}\"}"
    requests = "run_googleapis_com:request_count{monitored_resource=\"cloud_run_revision\",service_name=\"${local.risk_name}\"}"
    scores   = "logging_googleapis_com:user_${google_logging_metric.scores.name}{monitored_resource=\"cloud_run_revision\",service_name=\"${local.risk_name}\"}"
  }
  cost_per_1000 = join("", [
    "1000 * (sum(increase(${local.promql.billable}[${local.slo_window}])) * ${format("%.10f", local.instance_second_usd)}",
    " + sum(increase(${local.promql.requests}[${local.slo_window}])) * ${format("%.10f", local.request_usd)})",
    " / sum(increase(${local.promql.scores}[${local.slo_window}]))",
  ])
  scores_in_window = "sum(increase(${local.promql.scores}[${local.slo_window}]))"

  bars = {
    error   = format("%.4g%%", local.alerts.error_rate * 100)
    latency = format("%g s", local.alerts.p95_latency_s)
    cold    = format("%g s", local.alerts.cold_start_s)
  }
}
