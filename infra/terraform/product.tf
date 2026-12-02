# The whole product on one dashboard: is Meridian working right now, for its visitors and for the team? The website
# (meridian-views), the scoring endpoint (meridian-risk), the data (the nightly refresh and its drift check), the hosted
# Airflow VM, cost, and every alert's incidents. dashboard.tf's S6 dashboard stays the endpoint's SLO and cost panel;
# this one is the page to open first. Every line is a deploy.toml number; none is typed here.
# Cost: $0. Google doesn't bill dashboards. The one new log-based metric is a few KiB a month, within the free 150 MiB.

locals {
  site_revisions = "resource.type = \"cloud_run_revision\" AND resource.labels.service_name = \"${local.site_name}\""
  site_requests  = "${local.site_revisions} AND metric.type = \"run.googleapis.com/request_count\""
  site_latencies = "${local.site_revisions} AND metric.type = \"run.googleapis.com/request_latencies\""
  refresh_ok     = "logging_googleapis_com:user_${google_logging_metric.refresh_runs.name}{monitored_resource=\"cloud_run_job\",outcome=~\"ok|nothing new\"}"
  fresh_hours    = 26 # the refresh runs daily at 03:00 UTC: one missed night and this reads 0

  uptime_by_check = { for k, id in {
    website = google_monitoring_uptime_check_config.views.uptime_check_id
    scoring = google_monitoring_uptime_check_config.health.uptime_check_id
    } : k => {
    filter      = "resource.type = \"uptime_url\" AND metric.type = \"monitoring.googleapis.com/uptime_check/check_passed\" AND metric.labels.check_id = \"${id}\""
    aggregation = { alignmentPeriod = "${local.alerts.uptime_period_s}s", perSeriesAligner = "ALIGN_FRACTION_TRUE", crossSeriesReducer = "REDUCE_MEAN" }
  } }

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

  # requests per second by response class, and the 5xx share in the alerts' window, for one service
  per_service = { for k, f in { site = local.site_requests, score = local.requests } : k => {
    rate = {
      chartOptions = { mode = "COLOR" }
      dataSets     = [{ plotType = "STACKED_AREA", targetAxis = "Y1", timeSeriesQuery = { timeSeriesFilter = { filter = f, aggregation = { alignmentPeriod = "60s", perSeriesAligner = "ALIGN_RATE", crossSeriesReducer = "REDUCE_SUM", groupByFields = ["metric.label.response_code_class"] } } } }]
      yAxis        = { scale = "LINEAR" }
    }
    errors = {
      chartOptions = { mode = "COLOR" }
      dataSets = [{ plotType = "LINE", targetAxis = "Y1", timeSeriesQuery = { timeSeriesFilterRatio = {
        numerator   = { filter = "${f} AND metric.labels.response_code_class = \"5xx\"", aggregation = { alignmentPeriod = local.window, perSeriesAligner = "ALIGN_DELTA", crossSeriesReducer = "REDUCE_SUM", groupByFields = ["resource.label.service_name"] } }
        denominator = { filter = f, aggregation = { alignmentPeriod = local.window, perSeriesAligner = "ALIGN_DELTA", crossSeriesReducer = "REDUCE_SUM", groupByFields = ["resource.label.service_name"] } }
      } } }]
      thresholds = [{ label = "${local.bars.error}", value = local.alerts.error_rate, targetAxis = "Y1" }]
      yAxis      = { scale = "LINEAR" }
    }
  } }

  # a 0 is dropped by Google's API (a diff on every plan), so the [warm] line shows only while the expo's is on
  instances = { for k, v in { site = [local.site_revisions, local.views.max_instances], score = [local.revisions, local.risk.max_instances] } : k => {
    chartOptions = { mode = "COLOR" }
    dataSets     = [{ plotType = "STACKED_AREA", targetAxis = "Y1", timeSeriesQuery = { timeSeriesFilter = { filter = "${v[0]} AND metric.type = \"run.googleapis.com/container/instance_count\"", aggregation = { alignmentPeriod = "60s", perSeriesAligner = "ALIGN_MAX", crossSeriesReducer = "REDUCE_SUM", groupByFields = ["metric.label.state"] } } } }]
    thresholds   = concat([{ label = "max", value = v[1], targetAxis = "Y1" }], local.cfg.warm.instances > 0 ? [{ label = "expo: [warm] instances", value = local.cfg.warm.instances, targetAxis = "Y1" }] : [])
    yAxis        = { scale = "LINEAR" }
  } }

  daily_bars = { for k, v in {
    runs  = ["resource.type = \"cloud_run_job\" AND metric.type = \"logging.googleapis.com/user/${google_logging_metric.refresh_runs.name}\"", ["metric.label.outcome"]]
    drift = ["resource.type = \"cloud_run_job\" AND metric.type = \"logging.googleapis.com/user/${google_logging_metric.drift_checks.name}\"", ["metric.label.retrain"]]
    } : k => {
    chartOptions = { mode = "COLOR" }
    dataSets     = [{ plotType = "STACKED_BAR", targetAxis = "Y1", timeSeriesQuery = { timeSeriesFilter = { filter = v[0], aggregation = { alignmentPeriod = "86400s", perSeriesAligner = "ALIGN_SUM", crossSeriesReducer = "REDUCE_SUM", groupByFields = v[1] } } } }]
    yAxis        = { scale = "LINEAR" }
  } }

  product_tiles = [for t in [
    { x = 0, y = 0, w = 48, h = 6, widget = {
      title = "Is Meridian working? Read this first"
      text = { format = "MARKDOWN", content = join(" ", [
        "**Top row: green means working.** Both uptime checks pass from every region, and the data was refreshed in the last ${local.fresh_hours} h.",
        "**Website** (`${local.site_name}`): what visitors see. Its cold start must stay under the uptime check's ${local.views.timeout_s} s timeout, and from the evening of Dec 7 the expo keeps ${local.cfg.warm.instances} or more instances warm ([warm] in deploy.toml).",
        "**Scoring** (`${local.risk_name}`): Check a push's review priority. **Data**: the nightly refresh and its drift check. Drift says retrain while [retrain] is off, so a red drift bar is known, not new.",
        "**Airflow VM** (`${local.airflow.name}`) runs about 4 h a night, so gaps outside that window are normal.",
        "Lines are deploy.toml's bars; alerts page Slack (monitoring.tf). The SLO and cost panel is the S6 dashboard.",
      ]) }
    } },
    { x = 0, y = 6, w = 12, h = 7, widget = {
      title = "Website up: /api/home passing, share of regions"
      scorecard = {
        timeSeriesQuery = { timeSeriesFilter = local.uptime_by_check.website, unitOverride = "10^2.%" }
        thresholds      = [{ value = 0.99, color = "YELLOW", direction = "BELOW" }, { value = 0.5, color = "RED", direction = "BELOW" }]
      }
    } },
    { x = 12, y = 6, w = 12, h = 7, widget = {
      title = "Scoring up: /health passing, share of regions"
      scorecard = {
        timeSeriesQuery = { timeSeriesFilter = local.uptime_by_check.scoring, unitOverride = "10^2.%" }
        thresholds      = [{ value = 0.99, color = "YELLOW", direction = "BELOW" }, { value = 0.5, color = "RED", direction = "BELOW" }]
      }
    } },
    { x = 24, y = 6, w = 12, h = 7, widget = {
      title = "Data fresh: good refresh runs, last ${local.fresh_hours} h (0 = a night missed)"
      scorecard = {
        timeSeriesQuery = { prometheusQuery = "sum(increase(${local.refresh_ok}[${local.fresh_hours}h])) or vector(0)" }
        thresholds      = [{ value = 1, color = "RED", direction = "BELOW" }]
      }
    } },
    { x = 36, y = 6, w = 12, h = 7, widget = {
      title     = "Scores answered, last ${local.slo.window_days} days"
      scorecard = { timeSeriesQuery = { prometheusQuery = local.scores_in_window } }
    } },

    { x = 0, y = 13, w = 48, h = 2, widget = { text = { format = "MARKDOWN", content = "### Website: `${local.site_name}`" } } },
    { x = 0, y = 15, w = 16, h = 8, widget = { title = "Website requests per second, by response class", xyChart = local.per_service.site.rate } },
    { x = 16, y = 15, w = 16, h = 8, widget = { title = "Website 5xx share, ${local.alerts.error_window_min}-minute windows", xyChart = local.per_service.site.errors } },
    { x = 32, y = 15, w = 16, h = 8, widget = { title = "Website latency p50 and p95, ms", xyChart = local.pct_chart.site_latency } },
    { x = 0, y = 23, w = 16, h = 8, widget = { title = "Website cold starts: start-up p50 and p95, ms", xyChart = local.pct_chart.site_cold } },
    { x = 16, y = 23, w = 16, h = 8, widget = { title = "Website instances, active and idle", xyChart = local.instances.site } },
    { x = 32, y = 23, w = 16, h = 8, widget = {
      title = "Website /api/home uptime check passing, by region"
      xyChart = {
        chartOptions = { mode = "COLOR" }
        dataSets     = [{ plotType = "LINE", targetAxis = "Y1", timeSeriesQuery = { timeSeriesFilter = merge(local.uptime_by_check.website, { aggregation = merge(local.uptime_by_check.website.aggregation, { groupByFields = ["metric.label.checker_location"] }) }) } }]
        yAxis        = { scale = "LINEAR" }
      }
    } },

    { x = 0, y = 31, w = 48, h = 2, widget = { text = { format = "MARKDOWN", content = "### Scoring: `${local.risk_name}`" } } },
    { x = 0, y = 33, w = 16, h = 8, widget = { title = "Scoring requests per second, by response class", xyChart = local.per_service.score.rate } },
    { x = 16, y = 33, w = 16, h = 8, widget = { title = "Scoring 5xx share, ${local.alerts.error_window_min}-minute windows (alert above ${local.bars.error})", xyChart = local.per_service.score.errors } },
    { x = 32, y = 33, w = 16, h = 8, widget = { title = "Scoring latency p50 and p95, ms", xyChart = local.pct_chart.score_latency } },
    { x = 0, y = 41, w = 16, h = 8, widget = { title = "Scoring cold starts: start-up p50 and p95, ms", xyChart = local.pct_chart.score_cold } },
    { x = 16, y = 41, w = 16, h = 8, widget = { title = "Scoring instances, active and idle", xyChart = local.instances.score } },
    { x = 32, y = 41, w = 16, h = 8, widget = {
      title = "Scores per hour, by model version (a canary shows two)"
      xyChart = {
        chartOptions = { mode = "COLOR" }
        dataSets     = [{ plotType = "STACKED_BAR", targetAxis = "Y1", timeSeriesQuery = { timeSeriesFilter = local.series.scores } }]
        yAxis        = { scale = "LINEAR" }
      }
    } },

    { x = 0, y = 49, w = 48, h = 2, widget = { text = { format = "MARKDOWN", content = "### Data and model: the nightly refresh `${local.job_name}`, drift, and the Airflow VM" } } },
    { x = 0, y = 51, w = 16, h = 8, widget = { title = "Refresh runs per day, by outcome", xyChart = local.daily_bars.runs } },
    { x = 16, y = 51, w = 16, h = 8, widget = {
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
    { x = 32, y = 51, w = 16, h = 8, widget = { title = "Drift checks per day, by verdict (retrain true: drift found; [retrain] is off)", xyChart = local.daily_bars.drift } },
    { x = 0, y = 59, w = 24, h = 8, widget = {
      title = "Airflow VM up (seconds of uptime per minute; its window is 01:45-06:00 UTC)"
      xyChart = {
        chartOptions = { mode = "COLOR" }
        dataSets     = [{ plotType = "LINE", targetAxis = "Y1", timeSeriesQuery = { timeSeriesFilter = { filter = "resource.type = \"gce_instance\" AND metric.type = \"compute.googleapis.com/instance/uptime\" AND metric.labels.instance_name = \"${local.airflow.name}\"", aggregation = { alignmentPeriod = "60s", perSeriesAligner = "ALIGN_RATE", crossSeriesReducer = "REDUCE_SUM" } } } }]
        yAxis        = { scale = "LINEAR" }
      }
    } },
    { x = 24, y = 59, w = 24, h = 8, widget = {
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

    { x = 0, y = 67, w = 48, h = 8, widget = {
      title = "Incidents from every alert: website, scoring, refresh, drift"
      # the widget takes alertPolicies/<id>, not the policy's full name (as in dashboard.tf)
      incidentList = { policyNames = [for p in [
        google_monitoring_alert_policy.views_down, google_monitoring_alert_policy.down, google_monitoring_alert_policy.errors,
        google_monitoring_alert_policy.slow, google_monitoring_alert_policy.job_failed, google_monitoring_alert_policy.drift,
      ] : regex("alertPolicies/[^/]+$", p.name)] }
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
    displayName  = "Meridian: is it working? The website, scoring, data and Airflow"
    mosaicLayout = { columns = 48, tiles = local.product_tiles }
  })

  depends_on = [google_project_service.api]
}
