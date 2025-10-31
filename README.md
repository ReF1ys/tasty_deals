# Платформа анонимных инсайтов (Yandex Cloud)

Этот репозиторий содержит реализацию MVP по ТЗ: анонимная отправка инсайтов сотрудниками и просмотр агрегированной аналитики HR через безопасные эндпоинты. Стек — Yandex Cloud: Cloud Functions (контейнерный рантайм), API Gateway, Managed PostgreSQL, Managed Kafka, Object Storage, Managed Redis (Valkey), Managed ClickHouse, Lockbox, Cloud Logging.

## Архитектура (обзор)

- API Gateway: единая точка входа, CORS, SmartCaptcha на публичных точках, OIDC для HR.
- Cloud Functions (API):
  - GET /api/v1/presign-upload — выдача presigned URL для Object Storage.
  - POST /api/v1/insights — валидация и публикация события в Kafka (201 Accepted).
  - GET /api/v1/insights — выборка из PostgreSQL с фильтрами.
  - GET /api/v1/insights/summary — сводка за дату/период.
  - GET /api/v1/insights/{id} — детальная запись без PII.
- Workers: потребляют Kafka topic insights-ingest, модерация текста, запись в PostgreSQL, обновление кэша и аналитических таблиц/стриминга в ClickHouse.
- Object Storage: приватный бакет для изображений, загрузка через presigned PUT, шифрование KMS, lifecycle.
- PostgreSQL: OLTP-хранилище (insights, categories, insight_images, daily_summaries, mv_recent_insights).
- Redis (Valkey): кэш сводок и часто запрашиваемых данных.
- ClickHouse: аналитические отчеты (долгосрочное хранение и быстрые агрегации).
- Lockbox: секреты (доступ к БД, Kafka, S3, OIDC/JWKS и пр.).
- Cloud Logging/Monitoring: централизованные логи с редактированием payload, алерты.

Диаграмма потока (упрощенно):

User Web/Mobile → API Gateway (SmartCaptcha) → Cloud Functions API → presign → Object Storage

POST insight → publish → Kafka topic (insights-ingest) → Worker → PostgreSQL (и кэш/аналитика)

Scheduler → Worker → обновление daily_summaries. HR UI → API → PostgreSQL/Redis/ClickHouse.

## Репозиторий

- `infra/terraform/` — инфраструктура Yandex Cloud (Terraform, переменные, модули).
- `functions/api/` — исходники Cloud Functions (API endpoints, Python, контейнерный рантайм).
- `functions/worker/` — исходники worker-консьюмера Kafka.
- `db/sql/` — SQL-схема БД (PostgreSQL) и вспомогательные объекты (MV, индексы).
- `api/openapi/` — OpenAPI-спека для API Gateway.
- `.github/workflows/` — CI/CD пайплайны (lint, fmt, terraform plan/apply, build/push images, deploy functions).
- `scripts/` — вспомогательные скрипты локальной сборки/деплоя.
- `docs/` — подробности по безопасности, SLA, runbook.
- `web/` — легкий статичный фронтенд (demo): presign-upload и отправка инсайта из браузера.

## Быстрый старт (локальная подготовка)

Предполагается Windows PowerShell 5.1+.

1) Установить инструменты:
   - Terraform >= 1.5
   - Docker Desktop
   - yc (Yandex Cloud CLI)
   - Python 3.11

2) Аутентифицироваться в Yandex Cloud и выбрать облако и каталог:
   - `yc init` (интерактивно)

3) Настроить Container Registry и получить права для push:
   - `yc container registry create --name insights-registry`
   - `yc container registry configure-docker`

4) Заполнить файл `infra/terraform/terraform.tfvars` (см. `variables.tf`) нужными значениями (идентификаторы облака/каталога, сети, CIDR, имена кластеров, размеры и т.д.).

5) Развернуть инфраструктуру:
   - В каталоге `infra/terraform`: `terraform init`; затем `terraform plan`; затем `terraform apply`.

6) Собрать и опубликовать образы функций:
   - В корне репозитория: `scripts/build_and_push.ps1` (создаст и запушит образы API/worker в YC Container Registry).

7) Применить биндинг функций и API Gateway (если не сделали пунктом 5):
   - `terraform apply` повторно применит обновлённые образы в ресурсах функций и обновит API Gateway.

8) Проверка:
   - `GET /api/v1/presign-upload?filename=test.png&contentType=image/png` — получить URL.
   - Загрузить файл на presigned URL из браузера или через curl.
   - `POST /api/v1/insights` — отправить инсайт (см. `docs/api_examples.http`). Ответ: 201 Accepted.
   - Подождать обработку и запросить:
     - `GET /api/v1/insights?from=YYYY-MM-DD&to=YYYY-MM-DD`
     - `GET /api/v1/insights/summary?date=YYYY-MM-DD`

9) Мини-фронтенд (необязательный, для демонстрации)
    - Открой `web/index.html` локально в браузере.
    - В поле API Domain вставь `api_domain` из Terraform outputs.
    - Шаг 1: нажми «Получить presigned URL» — должен вернуться `upload_url` и `object_key`.
    - Шаг 2: отправка инсайта — требует SmartCaptcha токен, если она включена. Для чистого демо можно временно отключить `SMARTCAPTCHA_ENABLED` в Terraform (`yandex_serverless_container.api.image.environment`).
    - В браузере для загрузки на `upload_url` может потребоваться CORS на бакете Object Storage.

## Безопасность и приватность

- Не храним IP, user-agent, employee_id, email, device_id и др. PII.
- Редактирование логов: текст и изображения не логируются в открытых журналах.
- Секреты в Lockbox; доступ по IAM (наименьшие привилегии); ротация ключей.
- SmartCaptcha на публичных эндпоинтах; OIDC для HR (роль hr_viewer).

## Параметры производительности

- До 10k инсайтов/день; асинхронное сохранение через Kafka.
- Кэш Redis: 5–15 минут TTL; быстрые HR-запросы.
- Ежедневные сводки обновляются планировщиком (01:00 UTC).

## Лицензия

MIT (при необходимости заменить).
