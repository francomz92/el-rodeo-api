# Enforcement de cuotas por plan

Cierra el hueco 2 del feature gate: la política de cuota, el puerto de uso por recurso y los
contadores existen y están probados, pero ningún camino de producción construye
`CheckQuotaCase`, así que los límites del catálogo de planes no se aplican en ningún
endpoint.

Decisión cerrada: 409 como contrato de rechazo, límites del seed actual, y modo solo-lectura
por encima del límite. Estado inicial: `quota_dependencies.py` solo lo importa su test;
`CheckQuotaCase` lanza `ValueError` cuando no hay suscripción.

## Specs

S1. Puntos de enforcement iniciales, limitados a los recursos que ya tienen contador: alta de
animales (`POST /animals`) cuenta `animals` con `AnimalUsageCounter` (animales no vendidos) y
alta de usuarios (`POST /auth/invite`) cuenta `users` con `UserUsageCounter` (usuarios
activos). No se inventan contadores nuevos en esta rama.

S2. Solo-lectura por encima del límite, verbatim del usuario:

> Forzar solo-lectura por encima del límite

Derivado obligatorio para que la regla no deje al tenant atrapado: **las operaciones que
reducen el uso se permiten siempre** — vender un animal (pasa a `SOLD`, baja el conteo) y
desactivar un usuario —, y se bloquean las que mantienen o aumentan el uso. Sin esta
excepción, un tenant sobre el límite no podría regularizarse, porque vender también es una
escritura.

S3. Contrato de rechazo, verbatim del usuario:

> 409 quota_exceeded_error

`QuotaExceededException` (`src/billing/domain/exceptions.py:10-18`) pasa a mapearse a 409 en
`src/common/infrastructure/presentation/middlewares/exceptions_handlers/domain_errors.py:15-30`,
separando el límite de negocio del 429 de slowapi. El `error.code` sigue siendo
`quota_exceeded_error` y el payload conserva recurso, límite y uso actual.

S4. Límites vigentes, verbatim del usuario:

> Los del seed actual

`FREE animals=50 users=2`, `PRO animals=100 users=10`, `ENTERPRISE -1/-1`
(`data/plans_data.sql:103-106,134-137,164-167`). Se corrigen las specs S4 del feature anterior
(`odd/tasks/pro-feature-gate.md`) para que no contradigan el seed.

S5. Fail-closed sin 500: la ausencia de suscripción o de plan resoluble responde
`PlanRequiredError` (403 `plan_required_error`), nunca `ValueError`
(`check_quota_case.py:68-74`). Un error de base de datos durante el chequeo propaga, no
permite.

S6. Atomicidad: el conteo y el alta se resuelven en la misma transacción con exclusión mutua
por `(tenant, recurso)`, para que dos altas concurrentes no pasen ambas. El lock se toma sobre
la transacción del request y se libera al confirmar; no se introduce caché de uso.

S7. `-1` es ilimitado y no consulta el contador (`quota_policy.py:44-46` ya lo implementa;
la dependencia no debe gastar la query).

S8. Orden y forma de las dependencias: `require_role` → `require_feature` → `require_quota`,
y el gate de cuota no entra ni sale de `async with uow` porque comparte el UoW del request
(S7 del feature anterior).

S9. Clasificación explícita del eje crecimiento/reducción. Este documento mantiene la tabla
de endpoints de escritura de los agregados gateados, cada uno como `grow`, `shrink` o `neutral`:

| Agregado | `grow` | `shrink` | `neutral` |
| --- | --- | --- | --- |
| animales | alta, reactivación | venta, eliminación | edición de datos del animal |
| usuarios | invitación | desactivación | asignación de rol, edición de datos del usuario |

Corrección de L18: la asignación de rol estaba agrupada con la invitación en `grow`, y no
lo es — un cambio de rol no mueve a ningún usuario dentro ni fuera del conteo. Va a
`neutral`.

En modo solo-lectura se bloquean `grow` y `neutral`, y se permiten `shrink` y toda lectura.
Un test de inventario verifica que todo endpoint de escritura del agregado esté clasificado:
un endpoint sin clasificar rompe el test, no queda silenciosamente abierto.

S10. Observabilidad: cada rechazo deja un log con `tenant_id`, `resource`, `limit` y `usage`.

S11. Fuera de alcance: contadores nuevos para otros recursos, migración del esquema de planes,
facturación por exceso y cuotas por usuario individual.

## Tasks

