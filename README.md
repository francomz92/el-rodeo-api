# El Rodeo API

API para la gestión ganadera y financiera de pequeños productores. Construida con **FastAPI**, **SQLAlchemy async**, **PostgreSQL** y **Redis**.

## Stack

| Capa | Tecnología |
|------|-----------|
| Framework | FastAPI |
| Servidor | Granian (ASGI) — `server.py` |
| ORM | SQLAlchemy 2.0 async + asyncpg |
| Base de datos | PostgreSQL |
| Cache / broker | Redis |
| Auth | JWT (PyJWT) + bcrypt + cookies HttpOnly |
| Background tasks | Celery + Redis (+ beat) |
| Validación | Pydantic v2 |
| Migraciones | Alembic |
| Logging | Loguru |
| Métricas | prometheus-fastapi-instrumentator |
| Rate limiting | slowapi (backend Redis) |
| Gestor de paquetes | uv |

## Arquitectura

Clean Architecture / Hexagonal. Cada contexto se organiza en tres capas: `domain/` → `application/` → `infrastructure/`.

`src/` contiene **siete contextos de negocio** más un paquete transversal compartido:

| Paquete | Responsabilidad | Prefijo HTTP |
|---------|-----------------|--------------|
| `common` | Transversal: configuración, persistencia, middleware, workers, eventos, webhooks, health | — (`/health`, `/webhooks`, `/ws`) |
| `auth` | Tenants, autenticación y usuarios | `/auth` |
| `billing` | Suscripciones, pagos, webhooks del proveedor y cuotas | sin prefijo |
| `cattle` | Animales, protocolos, tipos de animal y parámetros | `/cattle` |
| `calendar` | Eventos de calendario | `/calendar` |
| `finance` | Insumos, compras, tipos de insumo y parámetros | `/finance` |
| `market` | Compradores y ventas | `/market` |
| `reports` | Reportes y exportación (PDF / XLSX) | `/reports` |

Puntos transversales relevantes:

- **Multi-tenant**: `common/infrastructure/persistence/tenant_context.py` y `tenant_aware_repository.py`; la fábrica de repositorios inyecta `tenant_id` y `by_filter`.
- **Unit of Work**: `common/infrastructure/persistence/uow.py`.
- **Eventos de dominio**: bus en `common/infrastructure/events/` con patrón outbox.
- **Fronteras de dependencias**: `scripts/check_architecture.py` reporta violaciones de capa y de imports entre contextos.

## Requisitos

- Python 3.12
- PostgreSQL
- Redis
- uv

## Configuración

La configuración vive en `Settings` (`src/common/infrastructure/core/_config.py`) y se lee desde `.env`.

```bash
cp .env.example .env
```

Variables sin valor por defecto (el arranque falla si faltan):

| Grupo | Variables |
|-------|-----------|
| Base de datos | `DB_URL`, `DB_POOL_RECYCLE` |
| Seguridad | `SECRET`, `JWT_ALGORITHM`, `COOKIE_DOMAIN` |
| Servidor | `DOMAIN` (formato `http://host:puerto`; de ahí salen host y puerto) |
| Redis / Celery | `REDIS_URL`, `BROKER_URL`, `RESULT_BACKEND_URL` |
| Email | `SMTP_SERVER`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD` |
| Pagos | `MP_*` (vacías por defecto) |

Variables con valor por defecto, entre otras: `ENVIRONMENT` (`development`, `staging`, `production`), `DEBUG`, `WORKERS` (`1`), límites de rate limiting, tamaño máximo de body (10 MB), CSP/HSTS, CORS y trusted hosts, TTLs de tokens, `AUDIT_RETENTION_DAYS` (180), `TRIAL_DAYS` (14), `LOG_LEVEL`, `PROMETHEUS_ENABLED`, `OBSERVABILITY_MIDDLEWARE_ENABLED`.

Validaciones que aplican fuera de `dev`: `SECRET` de al menos 32 caracteres y no débil, `DEBUG` en `False`, y sin comodín `*` en CORS ni en trusted hosts.

## Setup local

```bash
# Dependencias
uv sync

# Variables de entorno
cp .env.example .env

