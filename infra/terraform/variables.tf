variable "cloud_id" {
	type = string
}

variable "folder_id" {
	type = string
}

variable "default_zone" {
	type    = string
	default = "ru-central1-a"
}

variable "network_id" {
	type        = string
	description = "Existing VPC network id"
}

variable "subnet_id" {
	type        = string
	description = "Existing subnet id in default_zone"
}

variable "labels" {
	type    = map(string)
	default = { project = "insights" }
}

# Object Storage
variable "s3_bucket_name" {
	type = string
}

# Object Storage region (YC Object Storage is in ru-central1)
variable "s3_region" {
	type    = string
	default = "ru-central1"
}

# Control bucket creation from Terraform. If false, create bucket manually and just use the name.
variable "create_bucket" {
	type    = bool
	default = false
}

# Static website hosting bucket for frontend
variable "create_web_bucket" {
	type    = bool
	default = false
}

variable "web_bucket_name" {
	type        = string
	description = "Object Storage bucket name for static frontend hosting"
	default     = "insights-web-demo"
}

# Container images for functions
variable "api_image" {
	type        = string
	description = "Container Registry image for API function"
}

variable "worker_image" {
	type        = string
	description = "Container Registry image for Worker"
}

# PostgreSQL parameters
variable "pg_version" {
	type    = string
	default = "15"
}

variable "pg_disk_size" {
	type    = number
	default = 20 # GB
}

variable "pg_resource_preset_id" {
	type    = string
	default = "b2.medium"
}

variable "pg_password" {
	type      = string
	sensitive = true
}

# For initial MVP you can expose PG via public IP (set to true),
# later switch to VPC connector and set this back to false.
variable "pg_public_ip" {
	type    = bool
	default = true
	description = "Assign public IP to PG host for initial access (use VPC connector later)"
}

# Kafka parameters
variable "kafka_brokers" {
	type = list(string)
}

variable "kafka_cluster_id" {
	type    = string
	default = null
}

variable "kafka_username" {
	type = string
}

variable "kafka_password" {
	type      = string
	sensitive = true
}

variable "kafka_topic" {
	type    = string
	default = "insights-ingest"
}

# Redis parameters
variable "redis_memory_size" {
	type    = number
	default = 2 # GB
}

variable "redis_password" {
	type        = string
	sensitive   = true
	description = "Password for Managed Redis auth. Set in terraform.tfvars or TF_VAR_redis_password."
}

# Container Registry where images are stored (for granting pull rights to SA)
variable "registry_id" {
	type        = string
	description = "YC Container Registry ID (crp...)"
}

# ClickHouse parameters (optional minimal cluster)
variable "ch_disk_size" {
	type    = number
	default = 20
}

variable "ch_resource_preset_id" {
	type    = string
	default = "b2.medium"
}

# OIDC / SmartCaptcha
variable "oidc_issuer" {
	type = string
}

variable "oidc_audience" {
	type = string
}

variable "oidc_jwks_url" {
	type = string
}

variable "smartcaptcha_secret" {
	type      = string
	sensitive = true
}

# SmartCaptcha sitekey for frontend widget (public value)
variable "smartcaptcha_sitekey" {
	type        = string
	description = "SmartCaptcha sitekey used by the frontend widget"
	default     = "sitekey-placeholder"
}

# Enable demo mode for captcha (accept any non-empty token and show demo button in UI)
variable "smartcaptcha_demo" {
	type        = bool
	description = "Demo mode for SmartCaptcha (disables real verification). Set false to use real captcha."
	default     = true
}

# HR local auth (simple demo login in API)
variable "hr_local_auth_enabled" {
	type        = bool
	default     = true
	description = "Enable simple username/password login in API to get HR JWT (demo). Use OIDC in production."
}

variable "hr_username" {
	type        = string
	description = "HR login username for demo local auth"
	default     = "hr"
}

variable "hr_password" {
	type        = string
	sensitive   = true
	description = "HR login password for demo local auth"
	default     = "HrDemo-2025!7eLx"
}

variable "hr_jwt_secret" {
	type        = string
	sensitive   = true
	description = "Symmetric secret to sign demo HR JWT tokens (HS256)"
	default     = "hrjwt_1e3d0bb2c6a64a969b7b8b3f9c5c5a66"
}

# Service accounts
variable "sa_name" {
	type    = string
	default = "insights-sa"
}