| ID | Specs | Tarea | Ruta | Commit |
| --- | --- | --- | --- | --- |
| T1 | S3 | Remapear `QuotaExceededException` a 409 y fijar el payload | inline | bda1203 |
| T2 | S5 | `CheckQuotaCase` sin `ValueError`: sin suscripción → `PlanRequiredError` | inline | 76dc140 |
| T3 | S6 | Exclusión mutua por `(tenant, recurso)` alrededor de conteo + alta | writer | 76dc140 |
| T4 | S1 S8 | Dependencia `require_quota` sin poseer el UoW | writer | 60561bc |
| T5 | S1 | Cableado en `POST /animals` y `POST /auth/invite` | writer | 60561bc |
| T6 | S2 S9 | Modo solo-lectura por encima del límite y tabla de clasificación | writer | 8f7bb01, bd0b6fd |
| T7 | S9 | Test de inventario contra los routers | inline | f412777 |
| T8 | S4 | Alinear S4 del feature anterior con el seed | inline | no |
| T9 | S9 | Cobertura: en el límite, sobre el límite, sin suscripción, ilimitado, concurrencia | writer | f412777, a240c85 |
| T10 | S10 | Log de cada rechazo con `tenant_id`, `resource`, `limit` y `usage` | writer | 8f7bb01 |

## Log

L1. Pedido del usuario, verbatim:

> Ok, lleva todo a main y luego empezamos a planificar el tema de los huecos

L2. Punto de partida: hueco 2 documentado en `odd/tasks/pro-feature-gate.md` L5 y L7. Evidencia
confirmada en la planificación: `quota_dependencies.py:25-42` no tiene importadores de
producción; `AnimalUsageCounter` (`src/cattle/infrastructure/adapters/animal_usage_counter.py:17,27-38`)
y `UserUsageCounter` (`src/auth/infrastructure/adapters/user_usage_counter.py:16,26-37`)
cuentan contra la tabla dueña, como exige S5 del feature anterior.

L3. Decisiones del usuario en la planificación, verbatim:

> Forzar solo-lectura por encima del límite

> 409 quota_exceeded_error

> Los del seed actual

L4. Interpretación registrada de S2, sujeta a corrección del usuario: la elección literal
(solo-lectura) es inaplicable sin excepción porque la única forma de bajar el conteo de
animales es vender, y vender es escritura. Se resolvió permitiendo las operaciones que
reducen el uso. Si el usuario prefiere la lectura estricta (bloquear también la venta), el
tenant queda sin vía de regularización y S2 cambia.

L5. Divergencia detectada entre documentos: S4 de `pro-feature-gate.md` declaraba
`FREE animals=50 users=2` y `PRO animals=-1 users=10`, mientras el seed commiteado tiene
`15/2` y `100/5`. Decisión: vale el seed; el documento anterior se corrige en T8.

L6. Riesgo señalado antes de empezar: la rama B toca el camino de alta de animales y de
usuarios, que es el camino de escritura más usado del producto. El cableado va con T1–T5
antes que el modo solo-lectura (T6), para que cada paso sea revisable por separado.

L7. Autorización de implementación, verbatim:

> Primero mergeemos esto a main, despues quiero que abordemos los huecos faltantes, tambien
> recopilemos y guardemos los riesgos que encontraste para resolverlos luego

L8. Corrección de estado antes de la primera escritura: la columna `Commit` de la tabla de
tareas decía `sí` sin que existiera un solo commit de este feature (la rama no se había
creado). Se corrige a `no`; se actualizará commit a commit, verificando contra git y no
contra la intención.

L9. Rutas reales verificadas antes de cablear: el alta de animales vive en
`src/cattle/infrastructure/presentation/routers/_animals.py` (`POST /cattle/animals`), no en
el path que suponía la planificación; la invitación, en
`src/auth/infrastructure/presentation/routers/_tenants.py` (`POST /auth/invite`).

L10. Decisión sobre los seams de arquitectura (T4/T5 los introducen; el script es del padre):
se añaden tres entradas a `ALLOWED_CROSS_CONTEXT_SEAMS` —`_animals.py` y `_tenants.py` hacia
`quota_dependencies`, y `quota_dependencies` hacia `auth_dependencies`—, por la misma razón
que el seam del lote de vencimientos: son la consecuencia mecánica de un import que S1 y S8
exigen, no un debilitamiento del guardián. Resultado: 17 violaciones / 34 seams / 0
diagnósticos, la misma cuenta de violaciones que la base.

