data "yandex_client_config" "this" {}

# Service account for functions and gateway invocations
resource "yandex_iam_service_account" "sa" {
  name        = var.sa_name
  description = "Service account for insights platform"
}

# Grant minimal roles (storage + container invoker)

resource "yandex_resourcemanager_folder_iam_member" "sa_storage" {
  folder_id = var.folder_id
  role      = "storage.editor"
  member    = "serviceAccount:${yandex_iam_service_account.sa.id}"
}

# Allow API Gateway to invoke Serverless Containers via this SA
resource "yandex_resourcemanager_folder_iam_member" "sa_container_invoker" {
  folder_id = var.folder_id
  role      = "serverless.containers.invoker"
  member    = "serviceAccount:${yandex_iam_service_account.sa.id}"
}

# Static access keys for Object Storage
resource "yandex_iam_service_account_static_access_key" "sa_s3_key" {
  service_account_id = yandex_iam_service_account.sa.id
  description        = "S3 access key for presign"
}

# Object Storage bucket (private)
resource "yandex_storage_bucket" "images" {
  count  = var.create_bucket ? 1 : 0
  bucket = var.s3_bucket_name
  default_storage_class = "STANDARD"
  anonymous_access_flags {
    read        = false
    list        = false
    config_read = false
  }
  # Allow browser uploads via presigned PUT (demo-wide CORS; restrict origins in prod)
  cors_rule {
    allowed_headers = ["*"]
    allowed_methods = ["GET", "HEAD", "PUT"]
    allowed_origins = ["*"]
    expose_headers  = ["ETag"]
    max_age_seconds = 3000
  }
  lifecycle_rule {
    id      = "cold-then-delete"
    enabled = true
    transition {
      days          = 30
      storage_class = "COLD"
    }
    expiration {
      days = 365
    }
  }
  force_destroy = false
}

# Static website bucket for frontend (public read)
resource "yandex_storage_bucket" "web" {
  count  = var.create_web_bucket ? 1 : 0
  bucket = var.web_bucket_name
  default_storage_class = "STANDARD"
  website {
    index_document = "index.html"
    error_document = "index.html"
  }
  anonymous_access_flags {
    read        = true
    list        = false
    config_read = false
  }
  force_destroy = false
}

# PostgreSQL cluster (minimal example)
resource "yandex_mdb_postgresql_cluster" "pg" {
  name        = "insights-pg"
  environment = "PRODUCTION"
  network_id  = var.network_id
  security_group_ids = [yandex_vpc_security_group.pg_public.id]

  config {
    version = var.pg_version
    resources {
      resource_preset_id = var.pg_resource_preset_id
      disk_type_id       = "network-ssd"
      disk_size          = var.pg_disk_size
    }
    postgresql_config = {
      max_connections = 100
    }
  }

  host {
    zone      = var.default_zone
    subnet_id = var.subnet_id
    assign_public_ip = var.pg_public_ip
  }
}

# Security Group to allow external access to PostgreSQL (temporary for MVP)
resource "yandex_vpc_security_group" "pg_public" {
  name       = "insights-pg-public"
  network_id = var.network_id

  # Allow outbound anywhere
  egress {
    protocol       = "ANY"
    v4_cidr_blocks = ["0.0.0.0/0"]
    from_port      = 0
    to_port        = 65535
  }

  # Allow inbound Postgres from anywhere (consider restricting to your IP)
  ingress {
    protocol       = "TCP"
    port           = 5432
    v4_cidr_blocks = ["0.0.0.0/0"]
  }
}

# PostgreSQL user and database managed as separate resources (recommended)
resource "yandex_mdb_postgresql_user" "insights" {
  cluster_id = yandex_mdb_postgresql_cluster.pg.id
  name       = "insights"
  password   = var.pg_password
}

resource "yandex_mdb_postgresql_database" "insights" {
  cluster_id = yandex_mdb_postgresql_cluster.pg.id
  name       = "insights"
  owner      = yandex_mdb_postgresql_user.insights.name
  depends_on = [yandex_mdb_postgresql_user.insights]
}

# Redis (Valkey) minimal single shard
resource "yandex_mdb_redis_cluster" "redis" {
  name        = "insights-redis"
  environment = "PRODUCTION"
  network_id  = var.network_id

  resources {
    resource_preset_id = "hm2.micro"
    disk_type_id       = "network-ssd"
    disk_size          = 32
  }

  config {
    version  = "8.0-valkey"
    password = var.redis_password
  }
  host {
    zone      = var.default_zone
    subnet_id = var.subnet_id
    assign_public_ip = false
  }
}


