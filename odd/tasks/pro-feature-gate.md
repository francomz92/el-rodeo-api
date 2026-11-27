# PRO Feature Gate

Gate de entitlements por plan sobre las funcionalidades PRO, resuelto en request-time
sobre el estado de la suscripción. Reemplaza la idea de un middleware genérico por método
HTTP y deja de depender de que Celery propague capacidades.

Decisiones cerradas: matriz de planes, granularidad de claves, status HTTP, seed y fuente
de uso para cuotas. Estado inicial: el modelo existe (`plans.features`, `plans.quotas`,
`ITenantPlanReader`, `CheckQuotaCase`) pero **nada se lee para gatear**.

## Specs

S1. Matriz de planes, verbatim del usuario:

> La primera opcion "Nucleo de ganado gratis" me parece bien salvo que el Calendario
> deberia ser solo lectura la el plan FREE, porque esto introduce mas servicios para el
> cliente como las notificaciones y alertas de proximidad de algun evento, me parece que
> es una caracteristica de deberian tener los clientes PRO+

Derivado: FREE = cattle.read+write, calendar.read. PRO = + calendar.write, finance.*,
market.*, reports.read. ENTERPRISE = + reports.export. `billing` y `auth` nunca se gatean.

S2. Granularidad de claves, verbatim:

> Por módulo y acción (~10 claves)

Conjunto cerrado de 10 claves: `cattle.read`, `cattle.write`, `calendar.read`,
`calendar.write`, `finance.read`, `finance.write`, `market.read`, `market.write`,
`reports.read`, `reports.export`.

S3. Status de bloqueo, verbatim:

> 403 + error.code distinguible

Contrato exacto de respuesta:

```json
HTTP 403
{
  "success": false,
  "error": {
    "code": "plan_required_error",
    "message": "Esta funcionalidad requiere el plan PRO",
    "details": [
      {"field": "plan_type", "message": "actual: free, requerido: pro"}
    ]
  },
  "timestamp": "..."
}
```

S4. Contenido del seed, verbatim:

> Features + quotas con límites sugeridos

`FREE animals=50 users=2` · `PRO animals=100 users=10` · `ENTERPRISE animals=-1 users=-1`.
`-1` significa ilimitado.

Corrección posterior: este documento declaraba `FREE animals=50 users=2` y
`PRO animals=-1 users=10` mientras el seed tenía `15/2` y `100/5`. Decisión del usuario sobre
cuál es la verdad, verbatim:

> No no, para el FREE que sean 50 animales y 2 usuarios, para el PRO 100 animales y 10
> usuarios, hace consistente esto en el proyecto

Se corrige el seed para que coincida (`data/plans_data.sql`), porque el seed es el dueño de
la verdad y ahora ambos coinciden; el detalle queda en `quota-enforcement.md` L19.

S5. Fuente del uso para cuotas, verbatim:

> Contar desde la tabla dueña del recurso

No se usa `subscription.metadata[resource]` como contador. El uso se cuenta con un SELECT
sobre la tabla que posee el recurso, con los mismos filtros del dominio.

S6. Vigencia en request-time, verbatim:

> 5. Me parece bien evitar el problema de propagacion.

El gate lee el estado de la suscripción en la petición. No se copian capacidades a la
organización ni se cachean entre requests. La degradación por `expire_trials_task` surte
efecto en el request siguiente.

S7. Separar cálculo de UoW, verbatim:

> 3. Solo aparece en tests por lo que veo, pero cuando se implemente siguiendo el patron de
> inyeccion de dependencias que tenemos, seguiriamos con el mismo problema? Igualmente
> coincido con que hay que extraer la logica de negocion como el calculo en algun servicio
> o incluso en el dominio.

Restricción derivada y verificada: 69 de 77 casos de uso hacen `async with self.uow`, y
`UnitOfWork.__aexit__` llama `dispose()` → `db.close()` en salida limpia
(`src/common/infrastructure/persistence/uow.py:103-106`). El UoW es request-scoped
(`dependencies/uow.py:10-18`), así que **todo** caso de uso comparte la misma instancia.
Por lo tanto:
- el dependency del gate NO puede entrar/salir de `async with uow`; usa el UoW inyectado
  directamente para leer;
- el cálculo de cuota debe salir del caso de uso a un servicio/dominio puro sin UoW.

S8. Forma de la compuerta, verbatim:

> 6. Estoy de acuerdo con las recomendaciones.