L11. Evidencia de T1–T5: unit 1192 passed (base 1167, +25), integración del enforcement 7
passed incluida la concurrencia real, arquitectura 17/34/0, ruff limpio. La suite de
integración completa da 1 fallo en `test_create_animal_type_returns_422_on_missing_name`,
reproducido también en la base con el mismo par de archivos
(`test_animals_api.py` y luego `test_animal_types_api.py`): es contaminación de orden
preexistente —un test deja un tipo de animal con nombre vacío y el siguiente recibe 409—
que no introduce este feature. Queda como deuda de tests.

L12. Riesgos que T1–T5 dejan abiertos, para T6 y T9: `pg_advisory_xact_lock` no tiene
timeout, así que un request que se cuelgue retiene el mutex hasta cerrar su transacción;
S10 (log de cada rechazo) no tiene tarea asignada en la tabla; y un tenant sin suscripción
pasa a recibir 403 donde antes la escritura sucedía, cambio de contrato que conviene
confirmar con el usuario.

L13. S10 pasa a tener tarea propia, T10, dentro de la misma unidad que T6/T7/T9: era una
spec sin dueño en la tabla, y una spec sin tarea es una spec que no se cumple. El cambio de
contrato del 403 no se consulta: S5 ya lo decidió (fail-closed) y este documento lo
ejecuta.

L14. Asimetría de entorno confirmada dos veces: los workers delegados no alcanzan
PostgreSQL (`localhost:5432` rechaza desde su sesión) mientras que el padre sí lo alcanzó a
las 19:28. Por eso sus suites de integración saltan y las del padre corren. Consecuencia
operativa: la evidencia de integración la produce el padre, nunca se acepta un `skipped`
como si fuera un pase.

L15. Fronteras de slice para la publicación, ya que la rama pasa de las 400 líneas: slice 1
`bda1203` (contrato 409) + `76dc140` (fail-closed y mutex) + `60561bc` (dependencia y
cableado); slice 2 `8f7bb01` (solo-lectura y log de rechazo) + `bd0b6fd` (clasificación y
timeout del lock); slice 3 `f412777` (inventario y contrato HTTP). Cada slice es revisable
solo.

L16. Decisiones tomadas al revisar la unidad T6/T7/T9/T10: se mantiene la asignación de rol
como `grow` porque así la clasifica S9, aunque un cambio de rol no altere el conteo de
usuarios activos, así que un tenant en el límite tampoco puede degradar un rol — es la
consecuencia literal de la tabla, no una regresión; `POST /market/sales` se gatea como
`shrink`, porque S9 nombra la venta como la operación que reduce el conteo de animales y S2
obliga a permitirla siempre; el timeout del lock (5000 ms, `lock_timeout` local a la
transacción) falla cerrado y sale como 500 por el handler genérico, no como un estado
propio, y mapearlo a un 503 exige tocar el handler compartido, fuera del alcance de esta
rama.

L17. Estado de T9 en el momento de commitear: los 12 tests de integración del modo
solo-lectura están escritos, recogen e importan limpio, pero **no se ejecutaron** porque
PostgreSQL volvió a caerse. No cuentan como verificación hasta que corran; el padre los
ejecuta antes de dar el feature por cerrado.

L18. Corrección de la clasificación del rol. `enforce_quota` decide así: en `SHRINK` permite
siempre; en `GROW` rechaza si `uso + delta > límite`; en `NEUTRAL` rechaza solo si
`uso > límite`. Con el rol clasificado como `GROW` y `delta=1`, un tenant con el cupo de
usuarios exactamente lleno recibe un rechazo por aritmética falsa: el cambio de rol no añade
ningún usuario, pero el guardián suma uno. Clasificarlo `NEUTRAL` da la conducta correcta:
en el límite pasa (no altera el conteo) y por encima del límite sigue bloqueado, que es lo
que manda S2 —solo pasan las operaciones que reducen uso, y degradar un rol no lo reduce—.
No hace falta una cuarta operación. Aplicado en `_users.py`, en el inventario y en el test
de cableado; unit 1229, arquitectura 17/36.

L20. T9 ejecutado por fin, con la base arriba: **12 passed, 0 errores**. Dos defectos del
test aparecieron al correrlo de verdad y se corrigieron: pedía el fixture `client` y lo
ignoraba, creando un segundo cliente ASGI sin el override de autenticación (401 antes de
llegar al lock), y aseveraba un 500 que nunca ocurre porque la app no tiene handler para
errores de base; ahora fija `sqlstate == "55P03"`, espera acotada, cero filas creadas y el
pool de la app sin conexiones prestadas. La hipótesis de fuga de conexión en producción
quedó **refutada con medición**: checkout/checkin 3→4 / 3→4 y `checked_out` vacío tras el
request abortado. La causa real era del arnés: `asyncio_default_fixture_loop_scope =
"session"` en `pyproject.toml:50` con tests en loop de función, así que `seed_session`
creaba la conexión en un loop y su teardown no podía hacer rollback. Arreglado en el módulo
con `loop_scope="function"` en su fixture de restauración.

