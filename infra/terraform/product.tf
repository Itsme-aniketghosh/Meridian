# The one dashboard for the whole product (`terraform output dashboard_url`): the website (meridian-views), scoring
# (meridian-risk), the data (the nightly refresh), the model (drift), the Airflow VM, the SLOs, cost, and every alert.
# What you need in 10 seconds is on top; the detail is in three groups below, collapsed until you open one.
# Every line is a deploy.toml number; none is typed here.
# Cost: $0. Google doesn't bill dashboards. The log-based metrics are a few KiB a month, within the free 150 MiB.

locals {
  site_revisions = "resource.type = \"cloud_run_revision\" AND resource.labels.service_name = \"${local.site_name}\""
  site_requests  = "${local.site_revisions} AND metric.type = \"run.googleapis.com/request_count\""
  site_latencies = "${local.site_revisions} AND metric.type = \"run.googleapis.com/request_latencies\""
  both_services  = "resource.type = \"cloud_run_revision\" AND resource.labels.service_name = one_of(\"${local.site_name}\", \"${local.risk_name}\")"
  refresh_ok     = "logging_googleapis_com:user_${google_logging_metric.refresh_runs.name}{monitored_resource=\"cloud_run_job\",outcome=~\"ok|nothing new\"}"
  fresh_hours    = 26 # the refresh runs daily at 03:00 UTC: one missed night and this reads 0
  drift          = local.cfg.drift
  top_psi        = "resource.type = \"cloud_run_job\" AND metric.type = \"logging.googleapis.com/user/${google_logging_metric.drift_psi.name}\" AND metric.labels.feature = one_of(${join(", ", [for f in local.drift.top_features : "\"${f}\""])})"

  uptime_by_check = { for k, id in {
    website = google_monitoring_uptime_check_config.views.uptime_check_id
    scoring = google_monitoring_uptime_check_config.health.uptime_check_id
    } : k => {
    filter      = "resource.type = \"uptime_url\" AND metric.type = \"monitoring.googleapis.com/uptime_check/check_passed\" AND metric.labels.check_id = \"${id}\""
    aggregation = { alignmentPeriod = "${local.alerts.uptime_period_s}s", perSeriesAligner = "ALIGN_FRACTION_TRUE", crossSeriesReducer = "REDUCE_MEAN" }
  } }
  up_card = { thresholds = [{ value = 0.99, color = "YELLOW", direction = "BELOW" }, { value = 0.5, color = "RED", direction = "BELOW" }] }

  # p50 and p95 of a Cloud Run distribution metric, one line each, with deploy.toml's bar as a threshold
  pct_chart = { for k, v in {
    site_latency  = [local.site_latencies, "60s", "alert-level bar: p95 ${local.bars.latency}", local.alerts.p95_latency_s * 1000]
    site_cold     = ["${local.site_revisions} AND metric.type = \"run.googleapis.com/container/startup_latencies\"", "3600s", "the uptime check's timeout: ${local.views.timeout_s} s", local.views.timeout_s * 1000]
    score_latency = [local.latencies, "60s", "alert: p95 ${local.bars.latency}", local.alerts.p95_latency_s * 1000]
    score_cold    = ["${local.revisions} AND metric.type = \"run.googleapis.com/container/startup_latencies\"", "3600s", "bar: ${local.bars.cold}", local.alerts.cold_start_s * 1000]
    } : k => {
    chartOptions = { mode = "COLOR" }
    dataSets = [for p in [50, 95] : {
      legendTemplate  = "p${p}"
      plotType        = "LINE"
      targetAxis      = "Y1"
      timeSeriesQuery = { timeSeriesFilter = { filter = v[0], aggregation = { alignmentPeriod = v[1], perSeriesAligner = "ALIGN_DELTA", crossSeriesReducer = "REDUCE_PERCENTILE_${p}" } } }
    }]
    thresholds = [{ label = v[2], value = v[3], targetAxis = "Y1" }]
    yAxis      = { scale = "LINEAR" }
  } }

  # Instances against max_instances and, while it's on, the expo's [warm] line (a 0 is dropped by Google's API: a diff
  # on every plan)
  max_lines = { for k, max in { site = local.views.max_instances, score = local.risk.max_instances } : k => concat(
    [{ label = "max", value = max, targetAxis = "Y1" }],
    local.cfg.warm.instances > 0 ? [{ label = "expo: [warm] instances", value = local.cfg.warm.instances, targetAxis = "Y1" }] : [],
  ) }

  # One chart, one series per group: [filter, alignment, aligner, reducer, group by, plot type, lines]
  chart = { for k, v in {
    site_rate     = [local.site_requests, "60s", "ALIGN_RATE", "REDUCE_SUM", ["metric.label.response_code_class"], "STACKED_AREA", []]
    score_rate    = [local.requests, "60s", "ALIGN_RATE", "REDUCE_SUM", ["metric.label.response_code_class"], "STACKED_AREA", []]
    site_inst     = ["${local.site_revisions} AND metric.type = \"run.googleapis.com/container/instance_count\"", "60s", "ALIGN_MAX", "REDUCE_SUM", ["metric.label.state"], "STACKED_AREA", local.max_lines.site]
    score_inst    = ["${local.revisions} AND metric.type = \"run.googleapis.com/container/instance_count\"", "60s", "ALIGN_MAX", "REDUCE_SUM", ["metric.label.state"], "STACKED_AREA", local.max_lines.score]
    site_regions  = [local.uptime_by_check.website.filter, "${local.alerts.uptime_period_s}s", "ALIGN_FRACTION_TRUE", "REDUCE_MEAN", ["metric.label.checker_location"], "LINE", []]
    score_regions = [local.uptime_by_check.scoring.filter, "${local.alerts.uptime_period_s}s", "ALIGN_FRACTION_TRUE", "REDUCE_MEAN", ["metric.label.checker_location"], "LINE", []]
    versions      = ["resource.type = \"cloud_run_revision\" AND metric.type = \"logging.googleapis.com/user/${google_logging_metric.scores.name}\"", "3600s", "ALIGN_SUM", "REDUCE_SUM", ["metric.label.model_version"], "STACKED_BAR", []]
    runs          = ["resource.type = \"cloud_run_job\" AND metric.type = \"logging.googleapis.com/user/${google_logging_metric.refresh_runs.name}\"", "86400s", "ALIGN_SUM", "REDUCE_SUM", ["metric.label.outcome"], "STACKED_BAR", []]
    verdicts      = ["resource.type = \"cloud_run_job\" AND metric.type = \"logging.googleapis.com/user/${google_logging_metric.drift_checks.name}\"", "86400s", "ALIGN_SUM", "REDUCE_SUM", ["metric.label.retrain"], "STACKED_BAR", []]
    psi           = [local.top_psi, "86400s", "ALIGN_PERCENTILE_99", "REDUCE_MAX", ["metric.label.feature"], "LINE", [{ label = "retrain at PSI ${local.drift.psi}", value = local.drift.psi, targetAxis = "Y1" }]]
    p95_both      = ["${local.both_services} AND metric.type = \"run.googleapis.com/request_latencies\"", "60s", "ALIGN_DELTA", "REDUCE_PERCENTILE_95", ["resource.label.service_name"], "LINE", [{ label = "alert: p95 ${local.bars.latency}", value = local.alerts.p95_latency_s * 1000, targetAxis = "Y1" }]]
    airflow       = ["resource.type = \"gce_instance\" AND metric.type = \"compute.googleapis.com/instance/uptime\" AND metric.labels.instance_name = \"${local.airflow.name}\"", "60s", "ALIGN_RATE", "REDUCE_SUM", [], "LINE", []]
    } : k => merge({
      chartOptions = { mode = "COLOR" }
      dataSets     = [{ plotType = v[5], targetAxis = "Y1", timeSeriesQuery = { timeSeriesFilter = { filter = v[0], aggregation = merge({ alignmentPeriod = v[1], perSeriesAligner = v[2], crossSeriesReducer = v[3] }, length(v[4]) > 0 ? { groupByFields = v[4] } : {}) } } }]
      yAxis        = { scale = "LINEAR" }
    }, length(v[6]) > 0 ? { thresholds = v[6] } : {})
  }

  # The 5xx share in the alerts' window, both services on one chart
  errors_both = {
    chartOptions = { mode = "COLOR" }
    dataSets = [{ plotType = "LINE", targetAxis = "Y1", timeSeriesQuery = { timeSeriesFilterRatio = {
      numerator   = { filter = "${local.both_services} AND metric.type = \"run.googleapis.com/request_count\" AND metric.labels.response_code_class = \"5xx\"", aggregation = { alignmentPeriod = local.window, perSeriesAligner = "ALIGN_DELTA", crossSeriesReducer = "REDUCE_SUM", groupByFields = ["resource.label.service_name"] } }
      denominator = { filter = "${local.both_services} AND metric.type = \"run.googleapis.com/request_count\"", aggregation = { alignmentPeriod = local.window, perSeriesAligner = "ALIGN_DELTA", crossSeriesReducer = "REDUCE_SUM", groupByFields = ["resource.label.service_name"] } }
    } } }]
    thresholds = [{ label = "alert: ${local.bars.error}", value = local.alerts.error_rate, targetAxis = "Y1" }]
    yAxis      = { scale = "LINEAR" }
  }

  # A collapsed group holds every tile whose rows fall inside its own (Cloud Monitoring's collapsibleGroup)
  group = { for k, title in {
    website = "Website detail (${local.site_name}): traffic, speed, cold starts, instances, uptime by region"
    scoring = "Scoring detail (${local.risk_name}): SLO budgets and cost over time, traffic, speed, model versions"
    data    = "Data and model detail: refresh run time, drift verdicts, the Airflow VM, what each part bills"
  } : k => { title = title, collapsibleGroup = { collapsed = true } } }

  product_tiles = [for t in [
    { x = 0, y = 0, w = 48, h = 4, widget = {
      title = "How to read this"
      text = { format = "MARKDOWN", content = join(" ", [
        "**Top row: green means fine.** Is the website up, is scoring up, did last night's data run, is the model drifting, how much of the SLO's error budget is left, what a score costs.",
        "**Below it, why:** drift per feature, the nightly runs, errors and speed for both services, and every alert.",
        "**The three groups at the bottom open the detail.** Lines on charts are deploy.toml's bars; alerts page Slack.",
        "Drift says retrain while [retrain] is off, so a drift alert is known, not new. The Airflow VM only runs 01:45-06:00 UTC.",
      ]) }
    } },

    { x = 0, y = 4, w = 8, h = 7, widget = { title = "Website up (share of regions passing)", scorecard = merge(local.up_card, { timeSeriesQuery = { timeSeriesFilter = local.uptime_by_check.website, unitOverride = "10^2.%" } }) } },
    { x = 8, y = 4, w = 8, h = 7, widget = { title = "Scoring up (share of regions passing)", scorecard = merge(local.up_card, { timeSeriesQuery = { timeSeriesFilter = local.uptime_by_check.scoring, unitOverride = "10^2.%" } }) } },
    { x = 16, y = 4, w = 8, h = 7, widget = {
      title = "Data fresh: good runs, last ${local.fresh_hours} h (0 = a night missed)"
      scorecard = {
        timeSeriesQuery = { prometheusQuery = "sum(increase(${local.refresh_ok}[${local.fresh_hours}h])) or vector(0)" }
        thresholds      = [{ value = 1, color = "RED", direction = "BELOW" }]
      }
    } },
    { x = 24, y = 4, w = 8, h = 7, widget = {
      title = "Drift: highest PSI on a top feature, last ${local.fresh_hours} h (retrain at ${local.drift.psi})"
      scorecard = {
        timeSeriesQuery = { timeSeriesFilter = { filter = local.top_psi, aggregation = { alignmentPeriod = "${local.fresh_hours * 3600}s", perSeriesAligner = "ALIGN_PERCENTILE_99", crossSeriesReducer = "REDUCE_MAX" } } }
        thresholds      = [{ value = local.drift.psi, color = "RED", direction = "ABOVE" }]
      }
    } },
    { x = 32, y = 4, w = 8, h = 7, widget = {
      title = "Scoring error budget left, ${local.slo.window_days} days"
      scorecard = {
        timeSeriesQuery = { timeSeriesFilter = { filter = local.budget.error }, unitOverride = "10^2.%" }
        thresholds      = [{ value = 0.25, color = "YELLOW", direction = "BELOW" }, { value = 0.05, color = "RED", direction = "BELOW" }]
      }
    } },
    { x = 40, y = 4, w = 8, h = 7, widget = {
      title     = "Cost per 1,000 scores, ${local.slo.window_days} days (USD, list price)"
      scorecard = { timeSeriesQuery = { prometheusQuery = local.cost_per_1000 } }
    } },

    { x = 0, y = 11, w = 32, h = 9, widget = { title = "Drift: PSI per top feature at each nightly check (the last ${local.drift.window_days} days vs the reference year)", xyChart = local.chart.psi } },
    { x = 32, y = 11, w = 16, h = 9, widget = { title = "Nightly refresh runs, by outcome", xyChart = local.chart.runs } },
    { x = 0, y = 20, w = 24, h = 8, widget = { title = "5xx share, website and scoring, ${local.alerts.error_window_min}-minute windows", xyChart = local.errors_both } },
    { x = 24, y = 20, w = 24, h = 8, widget = { title = "p95 latency, website and scoring, ms", xyChart = local.chart.p95_both } },
    { x = 0, y = 28, w = 48, h = 7, widget = {
      title = "Incidents from every alert: website, scoring, refresh, drift"
      # the widget takes alertPolicies/<id>, not the policy's full name
      incidentList = { policyNames = [for p in [
        google_monitoring_alert_policy.views_down, google_monitoring_alert_policy.down, google_monitoring_alert_policy.errors,
        google_monitoring_alert_policy.slow, google_monitoring_alert_policy.job_failed, google_monitoring_alert_policy.drift,
      ] : regex("alertPolicies/[^/]+$", p.name)] }
    } },

    { x = 0, y = 35, w = 48, h = 16, widget = local.group.website },
    { x = 0, y = 35, w = 16, h = 8, widget = { title = "Requests per second, by response class", xyChart = local.chart.site_rate } },
    { x = 16, y = 35, w = 16, h = 8, widget = { title = "Latency p50 and p95, ms", xyChart = local.pct_chart.site_latency } },
    { x = 32, y = 35, w = 16, h = 8, widget = { title = "Cold starts: start-up p50 and p95, ms", xyChart = local.pct_chart.site_cold } },
    { x = 0, y = 43, w = 24, h = 8, widget = { title = "Instances, active and idle", xyChart = local.chart.site_inst } },
    { x = 24, y = 43, w = 24, h = 8, widget = { title = "/api/home uptime check passing, by region", xyChart = local.chart.site_regions } },

    { x = 0, y = 51, w = 48, h = 24, widget = local.group.scoring },
    { x = 0, y = 51, w = 24, h = 8, widget = {
      title = "SLO budgets left over time (100% = untouched)"
      xyChart = {
        chartOptions = { mode = "COLOR" }
        dataSets = [for name, filter in local.budget : {
          legendTemplate  = "${name} budget"
          plotType        = "LINE"
          targetAxis      = "Y1"
          timeSeriesQuery = { timeSeriesFilter = { filter = filter }, unitOverride = "10^2.%" }
        }]
        yAxis = { scale = "LINEAR" }
      }
    } },
    { x = 24, y = 51, w = 24, h = 8, widget = {
      title = "Cost per 1,000 scores over time, each point the ${local.slo.window_days} days before it (USD)"
      xyChart = {
        chartOptions = { mode = "COLOR" }
        dataSets     = [{ plotType = "LINE", targetAxis = "Y1", timeSeriesQuery = { prometheusQuery = local.cost_per_1000 } }]
        yAxis        = { scale = "LINEAR" }
      }
    } },
    { x = 0, y = 59, w = 16, h = 8, widget = { title = "Requests per second, by response class", xyChart = local.chart.score_rate } },
    { x = 16, y = 59, w = 16, h = 8, widget = { title = "Latency p50 and p95, ms", xyChart = local.pct_chart.score_latency } },
    { x = 32, y = 59, w = 16, h = 8, widget = { title = "Cold starts: start-up p50 and p95, ms", xyChart = local.pct_chart.score_cold } },
    { x = 0, y = 67, w = 16, h = 8, widget = { title = "Instances, active and idle", xyChart = local.chart.score_inst } },
    { x = 16, y = 67, w = 16, h = 8, widget = { title = "Scores per hour, by model version (a canary shows two)", xyChart = local.chart.versions } },
    { x = 32, y = 67, w = 16, h = 8, widget = { title = "/health uptime check passing, by region", xyChart = local.chart.score_regions } },

    { x = 0, y = 75, w = 48, h = 16, widget = local.group.data },
    { x = 0, y = 75, w = 24, h = 8, widget = {
      title = "Refresh run time, p50 and p99 per day (a warm run ~6-8 min, a cold one ~66)"
      xyChart = {
        chartOptions = { mode = "COLOR" }
        dataSets = [for r in ["REDUCE_PERCENTILE_50", "REDUCE_PERCENTILE_99"] : {
          legendTemplate  = lower(replace(r, "REDUCE_PERCENTILE_", "p"))
          plotType        = "LINE"
          targetAxis      = "Y1"
          timeSeriesQuery = { timeSeriesFilter = { filter = "resource.type = \"cloud_run_job\" AND metric.type = \"logging.googleapis.com/user/${google_logging_metric.refresh_duration.name}\"", aggregation = { alignmentPeriod = "86400s", perSeriesAligner = "ALIGN_DELTA", crossSeriesReducer = r } }, unitOverride = "ms" }
        }]
        yAxis = { scale = "LINEAR" }
      }
    } },
    { x = 24, y = 75, w = 24, h = 8, widget = { title = "Drift verdicts per day (retrain true: a top feature crossed ${local.drift.psi})", xyChart = local.chart.verdicts } },
    { x = 0, y = 83, w = 24, h = 8, widget = { title = "Airflow VM up (seconds per minute; its window is 01:45-06:00 UTC)", xyChart = local.chart.airflow } },
    { x = 24, y = 83, w = 24, h = 8, widget = {
      title = "Billable seconds per hour: website, scoring, refresh job"
      xyChart = {
        chartOptions = { mode = "COLOR" }
        dataSets = [for name, filter in { website = local.site_revisions, scoring = local.revisions, refresh = local.job_filter } : {
          legendTemplate  = name
          plotType        = "STACKED_BAR"
          targetAxis      = "Y1"
          timeSeriesQuery = { timeSeriesFilter = { filter = "${filter} AND metric.type = \"run.googleapis.com/container/billable_instance_time\"", aggregation = { alignmentPeriod = "3600s", perSeriesAligner = "ALIGN_SUM", crossSeriesReducer = "REDUCE_SUM" } } }
        }]
        yAxis = { scale = "LINEAR" }
      }
    } },
  ] : merge({ width = t.w, height = t.h, widget = t.widget }, { for k, v in { xPos = t.x, yPos = t.y } : k => v if v > 0 })]
}

# How long each refresh run took: the job's D5 "done" line carries its latency_ms (refresh/job.py)
resource "google_logging_metric" "refresh_duration" {
  name            = "meridian_refresh_duration"
  description     = "Refresh-job run time, start to done (D5 step done, latency_ms)"
  filter          = "${local.job_filter} AND jsonPayload.event = \"refresh\" AND jsonPayload.step = \"done\""
  value_extractor = "EXTRACT(jsonPayload.latency_ms)"
  metric_descriptor {
    metric_kind = "DELTA"
    value_type  = "DISTRIBUTION"
    unit        = "ms"
  }
  bucket_options {
    exponential_buckets { # 1 s to about 9 h (the job times out at 2 h)
      num_finite_buckets = 15
      growth_factor      = 2
      scale              = 1000
    }
  }

  depends_on = [google_project_service.api]
}

resource "google_monitoring_dashboard" "product" {
  dashboard_json = jsonencode({
    displayName  = "Meridian: the whole product"
    mosaicLayout = { columns = 48, tiles = local.product_tiles }
  })

  depends_on = [google_project_service.api]
}