Un dependency factory gemelo de `require_role` (`auth_dependencies.py:116-130`), aplicable
por router o por endpoint. Se aplica por router donde todo el router es PRO.

S9. Semántica fail-closed: una feature presente con `enabled: false` se trata igual que
una feature ausente: denegada. Sin suscripción o sin plan resoluble → denegado para
features PRO, sin excepción.

## Tasks

| ID | Specs | Tarea | Ruta | Commit |
| --- | --- | --- | --- | --- |
| T1 | S1 S2 S4 | Seed del catálogo `data/plans_data.sql` | inline | sí |
| T2 | S5 S7 | Extraer cálculo de cuota a servicio de dominio + puerto de uso por recurso, implementado contando desde la tabla dueña | writer | sí |
| T3 | S3 | `PlanRequiredError` (403, `plan_required_error`) + entrada en el mapa de status | inline | sí |
| T4 | S6 S8 S9 | Dependency `require_feature` / `require_plan`, lectura sin poseer el UoW | writer | sí |
| T5 | S1 S2 S8 | Cablear el gate en routers y endpoints según la matriz | writer | sí |
| T6 | S1-S9 | Cobertura de integración y unitaria de cada punto de enforcement | writer | sí |
| T7 | S1 | Chequeo de plan por tenant en `NotifyUpcomingEventsCase` (las alertas no pasan por HTTP) | pendiente | sí |

Pendiente de decisión, registrado como deuda y NO parte de este feature:
`quota_exceeded_error` sigue mapeando a 429 (`domain_errors.py:27`) y colisiona con slowapi.

## Log

L1. Pedido original del usuario, verbatim:

> Decime si existe algun middleware o algun mecanismo para controlar el accesso o
> disponibilidad a las funcionalidades PRO, porque estoy pensando que luego del TRIAL si se
> modifica el plan o las capacidades de una Organización y se lo maneja con una tarea en
> Celery, pero no se si el sistema contempla este cambio en las funcionalidades PRO, y si lo
> hace no se como lo hace. Lo primero que pense es en hacer un middleware para controlar las
> peticiones POST/PUT/PACH/DELETE/OPTIONS y realizar el control ahí, pero es muy generalista
> y no se si sea lo ideal, aparte no controlaria la descarga de los reportes tampoco y otros
> GETs importantes. Solo quiero que me informes

L2. Corrección del usuario sobre la exploración previa:

> De hecho si existe el directorio tests/ en la raiz de este proyecto.

Evidencia: `.gitignore:24` contenía `tests`, por lo que `find`/`grep` gitignore-aware y el
índice de CodeGraph omitían 216 archivos. `git ls-files tests` = 0. El usuario comentó la
línea; el stageo sigue pendiente.

L3. Decisión de enfoque, verbatim:

> 4. Crea el .sql para poblar estos recursos y de esta manera retomamos el enfoque mas
> robusto, en cuanto a las reglas o compocion que deban tener preguntamelo y dame
> sugerencias.

L4. Cierre de decisiones, verbatim:

> El orden propuesto esta bien, pero antes resolvamos las desiciones del punto 7

L5. Hallazgo bloqueante para el diseño: `CheckQuotaCase` abre su propio
`async with self.uow` (`check_quota_case.py:46`) y no tiene llamadores en `src`; solo
aparece en tests. Con el UoW compartido por request, invocarlo junto a otra operación
cerraría la sesión compartida.

L6. Evidencia de que el modelo está vacío y desconectado: `plans.features`/`plans.quotas`
existen como JSONB desde `alembic/versions/4f9ec048c063_.py:69-70`, ninguna migración ni
script inserta filas, `PlanRepository` es de solo lectura, y el stub de tests devuelve
`features=[]`, `quotas=[]`. `SubscriptionEntity.is_expired()`/`is_active()` no se llaman en
`src`. `get_current_by_tenant` no filtra por estado.

L7. Auditoría posterior al cierre (solidez del contrato + código huérfano). Hallazgos:

- Contrato HTTP: sólido. Autenticación corre antes del gate (401 antes de 403); el gate
  falla cerrado (error de DB propaga 500, nunca permite); una sola query sin N+1; sin
  `async with` sobre el UoW compartido; método↔tipo `.read`/`.write` consistente en los 12
  routers; orden `require_role` → `require_feature` uniforme. Único defecto propio:
  `_reports.py` no declaraba `responses={401,403}` como sus 11 hermanos. Corregido y
  verificado en el OpenAPI generado.