L21. Deuda de tests registrada, no corregida aquí: el arreglo del arnés completo
(`loop_scope="function"` en `seed_session` de `tests/integration/conftest.py`, o alinear
`asyncio_default_test_loop_scope`) se intentó y **se revirtió**, porque al aplicarlo el
error cross-loop se trasladó a `tests/integration/common/test_plan_required_payload.py`.
Queda documentado como deuda con esa recomendación exacta: cualquier módulo futuro que
termine con una transacción abierta de `seed_session` reproducirá la fuga. Segundo item de
deuda, preexistente y ajeno a este feature: `test_create_animal_type_returns_422_on_missing_name`
falla por contaminación de orden (409 en vez de 422) cuando antes corrió otro test de
animales, reproducido también en la base.

L22. Seed validado contra la base real dentro de una transacción con `ROLLBACK`, sin
persistir nada: carga sin error y deja FREE `animals=50 users=2`, PRO `animals=100 users=10`,
ENTERPRISE `-1/-1`. Integración completa: 300 passed, 1 failed (el preexistente de L21),
0 errores.

L19. Decisión del usuario que fija los límites de los planes, verbatim:

> No no, para el FREE que sean 50 animales y 2 usuarios, para el PRO 100 animales y 10
> usuarios, hace consistente esto en el proyecto

El seed se corrige para que coincida consigo mismo y con los documentos: FREE sube de 15 a
50 animales (su descripción ya prometía 50), PRO sube de 5 a 10 usuarios (su descripción ya
prometía 10) y la descripción de PRO deja de decir «rodeo sin límite», que contradecía su
cuota de 100 animales. `ENTERPRISE` no cambia. Aviso operativo: el seed no se aplica a la
base de tests ni a bases ya sembradas, así que un entorno existente conserva 15/5 hasta que
se vuelva a sembrar; el cambio de límite llega con el re-seed, no con el deploy.

L23. Revisión nativa ejecutada por cortes, después de que el candidato completo fallara tres
veces por transporte. El modelo revisor del relay del host (`deepseek-v4.1-flash-free`) gasta
los 32000 tokens de salida razonando y no emite veredicto, y ni los archivos
`~/.gentle-shell/agent/agents/review-*.md` ni `settings.json` del host cambian ese modelo; lo
que sí funcionó fue asignar `beam-free` a las lentes de resiliencia y confiabilidad en la
configuración de la app. Se abandonó la lineage del feature completo
(`review-42d23d29b1e00274`, `operator_disposition`) y se revisaron tres candidatos en
worktrees temporales, cada uno contra su propio `base`: corte 1 `781aead..a6d5328` (lineage
`review-879d08b313396b0c`), corte 2 `a6d5328..f412777` (`review-34b9074372e4d060`), corte 3
`f412777..948727f` (`review-62e4fcdf379cbd87`). Los tres quedaron aprobados y con autoridad
quemada (`gentle-ai.review-acknowledged/v1`).

L24. Hallazgos de la revisión, todos no bloqueantes salvo uno que fue refutado. El corte 1
levantó tres veces el mismo punto (R1-001, R3-001, R4-001): el `pg_advisory_xact_lock` sin
cota de espera; es un artefacto del corte, porque la cota de 5000 ms entra en el corte 2 y ese
corte no lo volvió a señalar. R1-002 advierte que un cupo ausente desactiva la aplicación en
silencio —es la conducta que pide S7— y sugiere dejar rastro; queda como trabajo posterior.
El corte 2 levantó un BLOCKER de confiabilidad (el guardián de animales aplicado a todos los
endpoints, incluida la lectura) que el refuter refutó, coherente con los 12 tests de
solo-lectura y el inventario de escrituras. El corte 3 levantó dos veces el comentario
obsoleto de `_users.py` que seguía llamando crecimiento al cambio de rol; corregido en
`64e4aa3` con unit 1229 y arquitectura 17/36/0.

L25. Estado de entrega: nada publicado. `feat/quota-enforcement` queda con 17 commits locales
sobre `main` (que ya tiene el hueco 1 fusionado). El push, la forma del PR y el re-seed de los
entornos ya sembrados son decisiones del usuario.
