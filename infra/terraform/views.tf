# The website (S9, S11): Cloud Run service meridian-views, deploy.toml [services.views]. Made here with the placeholder
# image, like the endpoint; views.yml ships the real image and the two settings start.py reads (MERIDIAN_RUN_ID,
# MERIDIAN_BLOCK_URI), and Terraform never puts its placeholder or env back (ignore_changes).
#
# What it reads, as its own account and nothing else:
# - the block, one object at start (start.py): deploy.toml [services.views] block_object and nothing else. A get
# - the monitor bucket's D2 reports, for the system panel (views/system.py lists reports/, so no object condition)
# - meridian-risk's service and revisions, for the system panel's deploys (run.viewer, on that service only)

locals {
  views = local.cfg.services.views
}

resource "google_cloud_run_v2_service" "views" {
  name                = local.views.name
  location            = local.region
  ingress             = "INGRESS_TRAFFIC_ALL"
  deletion_protection = false

  # The expo's warm instance (deploy.toml [warm]): service-level, so it holds the revision deploys pinned traffic to
  scaling {
    min_instance_count = local.cfg.warm.instances
  }

  template {
    service_account                  = google_service_account.sa["views"].email
    max_instance_request_concurrency = local.views.concurrency
    timeout                          = "${local.views.timeout_s}s"

    scaling {
      min_instance_count = local.views.min_instances
      max_instance_count = local.views.max_instances
    }

    containers {
      image = var.placeholder_service_image
      env {
        name  = "MERIDIAN_DEPLOY_PROJECT"
        value = local.project
      }
      ports {
        container_port = 8080
      }
      resources {
        limits = {
          cpu    = local.views.cpu
          memory = local.views.memory
        }
        cpu_idle          = true
        startup_cpu_boost = true # start.py copies the block (~640 MB) before it listens
      }
    }
  }

  lifecycle {
    ignore_changes = [
      client,
      client_version,
      traffic,
      template[0].containers[0].image,
      template[0].containers[0].env,
      template[0].revision,
      template[0].labels,
      template[0].annotations,
    ]
  }

  depends_on = [google_project_service.api]
}

# Public: the expo's visitors (PLAN §16). No names out (Data-Pipeline/tests/test_views_no_names.py)
resource "google_cloud_run_v2_service_iam_member" "views_public" {
  count    = local.views.public ? 1 : 0
  location = local.region
  name     = google_cloud_run_v2_service.views.name
  role     = "roles/run.invoker"
  member   = "allUsers"
}

# views.yml deploys its revisions and moves its traffic
resource "google_cloud_run_v2_service_iam_member" "views_deploy" {
  location = local.region
  name     = google_cloud_run_v2_service.views.name
  role     = "roles/run.developer"
  member   = local.sa.deploy
}

# deploy.yml reads the website's URLs to let it call /score (MERIDIAN_CORS_ORIGINS on meridian-risk)
resource "google_cloud_run_v2_service_iam_member" "views_deploy_reads" {
  location = local.region
  name     = google_cloud_run_v2_service.views.name
  role     = "roles/run.viewer"
  member   = local.sa.deploy
}

# The block: deploy.toml [services.views] block_object, that one object, read at start. Nothing else in the bucket.
# Matches the grant applied on Nov 29 (Rochan), so an apply from main never widens it
resource "google_storage_bucket_iam_member" "views_reads_block" {
  bucket = google_storage_bucket.data["block"].name
  role   = "roles/storage.objectViewer"
  member = local.sa.views

  condition {
    title       = "the website's block only"
    description = "deploy.toml [services.views] block_object: that one object, nothing else in the bucket"
    expression  = "resource.name == \"projects/_/buckets/${google_storage_bucket.data["block"].name}/objects/${local.views.block_object}\""
  }
}

# The system panel: the newest D2 reports (numbers and thresholds, no names). It lists reports/, and a listing is
# checked against the bucket, so this grant has no object condition
resource "google_storage_bucket_iam_member" "views_reads_reports" {
  bucket = google_storage_bucket.data["monitor"].name
  role   = "roles/storage.objectViewer"
  member = local.sa.views
}

# The system panel: meridian-risk's service and revisions (its URL, traffic, tags). Read only, that service only
resource "google_cloud_run_v2_service_iam_member" "views_reads_risk" {
  location = local.region
  name     = google_cloud_run_v2_service.risk.name
  role     = "roles/run.viewer"
  member   = local.sa.views
}

# The website's data line and its "Run now" button (views/system.py): read the data pipeline job's last run, and start
# it. That job only; views/system.py allows one run at a time and none within an hour of the last
resource "google_cloud_run_v2_job_iam_member" "views_reads_refresh" {
  location = local.region
  name     = google_cloud_run_v2_job.refresh.name
  role     = "roles/run.viewer"
  member   = local.sa.views
}

# "Retire an API" (views/system.py POST /api/retire): create a request under requests/retire/ in the monitor bucket.
# Create only (objectCreator can't overwrite or delete), that folder only; reading them is views_reads_reports' grant
resource "google_storage_bucket_iam_member" "views_writes_requests" {
  bucket = google_storage_bucket.data["monitor"].name
  role   = "roles/storage.objectCreator"
  member = local.sa.views

  condition {
    title       = "requests/retire/ only"
    description = "the website's requests to track an API"
    expression  = "resource.name.startsWith(\"projects/_/buckets/${google_storage_bucket.data["monitor"].name}/objects/requests/retire/\")"
  }
}

resource "google_cloud_run_v2_job_iam_member" "views_runs_refresh" {
  location = local.region
  name     = google_cloud_run_v2_job.refresh.name
  role     = "roles/run.invoker"
  member   = local.sa.views
}
