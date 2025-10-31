cloud_id     = "b1gkfktnuccmmab9c8hq"
folder_id    = "b1gpqbk3lr228sirhm5d"
default_zone = "ru-central1-a"

network_id = "enpunc4mu7vc4uigfa53"
subnet_id  = "e9bjv1mrrf14raulm0f3"

s3_bucket_name = "insights-b1gpqbk3lr228sirhm5d-20251030"

api_image    = "cr.yandex/crp0sigehl3vge5dfm6m/insights-api:latest"
worker_image = "cr.yandex/crp0sigehl3vge5dfm6m/insights-worker:latest"

pg_password = "P@ssw0rd-ChangeMe-1763134215"

# Kafka пока опустим — POST /insights будет возвращать 202 accepted_fallback (для старта ок)
kafka_brokers    = []
kafka_cluster_id = null
kafka_username   = ""
kafka_password   = ""

# Заглушки для OIDC/SmartCaptcha — HR-эндпоинты временно не будут работать, но presign проверим
oidc_issuer   = "https://example-issuer"
oidc_audience = "example-aud"
oidc_jwks_url = "https://example-issuer/.well-known/jwks.json"
smartcaptcha_secret = "dummy-secret"
redis_password = "P@ssw0rd-Redis-780777758"
registry_id = "crp0sigehl3vge5dfm6m"
