# Revisión de permisos — implementación recomendaciones (el-rodeo-api + el-rodeo-web)

Objetivo: alinear la autorización con la matriz acordada (leer VIEWER+, escribir EDITOR+, borrar ADMIN+, catálogos sensibles ADMIN). Recomendación 2 y 4 ahora; 3 (fail-closed tenant) y 1 (billing/webhooks) más tarde.

## Specs

- S1 verbatim usuario: "De tus recomendaciones implementamos la 2 y la 4, luego profundizamos la 3, y por ultimo vemos la 1"
- S2 (rec 2): catálogos de lectura no deben exigir ADMIN: GET de animal-types y animal-supply-types pasa a VIEWER+ (heredar gate router); POST/PUT/DELETE quedan ADMIN. Front ya los consulta desde páginas EDITOR/VIEWER.
- T2: frontend: gates delete animals/supplies (ADMIN+), invite ADMIN+ con SUPERADMIN, users modal OWNER+, rutas users/analytics ADMIN+ dentro de ProtectedRoute, sidebar filtra por rol (nav.data roles + SidebarNav canSee)  ✅ done (tsc 0, vite build ✓, oxlint solo warnings baseline animalScheduleEvent)
- T3 (rec 3): `_filter_tenant` fail-closed: tenant_id None sin bypass → NotPermissionError (403); bypass_filter explícito para super-admins y workers; identity repos (user/tenant/refresh) no tenant-scoped por diseño (comentarios actualizados); unit test fail-closed ✅ done (dev, test-first EXCEPTADO: implementación precedió al test); ruff/pyright 0; differential vs HEAD: cero regresiones nuevas — los 28 fails de integración son baseline (dead schedule, list protocols inexistente, market/cursor/auth/env), 4 arreglados por T1/T2

## Log

- L1 (2026-10-24): exploración completa relevada (matriz por dominio, condicionales, frontend, mecanismo rank). Hallazgos 1-8 reportados al usuario; aprobado orden 2,4 → 3 → 1.
- L2 (2026-10-24): T1+T2 completos, verificados tts (ruff/pyright/pytest guards 30 pass; web tsc+build ok). Pendiente comitear; el usuario comitea tras probar.
- L3 (2026-10-24): T3 fail-closed implementado. Análisis paths: contexto tenant entra por JWT→`authentication_service` setea uow.tenant_id (mismo UoW por request vía cache de Dependencias FastAPI); workers de calendar/eventos ya pasan tenant o bypass; billing repos no llaman _filter_tenant (raw SQL por fila). Workers billing sin contexto no hacen queries tenant-scoped → sin cambio. Riesgo T3: propiedad tenant_aware (risk item 4/1) verificado con differential full-suite vs HEAD</think><tool_call>edit<arg_key>newString</arg_key><arg_value>- S3 (rec 4): frontend coherente con la matriz: delete buttons de animals/supplies solo ADMIN+; edición de rol solo OWNER+ (OWNER/SUPER_ADMIN); invitar ADMIN+ (incluye super_admin); ruta /users ADMIN+; ruta /analytics ADMIN+; sidebar filtra links por rol (reports/analytics/users).
- S4 (rec 3): tenant isolation fail-closed: `_filter_tenant` con tenant_id None (sin bypass) lanza NotPermissionError en vez de devolver filas sin scoping; bypass_filter=True solo para super-admin (JWT) y workers de sistema deliberados; repos de identidad (user/tenant/refresh_token) quedan fuera del scoping por diseño.

## Tasks

- T1: backend gates catálogos (animal_types, animal_supply_types) + role_guards actualizados  ✅ done (routers GET→VIEWER heredado; guard tests al nuevo contrato: supply-types paths corregidos 404→ok, animal-types 200, protocols según rutas reales, ScheduleEventsRoleGuards muerto eliminado; AnimalUpdateSchema.type_id requerido por VO (PUT sin type_id era 500); ruff/pyright 0; 30 guard tests pass; 6 failures restantes cattle = baseline)- T2: frontend: gates delete animals/supplies (ADMIN+), invite ADMIN+ con SUPERADMIN, users modal OWNER+, rutas users/analytics ADMIN+ dentro de ProtectedRoute, sidebar filtra por rol (nav.data roles + SidebarNav canSee)  ✅ done (tsc 0, vite build ✓, oxlint solo warnings baseline animalScheduleEvent)

## Log

- L1 (2026-10-24): exploración completa relevada (matriz por dominio, condicionales, frontend, mecanismo rank). Hallazgos 1-8 reportados al usuario; aprobado orden 2,4 → 3 → 1.
