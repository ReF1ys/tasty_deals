output "bucket_name" { value = var.s3_bucket_name }
output "pg_host" { value = yandex_mdb_postgresql_cluster.pg.host[0].fqdn }
output "redis_host" { value = yandex_mdb_redis_cluster.redis.host[0].fqdn }
output "api_domain" { value = yandex_api_gateway.api.domain }

output "web_site_url" {
	value = var.create_web_bucket ? "https://${var.web_bucket_name}.website.yandexcloud.net" : null
}