# Migraciones
uv run alembic upgrade head

# Servidor de desarrollo
uv run python server.py --dev
```

`server.py` es el entrypoint real y usa Granian. Exige `--dev` o `--prod` (mutuamente excluyentes) y requiere `DOMAIN` configurado. La cantidad de workers no se pasa por línea de comandos: se toma de `WORKERS` en el entorno.

```bash
# Producción
uv run python server.py --prod
```

Flags disponibles: `--workers-kill-timeout`, `--backlog` y `--backpressure`.

## Migraciones

```bash
# Aplicar todas las migraciones
uv run alembic upgrade head

# Aplicar o revertir mediante el helper del proyecto
uv run python scripts/migrate.py
uv run python scripts/migrate.py downgrade

# Generar una migración autogenerada
uv run python scripts/makemigrate.py "<mensaje>"
```

`alembic/env.py` importa los modelos de los ocho paquetes, por lo que la metadata de autogenerate queda completa.

## Background tasks

El app de Celery está en `src/common/infrastructure/workers/app.py` y registra tareas periódicas en `cron_tasks_register.py`:

| Tarea | Frecuencia |
|-------|-----------|
| `outbox_forwarder` | cada 60 segundos |
| `notify_upcoming_events` | diaria, a las 00:00 |
| `monthly_billing` | diaria, 02:00 UTC |
| `expire_trials` | diaria, 03:00 UTC |
| `reconcile_expired_subscriptions` | diaria, 04:00 UTC |

```bash
# Worker con beat en el mismo proceso (como en docker-compose)
uv run celery -A src.common.infrastructure.workers.app worker -B --loglevel=DEBUG
```

## Testing

Los tests se separan por contexto y por tipo:

```
tests/
├── unit/<contexto>/
├── integration/<contexto>/
├── factories/
├── mocks.py
└── conftest.py
```

`pyproject.toml` fija `asyncio_mode = "auto"`, `testpaths = ["tests"]` y `pythonpath = ["src"]`. La suite de integración levanta base de datos y Redis de test, y se saltea si PostgreSQL no está disponible.

```bash
# Suite completa
uv run pytest

# Con cobertura (source = src)
uv run pytest --cov=src

# Solo unitarios
uv run pytest tests/unit

# Solo integración
uv run pytest tests/integration
```

## Calidad

```bash
# Lint (config en ruff.toml, line-length 140)
uv run ruff check src/

# Formato
uv run ruff format --check src/

# Tipos
uv run pyright

# Fronteras de arquitectura
uv run python scripts/check_architecture.py
```

Los hooks de `pre-commit` ejecutan `ruff check --fix --unsafe-fixes` y `ruff format`.

## Capacidades transversales

- **Observabilidad**: request logging y correlation id (`common/.../middlewares/`); métricas Prometheus en `/metrics` cuando `PROMETHEUS_ENABLED` está activo.
- **Salud**: `GET /health` verifica base de datos y Redis (200 / 503).
- **Tiempo real**: `GET /ws/notifications` sobre pub/sub de Redis.
- **Webhooks salientes**: CRUD de suscripciones en `/webhooks` y dispatcher en `common/infrastructure/events/webhook_dispatcher.py`.
- **Seguridad**: security headers, HSTS, trusted hosts, límite de tamaño de body, compresión y CORS.
- **GDPR**: exportación de datos del usuario en `GET /auth/users/me/export` y borrado lógico.
- **Reportes**: `/reports`, `/reports/sales-summary` y exportación PDF/XLSX con feature gate.

## Estructura de carpetas

```
src/
├── common/          # transversal
├── auth/            # tenants, autenticación, usuarios
├── billing/         # suscripciones, pagos, cuotas
├── calendar/        # eventos de calendario
├── cattle/          # animales
├── finance/         # compras e insumos
├── market/          # compradores y ventas
├── reports/         # reportes y exportación
└── main.py          # construcción de la app FastAPI
```

Convenciones de nombres dentro de cada contexto: `application/uses_cases/<agregado>_cases/<nombre>_case.py` con un método `execute()`, `domain/services/<agregado>_services/`, y puertos privados `_*_repository_port.py` con barrel de exports.
