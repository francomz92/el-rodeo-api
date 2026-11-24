# Backend — Compras con confirmación (sumar stock solo al confirmar) el-rodeo-api

Objetivo: ciclo de vida de compras (pendiente → confirmada) donde el stock del insumo solo se mueve al confirmar (suma) o eliminar una confirmada (resta), con autorización por estado y validación de unidad de medida contra el insumo. Branch: local, sin cambios de branch. Runner: `uv run python -m pytest tests/unit/reports tests/unit/finance -q` (unit) + `TRUSTED_HOSTS='["*","test","localhost"]' uv run python -m pytest tests/integration/** -q`.

## Specs

- S1: Petición del usuario verbatim: "cuando se hace una compra lo ideal seria que aumente el stok del insumo en cuestion, si se elimina se deberia restar, y cuando se cree una nueva compra deberia haber una opcion para confirmar para preservarlo y una vez confirmado no se deberia poder eliminar por nadie que no sea el ADMIN+. La suma del stok deberia realizarce al confirmar y la resta al eliminar luego de la confirmacion no antes porque puede suceder que se cree un registro duplicado o por error."
- S2: Reglas aprobadas verbatim (usuario produjo la respuesta a mi propuesta): "Si, estas reglas me parecen correctas" — incluye: creación NO suma stock (estado pending), confirmación `POST /purchases/{id}/confirm` (EDITOR+; solo pending→confirmed, idempotente, atómica), delete pendiente = EDITOR+ sin tocar stock, delete confirmada = ADMIN+ restando stock, migración: compras existentes pasan a `confirmed` (su stock ya está sumado).
- S3: Regla agregada verbatim: "veo que pueden haber inconsistencias a la hora de cargar las compras, por ejemplo si el insumo se cargo con unidad de medida de kg, en la carga de ventas permite elegir cualquier otra unidad y pasa sin errores e incluso la suma en el stock." → validar `purchase.unit_of_measurement == supply.unit_of_measurement` en creación y confirmación (BusinessValidationError con detalle). Verificado por código: increase/decrease_stock solo se invocan desde el flujo de compras.
- S4: Modelo/estado: `status` enum (pending/confirmed) + `confirmed_at` + `confirmed_by` sobre la tabla de purchases; migración alembic con default `pending` en columna y data-migration a `confirmed` para filas existentes.
- S5: Seguridad: router DELETE baja gate estático a EDITOR y el caso de uso exige ADMIN si `status=confirmed` (rol via GetCurrentUser). Confirm case valida tenant + estado con UPDATE condicional (`WHERE status='pending'`, rowcount=1) para idempotencia/concurrencia.
- S6: Contratos: output `PurchaseSchema` agrega status/confirmed_at/confirmed_by; filtrable por `status` en list query params (para la UI).
- S7: Verificación: tests unit nuevos (create no toca stock; confirm suma una vez; delete pendiente sin stock; delete confirmada resta y exige ADMIN) + integration actualizada + zero regresiones vs baseline (stash).

## Tasks

- T1: ✅ `PurchaseStatus` enum (`src/finance/domain/constants/purchases.py`) + modelo `Purchase` (status, confirmed_at, confirmed_by, relationship FK explícita) — S4
- T2: ✅ entity PurchaseEntity (status/confirmed_at/confirmed_by) + value objects (status filter, create con status=PENDING desde router) — S4,S6
- T3: ✅ PurchasesRepository: filtro status, `mark_confirmed` condicional (rowcount→bool, audit), mapeo — S5
- T4: ✅ schemas input (status) y output (status/confirmed_at/confirmed_by) — S6
- T5: ✅ CreatePurchaseService (validate_supply devuelve supply + unit check compartido `assert_purchase_unit_matches`); nuevo ConfirmPurchaseService — S3,S5
- T6: ✅ CreatePurchaseCase sin increase_stock; ConfirmPurchaseCase (pending→confirmed, increase stock una vez); DeletePurchaseCase (pendiente sin stock; confirmada exige ADMIN+ y resta) — S2,S5
- T7: ✅ GetConfirmPurchaseCase + router POST /{id}/confirm (EDITOR), DELETE gate baja a EDITOR con enforcement ADMIN+ en caso — S2,S5
- T8: ✅ migración `b8f2d6a9c4e7` (type purchasestatus explícito, columnas, UPDATE legacy→CONFIRMED, server_default 'PENDING'); roundtrip base→head→downgrade→head verificado en DB scratch — S4
- T9: ✅ tests: unit purchases 21 pass (create sin stock, unidad inválida, confirm x4, delete por estado x4); integration purchases+guards 11 pass; ruff clean; pyright 0 errores — S7

## Log

- L1 (2026-10-23): propuesta evaluada contra código actual: CreatePurchaseCase.columns increase_stock (create_purchase_case.py:30), DeletePurchaseCase → decrease_stock; delete router estático require_role(ADMIN). Usuario aprobó reglas y autorizó implementación.
- L2 (2026-10-23): cleanup baseline de tests: `tests/factories/cattle.py` y `test_schedule_event_services.py` referenciaban dominio schedule_events eliminado (ScheduleEventEntity no existe ni en HEAD) → se removió la sección muerta de la factory y el test muerto; desbloquea toda la suite de unit tests (previo: ERROR de colección en todo lo que importaba tests.factories).
- L3 (2026-10-23): incidencia: `alembic -x sqlalchemy.url` NO sobreescribe la URL de alembic.ini → el primer intento de migración corrió contra la dev DB `el_rodeo` y falló en `add_column` (transaccional, rollback limpio: alembic_version quedó en 3c7e91a4b6d2, sin columnas ni tipo creado). Verificado estado dev intacto antes de continuar. Para validar migraciones usar ini propia con URL cambiada (`-c`).
- L4 (2026-10-23): gotcha PG enum: SQLEnum guarda member NAME ('PENDING'), no value; el `server_default` del modelo debe ser `.name` (el `.value` rompe CREATE TABLE con InvalidTextRepresentationError). Migration debe crear el tipo explícito (`postgresql.ENUM(...).create()` antes de add_column). Ligado en Engram.
- L5 (2026-10-23): relationship Purchase.user/supply requieren `foreign_keys=[...]` explícitos (user_id y confirmed_by → users = ambigüedad).
- L6 (2026-10-23): test integration `role_guards` de compras actualizado al nuevo contrato (DELETE EDITOR a nivel router; caso exige ADMIN+ por estado; confirm endpoint EDITOR).
- L7 (2026-10-23): status filter agregado a PurchaseListQueryParamsSchema + PurchaseListQueryParamValueObject + repo list. Backend T1-T9 COMPLETO. Falta: frontend (badge/confirm/gates/invalidación de stock/unidad de lectura/bloqueo/status filter) + invalidar cache.
