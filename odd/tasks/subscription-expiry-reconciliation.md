# Reconciliación de suscripciones vencidas

Cierra el hueco 1 del feature gate: nadie pasa a vencido una suscripción `ACTIVE` cuyo
`current_period_end` ya pasó, y el gate solo mira `status`, así que un webhook de billing
perdido deja al tenant con acceso al plan indefinidamente.

Decisión cerrada: sin período de gracia. Estado inicial: `ExpireTrialsBatchCase` ya resuelve
el caso `TRIAL`; `is_expired()` existe y no lo llama nadie; no hay consulta de `ACTIVE`
vencidas.

## Specs

S1. Sin gracia, downgrade directo, verbatim del usuario:

> Downgrade directo a FREE, sin gracia

S2. Transición exacta y única: `ACTIVE` con `current_period_end < now()` → `status = EXPIRED`
y `plan_id = FREE` en la misma escritura. La escritura es un `UPDATE` condicional único
(`expire_if_still_lapsed`) que lleva la elegibilidad en el `WHERE`, no un read-then-write: una
suscripción renovada entre la consulta y la escritura queda intacta. No se introduce estado
intermedio, columna de gracia ni notificación.

S3. Elegibilidad por SQL, no por entidad: nuevo método de puerto `list_expired_active()` que
filtra `status == ACTIVE` y `current_period_end < now()`, espejo de `list_expired_trials()`
(`src/billing/infrastructure/persistence/repositories/subscriptions.py:120-129`). Es
idempotente por estado: una fila ya reconciliada no vuelve a entrar.

S4. Patrón de lote heredado, sin inventar: `uow_factory()`, `uow.bypass_filter = True`,
`commit` por fila, `rollback` + `log.exception` por fila sin abortar el lote, y retorno
`{"processed", "succeeded", "failed", "skipped"}`. Una fila que ya no cumple la elegibilidad
se registra como `skipped`, sin commit, sin rollback y sin contar como fallo. Si no existe el
plan FREE, no-op con `log.warning`.
Referencia: `src/billing/application/uses_cases/trial_cases/expire_trials_batch_case.py:43-93`.

S5. Ejecución periódica con la convención existente: task delgada `@shared_task` en
`src/billing/infrastructure/workers/`, su módulo agregado a `autodiscover_tasks`
(`src/common/infrastructure/workers/app.py:22-30`) y entrada propia en
`src/common/infrastructure/workers/cron_tasks_register.py`. Horario fuera del de
`expire_trials` (`crontab(hour=3)`) y del de `monthly_billing` (`hour=2`).

S6. Cierre en request-time, independiente del lote: `is_feature_entitled()` debe negar cuando
la suscripción está vencida y no solo cuando no está activa. Hoy
`src/billing/application/ports/tenant_entitlements.py:61` consulta únicamente
`subscription.is_active()`; `is_expired()` (`src/billing/domain/entities/subscriptions.py:34-40`)
ya existe y no tiene llamadores.

S7. El trial vencido se cierra en request-time también: `is_expired()` hoy solo compara
`current_period_end`, y las filas `TRIAL` no están obligadas a tenerlo
(`subscriptions.py:27-28`), así que un trial vencido sigue concediendo PRO hasta que corre
el lote nocturno — o para siempre si no corre. La regla pasa a incluir `trial_end` para
`TRIAL`.

S8. Fuera de alcance: webhooks, `PAST_DUE`, `CANCELED`, el flujo de pago y cualquier cambio a
la matriz de planes.

S9. Cobertura mínima: una fila, varias filas, ninguna fila, plan FREE ausente, fallo de una
fila que no aborta el lote (caso); invocación y registro de la task (task); gate con
suscripción `ACTIVE` vencida y con `TRIAL` vencido (unit del gate); y un caso de integración
que pruebe el 403 `plan_required_error` con `current_period_end` en el pasado sin correr el
lote (integración).

## Tasks

| ID | Specs | Tarea | Ruta | Commit |
| --- | --- | --- | --- | --- |
| T1 | S3 | `list_expired_active()` en el puerto y en el repositorio SQL | inline | c0e479a |
| T2 | S2 S4 | `ReconcileExpiredSubscriptionsBatchCase` | inline | 50e8885 |
| T3 | S5 | Task periódica y entrada de beat | inline | f86c804 |
| T4 | S6 | `is_expired()` en la decisión del gate | inline | 53ae6b2 |
| T5 | S7 | `trial_end` en `is_expired()` para `TRIAL` | inline | 53ae6b2 |
| T6 | S9 | Cobertura unitaria y de integración | inline | c0e479a..53ae6b2 |

