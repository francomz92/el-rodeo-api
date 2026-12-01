# Backlog de hallazgos de revisión

Hallazgos que la revisión nativa declaró **no bloqueantes** para su candidato. No reabren la
revisión que los produjo ni autorizan cambios por sí mismos: son trabajo propio, con su
especificación y su prueba.

Origen: lineage `review-1ae7d38e59d9062d`, rango `4fae057..ce67d80` (hueco 1, reconciliación de
suscripciones vencidas), estado `approved` con autoridad consumida. Las afirmaciones se copian
verbatim del acta; el texto en inglés es de los revisores, no una traducción.

## Specs

S1. Ningún hallazgo de este documento bloquea la entrega del rango que lo originó.
S2. Cada hallazgo se resuelve con su propia prueba que falla antes del cambio y pasa después.
S3. Un hallazgo que resulte ser preexistente y no introducido por el cambio se documenta como
deuda y no se corrige dentro de un feature ajeno.

## Hallazgos

| ID | Lente | Severidad | Ubicación | Estado |
| --- | --- | --- | --- | --- |
| R1-dual-clock-eligibility | risk | SUGGESTION | `src/billing/infrastructure/persistence/repositories/subscriptions.py:136` | resuelto `e6233cc` |
| R1-task-wrapper-failure-summary | risk | WARNING | `src/billing/infrastructure/workers/_reconcile_expired_subscriptions_task.py:35-39` | resuelto `af4e12d` |
| R3-1 | reliability | WARNING | `src/billing/infrastructure/workers/_reconcile_expired_subscriptions_task.py:35-39` | resuelto `af4e12d` |
| R3-2 | reliability | SUGGESTION | `tests/unit/billing/infrastructure/persistence/test_subscription_repository.py:291` | resuelto `ec60896` |
| R3-3 | reliability | SUGGESTION | `src/billing/domain/entities/subscriptions.py:45` | resuelto `5b02bec` |

### R1-dual-clock-eligibility

> The two enforcement points decide 'past its period' from different clocks: the SQL query uses
> the database server's now() while the request-time gate uses the application process clock.
> Under clock skew the batch and the gate disagree about the same row, so a subscription can be
> downgraded while the gate still considers it current, or stay ACTIVE after the gate already
> denies it. Both paths are deny-safe in the security direction, but the single eligibility rule
> is split across two time sources; consider deriving both from one clock.

Resolución propuesta: una sola fuente de tiempo para la regla. O el gate compara contra el reloj
de la base en la misma lectura, o la consulta del lote usa el reloj de la aplicación. Decidir cuál
antes de escribir: la opción de la base es más robusta frente a desfase entre procesos, la de la
aplicación evita un viaje extra por request.

### R1-task-wrapper-failure-summary y R3-1

Dos lentes describen el mismo defecto: un fallo inesperado del lote se reporta igual que una
corrida vacía y saludable.

> The Celery wrapper converts any unexpected failure into the same summary a healthy empty run
> returns (processed=0, succeeded=0, failed=0). The use case also returns that identical dict when
> there is nothing to reconcile, so the monitoring surface the docstring advertises cannot
> distinguish 'reconciliation ran and found nothing' from 'reconciliation crashed', and a nightly
> job that fails every night still looks successful. The exception is logged, but no failure is
> signalled to the task result or beat status.

> The Celery wrapper catches every Exception from ReconcileExpiredSubscriptionsBatchCase and
> returns {"processed": 0, "succeeded": 0, "failed": 0}. An unexpected failure (UoW construction
> or DB outage) is therefore reported to Celery and to any consumer of the return value as a clean
> empty run, indistinguishable from 'nothing to do'; only the log line carries the failure. The
> new test test_case_failure_returns_zeroes_without_raising codifies this masking behavior.

Resolución propuesta: dejar que la excepción llegue a Celery (estado `FAILURE`, visible en beat y
en Flower) o devolver un resumen que distinga el fallo, por ejemplo un campo `error`. Ajustar el
test que hoy fija el enmascaramiento. Aplica también al wrapper de trials, que tiene la misma
forma: decidir si se corrige en ambos o solo en el nuevo.

### R3-2

> The new SQL test asserts only that subscriptions.status and subscriptions.current_period_end <
> now() appear in the compiled statement and that 'active' is bound; it never asserts the
> current_period_end IS NOT NULL guard added at
> src/billing/infrastructure/persistence/repositories/subscriptions.py:135. Removing that guard
> would leave the test green, so that branch of the new query remains unproved.

Resolución propuesta: añadir la aserción del guard `IS NOT NULL` al test del SQL emitido.

### R3-3

> The new TRIAL branch only fires when trial_end is not None. A TRIAL row with trial_end=None (the
> new docstring itself says __post_init__ does not require a period end for TRIAL) and
> current_period_end=None still returns is_expired() == False, so the request-time gate keeps
> granting that plan indefinitely. The added entity tests cover only past/future trial_end, not
> the None boundary.

Resolución propuesta: decidir la regla para `TRIAL` sin `trial_end` ni `current_period_end`. La
lectura defendible es negar (fail-closed: un trial sin fecha de fin no es un trial válido), pero
eso puede romper filas existentes; requiere contar primero cuántas filas están en ese estado.

## Tasks

| ID | Specs | Tarea | Ruta | Commit |
| --- | --- | --- | --- | --- |
| T1 | S2 R3-3 | Decidir y fijar la regla de `TRIAL` sin fechas, con conteo previo de filas afectadas | hecho | `5b02bec` |
| T2 | S2 R1/R3-1 | Dejar de enmascarar el fallo del lote en el wrapper de Celery (decidir alcance: solo reconciliación o también trials) | hecho | `af4e12d` |
| T3 | S2 R3-2 | Pinchar el guard `current_period_end IS NOT NULL` en el test del SQL | hecho | `ec60896` |
| T4 | S2 R1 | Unificar la fuente de tiempo de la elegibilidad entre lote y gate | hecho | `e6233cc` |

## Log

L1. Pedido del usuario, verbatim:

> Primero mergeemos esto a main, despues quiero que abordemos los huecos faltantes, tambien
> recopilemos y guardemos los riesgos que encontraste para resolverlos luego

L2. Origen: el acta de la revisión aprobada del hueco 1. Los cinco hallazgos venían marcados
`disposition: informational`; ninguno abrió corrección ni reabre esa revisión.

L3. Decisión de T1, verbatim del usuario: «Fail-closed: negar». Conteo previo: la base de
desarrollo tiene 1 fila `TRIAL` y 0 sin `trial_end` ni `current_period_end`, así que la regla no
rompe ninguna fila existente. El enum se persiste en minúsculas (`trial`), dato que el conteo
descubrió al fallar la primera consulta.

L4. Decisión de T2, verbatim: «Propagar en ambos wrappers». Alcance: `expire_trials_task` y
`reconcile_expired_subscriptions_task`. El wrapper de facturación mensual queda fuera porque el
hallazgo no lo cubre y tiene su propia semántica de cliente de pagos.

L5. Decisión de T4, verbatim: «Reloj de la base en ambos». La lectura de entitlements captura
`now()` en la misma consulta y el gate pasa ese instante a `is_expired`, que pasa a ser función
pura de un tiempo de referencia explícito.

L6. T3 se probó por mutación: eliminando el guard de la consulta el test falla en esa aserción
exacta; restaurado, pasa. La aserción no es decorativa.

L7. Verificación final del backlog: unit 1234 passed, integración 301 passed, arquitectura
17 violaciones / 36 seams / 0 diagnósticos, ruff limpio.