- Deuda de contrato no tocada: el 403 se documenta como `{}` sin schema de error en los 12
  routers (preexistente, afecta a todo 403, no solo a los de plan). El mensaje de plan
  revela nombres de plan al tenant con plan conocido; la rama sin suscripción no.
- Huérfanos verificados: `SubscriptionEntity.can_cancel()` y `mark_as_canceled()` (cero
  llamadas) y `GetCheckQuotaCase` (alias de DI, cero importadores). Decisión del usuario:
  la cancelación se implementará más adelante, así que los dos métodos de dominio se
  conservan como esqueleto; el alias se conserva como punto de cableado de la cuota.
  `is_expired()` se conserva: es la lógica de la tarea de reconciliación pendiente.
- Hueco 1 (suscripciones): nadie expira `ACTIVE` con `current_period_end` vencido.
  `ExpireTrialsBatchCase` solo procesa `TRIAL`. Los webhooks extienden el período o marcan
  `PAST_DUE`; si el webhook no llega, el estado queda `ACTIVE` y el gate —que consulta solo
  `status`— concede acceso indefinidamente. El gate es correcto: la fuente de verdad es el
  estado, mantenido por billing. El arreglo es una tarea de reconciliación con decisiones
  de negocio (gracia, downgrade, aviso previo).
- Hueco 2 (cuotas): la refactorización de T2 extrajo la política y creó el puerto y los
  contadores, pero **ningún camino de producción construye `CheckQuotaCase`**: solo lo
  construye `quota_dependencies.py`, al que solo importa su test. Consecuencia: las quotas
  del catálogo de planes no se aplican en ningún endpoint todavía. Es el mismo hecho que
  L5, ahora con la consecuencia explícita. El cableado por endpoint queda para la rama de
  huecos.
- Verificación al cierre de la auditoría: `tests/unit` 1148 passed, `tests/integration`
  281 passed, sin overrides de entorno.

L8. Commits en la rama `feat/pro-feature-gate`, cada uno verificado con `tests/unit` verde
antes de avanzar. Los huecos 1 y 2 quedan fuera, para su propia rama.

| Commit | Contenido | Tareas |
| --- | --- | --- |
| `afe2ce6` | feat(billing): seed del catálogo de planes | T1 |
| `cd5fe4e` | feat(billing): `PlanRequiredError` mapeado a 403 | T3 |
| `49a8862` | refactor(billing): política de cuota detrás de un puerto de uso | T2 |
| `2364335` | feat(billing): lector de entitlements y `require_feature` | T4 |
| `abb2bc1` | test(integration): seed consolidado y `base_url` en localhost | T8 |
| `bb91638` | feat(api): gate en 45 endpoints y su inventario congelado | T5, T6 |
| `1742bcc` | feat(calendar): plan obligatorio en notificaciones | T7 |

Slice: 7 commits, ~3575 líneas cambiadas desde `main` (incluye 216 del SQL de seed y el
volumen de tests de integración). Excede el slice de ~400 líneas, así que la entrega se
publica como rama con historia por unidad, no como un único diff. No se empujó nada.
Fuera de los commits, por decisión del usuario: `pyproject.toml`, `ruff.toml`, `odd/` y el
borrado de `pyrightconfig.json`, que no pertenecen a este feature.

L9. Pedido del usuario, verbatim:

> Commitea lo que falta tambien

Se commitearon los pendientes como tres unidades separadas, encima de `1742bcc` en la
misma rama, sin tocar los hashes del feature:

| Commit | Contenido |
| --- | --- |
| `3ec4a80` | chore(tooling): config de pyrefly en `pyproject.toml` + borrado de `pyrightconfig.json` |
| `f16cac5` | chore(ruff): `ignore = ["EXE", "BLE"]` |
| `1d7dd79` | docs(odd): `architecture/conventions.md` y los 8 documentos de tareas |

Verificación: los tres TOML parsean (`tomllib`), `ruff check src` sale 0 sin violaciones con
la nueva config, `tests/unit/billing` 254 passed. Nota: `pyrefly` aparece solo como tabla
`[tool.pyrefly]`, no está declarado como dependencia de desarrollo.

Límite de slice acumulado: 10 commits y ~4789 líneas desde `main`. Si la entrega se publica
como PR, los tres commits de tooling y docs van primero y separados del gate; conviene
decidir si salen como PR propio.