## Log

L1. Pedido del usuario, verbatim:

> Ok, lleva todo a main y luego empezamos a planificar el tema de los huecos

L2. Punto de partida registrado: `feat/pro-feature-gate` se llevó a `main` con fast-forward
(`2582e01`), árbol limpio, 12 commits adelante de `origin/main` y nada empujado. El hueco 1
estaba documentado en `odd/tasks/pro-feature-gate.md` L7 y L8.

L3. Evidencia que cambia el alcance respecto de la descripción original del hueco: no es solo
`ACTIVE`. `is_active()` devuelve verdadero para `TRIAL`
(`src/billing/domain/entities/subscriptions.py:30-32`) e `is_expired()` no mira `trial_end`,
así que el trial vencido también concede acceso hasta la corrida nocturna. Se incorpora como
S7 en lugar de dejarlo como deuda.

L4. Decisiones del usuario en la planificación, verbatim:

> Downgrade directo a FREE, sin gracia

Consecuencia aceptada: el tenant cae a FREE en la misma corrida en que se detecta el
vencimiento, sin ventana de acceso al plan anterior.

L5. Verificación del patrón antes de escribir specs: el lote de trials no llama métodos de
dominio, muta con `replace` y `update` (`expire_trials_batch_case.py:65-70`); `mark_as_canceled()`
sigue sin llamadores y no se usa aquí.

L6. Autorización del usuario, verbatim:

> Hueco 1: expiración de suscripciones

L7. Corrección de estado antes de implementar: la tabla de tareas marcaba `Commit: sí` en
T1–T6 sin que exista ningún commit de esta feature (verificado: `git log --oneline`, solo
`4fae057` la menciona como planificación). Se corrige a `no`; las tareas quedan cerradas
únicamente cuando su commit exista en la rama.

L8. Commits por unidad de trabajo en `feat/subscription-expiry-reconciliation`: `c0e479a`
(T1), `50e8885` (T2), `f86c804` (T3), `53ae6b2` (T4+T5). La cobertura de T6 viaja con la
unidad que la hace pasar, no como commit aparte. Frontera de revisión: 628 líneas autoradas
en 4 commits, por encima del corte de ~400; al publicar conviene PR encadenado, no un único
bloque. El commit `53ae6b2` es el único que cambia comportamiento observable en request-time
y es el candidato natural para la revisión nativa del rango.

L9. Evidencia de verificación del padre, tras los commits: `pytest tests/unit` 1163 passed
(base 1148, +15 tests nuevos), `pytest tests/integration/billing/test_feature_gate_api.py`
6 passed con PostgreSQL accesible en localhost:5432, y `scripts/check_architecture.py` en
17 violaciones / 31 seams permitidos — idéntico al conteo base, con el seam nuevo del worker
registrado en `cron_tasks_register.py`. S1 y S8 se cumplen estructuralmente: no hay periodo de
gracia, estado intermedio, notificación, ni cambios a webhooks, `PAST_DUE`, `CANCELED`, flujo
de pago o matriz de planes. Fuera de alcance por decisión: nada de esto se empuja ni se publica
sin orden explícita del usuario.

L10. Revisión nativa del rango `4fae057..HEAD`, lineage `review-1ae7d38e59d9062d`: tres lentes
(risk, resilience, reliability) y el refuter devolvieron un único hallazgo severo, `R4-lost-update`
(CRITICAL, inferencial, introducido): el lote escribía la fila completa desde una foto tomada por
la consulta, así que una renovación concurrente quedaba pisada por el `EXPIRED/FREE` obsoleto.
Corrección en `c1a5b6d` (191 líneas de diff, dentro del presupuesto de 200): escritura condicional
única `expire_if_still_lapsed` con la elegibilidad en el `WHERE`, contador `skipped` y test que
fija que una suscripción renovada no se degrada. S2 y S4 se reescriben para reflejar el mecanismo
vigente; el resto de specs no cambia. Verificación tras la corrección: unit 1167, integración del
gate 6, arquitectura 17 violaciones / 31 seams.