# ClickHouse minimal
resource "yandex_mdb_clickhouse_cluster" "ch" {
  name        = "insights-ch"
  environment = "PRODUCTION"
  network_id  = var.network_id

  clickhouse {
    resources {
      resource_preset_id = var.ch_resource_preset_id
      disk_type_id       = "network-ssd"
      disk_size          = var.ch_disk_size
    }
  }

  host {
    type      = "CLICKHOUSE"
    zone      = var.default_zone
    subnet_id = var.subnet_id
    assign_public_ip = false
  }
}

# API Function (container-based Cloud Function or Cloud Run). Here: Cloud Function with container.
resource "yandex_serverless_container" "api" {
  name               = "insights-api"
  description        = "Anonymous insights API"
  service_account_id = yandex_iam_service_account.sa.id
  memory             = 512
  cores              = 1
  core_fraction      = 100
  concurrency        = 1
  execution_timeout  = "15s"

  image {
    url     = var.api_image
    command   = ["uvicorn", "functions.api.app_server:app", "--host", "0.0.0.0", "--port", "8080"]
    environment = {
      S3_BUCKET             = var.s3_bucket_name
      S3_REGION             = var.s3_region
      S3_ENDPOINT           = "https://storage.yandexcloud.net"
      AWS_ACCESS_KEY_ID     = yandex_iam_service_account_static_access_key.sa_s3_key.access_key
      AWS_SECRET_ACCESS_KEY = yandex_iam_service_account_static_access_key.sa_s3_key.secret_key

      PG_HOST     = yandex_mdb_postgresql_cluster.pg.host.0.fqdn
  PG_PORT     = 6432
      PG_DB       = "insights"
      PG_USER     = "insights"
      PG_PASSWORD = var.pg_password

      KAFKA_BOOTSTRAP = join(",", var.kafka_brokers)
      KAFKA_USERNAME  = var.kafka_username
      KAFKA_PASSWORD  = var.kafka_password
      KAFKA_TOPIC     = var.kafka_topic

      OIDC_ENABLED   = "true"
      OIDC_ISSUER    = var.oidc_issuer
      OIDC_AUDIENCE  = var.oidc_audience
      OIDC_JWKS_URL  = var.oidc_jwks_url

      SMARTCAPTCHA_ENABLED = "true"
      SMARTCAPTCHA_SECRET  = var.smartcaptcha_secret
      SMARTCAPTCHA_SITEKEY = var.smartcaptcha_sitekey
    SMARTCAPTCHA_DEMO    = tostring(var.smartcaptcha_demo)

      HR_LOCAL_AUTH_ENABLED = tostring(var.hr_local_auth_enabled)
      HR_USERNAME           = var.hr_username
      HR_PASSWORD           = var.hr_password
      HR_JWT_SECRET         = var.hr_jwt_secret

      APP_REV = "static-v12"
    }
  }
}

# API Gateway using OpenAPI spec (with templated function id) via templatefile()
locals {
  openapi_spec = templatefile("${path.module}/../../api/openapi/spec.yaml", {
    api_container_id = yandex_serverless_container.api.id
    invoker_sa_id    = yandex_iam_service_account.sa.id
  })
}

resource "yandex_api_gateway" "api" {
  name        = "insights-gw"
  spec        = local.openapi_spec
  description = "Anonymous Insights API Gateway"
}

# Allow service account to pull images from Container Registry
resource "yandex_container_registry_iam_binding" "sa_registry_puller" {
  registry_id = var.registry_id
  role        = "container-registry.images.puller"
  members     = [
    "serviceAccount:${yandex_iam_service_account.sa.id}"
  ]
}

# Optional: create Kafka topic in existing cluster
resource "yandex_mdb_kafka_topic" "insights" {
  count       = var.kafka_cluster_id == null ? 0 : 1
  cluster_id  = var.kafka_cluster_id
  name        = var.kafka_topic
  partitions  = 3
  replication_factor = 2
  topic_config {
    cleanup_policy = "CLEANUP_POLICY_DELETE"
    retention_ms   = 604800000 # 7 days
  }
}
