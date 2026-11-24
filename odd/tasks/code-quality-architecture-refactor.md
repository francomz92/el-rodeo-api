# Code Quality and Architecture Refactor Roadmap

Status: `planning`
Owner: parent Pi session
Repository baseline: clean `main` branch at planning start
Implementation branch: `refactor/code-quality-architecture`
Local-only planning artifacts: `odd/` and `fronend_doc/` remain ignored by `.gitignore` by user decision.

## Scope

Improve readability, separation of responsibilities, modularity, and dependency direction in the API without introducing a big-bang rewrite.

The implementation must preserve existing HTTP contracts by default. Any intentional external contract change must be documented under `fronend_doc/` before the corresponding backend change is considered complete.

## Operating constraints

- Tests linting and test formatting are out of scope for now because the existing tests are considered stale.
- Source quality checks apply to `src/` only during the initial baseline.
- No database migration, package installation, git write, commit, branch operation, push, or other external-state-changing command may be executed without explicit user approval immediately before execution.
- Commands that only inspect state may be run without approval; commands with possible database or external-tool state changes require approval.
- Any ambiguity about an existing contract, ownership, naming, or migration strategy must be raised interactively before implementation.
- Implementation is sequential. Only one phase may be `in_progress` at a time.
- After each phase, this document, the visible todo list, and the frontend documentation index must be updated with evidence and status.

## Risk policy

1. Preserve behavior before improving structure.
2. Do not change public contracts and internal architecture in the same step unless the contract change is explicitly approved and documented.
3. Prefer adapters, ports, facades, reexports, and strangler migrations over direct replacement.
4. Add characterization evidence before changing high-risk behavior.
5. Keep each phase independently revertible.
6. Do not rename the whole repository in one operation.

## Target dependency rules

```text
domain        -> domain only
application   -> domain + application ports/dto
infrastructure -> domain + application
presentation  -> application + infrastructure wiring
composition   -> concrete implementations
```

The following dependencies are prohibited for new code:

- `domain -> infrastructure`
- `application -> infrastructure`
- one bounded context directly importing another context's infrastructure or persistence implementation
- routers directly coordinating repositories or external SDKs

Existing violations are migrated incrementally and tracked as debt until removed.

## Phase sequence

### Phase 0 — Baseline and contract inventory

Risk: very low
Status: `pending`

Purpose: establish facts before editing behavior.

Activities:

- Record the current git state.
- Run source-only quality checks for `src/` when approval rules permit:
  - Ruff check.
  - Ruff format check.
  - Pyright in informational mode.
- Do not lint or format `tests/`.
- Inventory existing HTTP routes, request schemas, response schemas, status codes, pagination behavior, auth requirements, and error payloads.
- Identify which DTOs are external contracts and which are internal implementation details.
- Record current architecture violations without fixing them yet.
- Correct the README entrypoint documentation only after verifying the actual runtime entrypoint.

Contract rule:

- No internal DTO name is final until its relationship to the existing HTTP schema is established.
- Names such as `ListAnimalsQuery` must not be assumed to be client-facing or safe to replace.
- Public schemas and route contracts remain unchanged in this phase.

Approval gates:

- Source-only commands may be proposed and checked for side effects first.
- Any test execution that may touch PostgreSQL, Redis, generated files, or caches requires prior user approval.
- No migrations, package installation, git writes, or commits.

Evidence required:

- Baseline command results.
- Contract inventory location.
- List of known violations and their risk.

Rollback:

- Documentation-only rollback; no runtime behavior should change.

### Phase 1 — Conventions and architectural guardrails

Risk: low
Status: `done`

Purpose: prevent new code from increasing the debt.

Activities:

- Establish the conventions in this document as the rule for new code.
- Add or update architecture documentation.
- Define a report-only dependency check first; it must not block existing violations.
- Define a compatibility policy for legacy imports and names.
- Keep current `I...` interfaces during the first migration cycle to avoid a simultaneous naming migration.
- Use `use_cases/` for new modules; do not bulk-rename existing `uses_cases/` yet.
- Reserve leading underscores for genuinely private modules.

Conventions:

- `use_case`: one externally meaningful application operation.
- `domain service`: domain rule independent of frameworks and infrastructure.
- `application service`: orchestration of application ports and use cases.
- `handler`: event or message processing.
- `repository`: persistence abstraction or implementation, with the layer made explicit by its package.
- HTTP Pydantic schemas remain in infrastructure/presentation.
- Internal application DTOs use explicit typed classes/dataclasses and must not be confused with HTTP schemas.
- Domain entities must not depend on Pydantic, SQLAlchemy, FastAPI, Redis, Celery, or gateway SDKs.
- Repositories return domain entities or typed application results, not ORM models, where the current boundary allows migration safely.
- Routers parse, authorize, delegate, map, and return; they do not contain business orchestration.

Evidence:

- Local conventions recorded in `odd/architecture/conventions.md`.
- Report-only checker added at `scripts/check_architecture.py`.
- `python3 -B scripts/check_architecture.py`: exit 0, 177 existing findings.
- `python3 -B scripts/check_architecture.py --strict`: exit 1, as designed.
- Repeated report output was byte-for-byte identical.
- No runtime source or public contract changes.
- Work-unit commit: `e84149a Refactor: add architecture dependency guard`.

Rollback:

- Remove the report-only checker and local conventions document; no runtime rollback required.

### Phase 2 — Pilot migration: cattle animals

Risk: low to medium
Status: `done`

Purpose: validate the conventions on one vertical slice before applying them broadly.

Preferred first slice:

- `GET /cattle/animals`, or
- `POST /cattle/animals` if its existing contract is easier to characterize.

The exact slice is selected only after Phase 0 confirms its current request/response contract.

Activities:

- Add typed internal input/result objects without changing HTTP schemas.
- Keep existing route, payload, status code, auth, tenant filtering, and pagination behavior.
- Move response construction out of the use case and business orchestration out of the router.
- Remove unreachable or legacy code only after confirming it is not part of the actual contract.
- Keep cursor encoding behind an internal application-neutral boundary; do not rename or change the client pagination contract.
- Keep repository query behavior unchanged unless a separate defect is found and explicitly approved.

Example internal names, subject to Phase 0 inventory:

```text
ListAnimalsInput       # internal application input, not an HTTP schema
ListAnimalsResult      # internal application result
AnimalResponse         # existing or new HTTP output schema only if contract-compatible
```

These names are illustrative and are not permission to change existing client-facing schemas.

Evidence:

- Existing route, query schema, response model union, auth dependency, status code, and cursor encoding were preserved.
- The application case now returns typed `ListAnimalsResult` instead of an untyped tuple.
- Cursor generation remains in the router with the existing token format.
- The unreachable legacy return was removed after the unconditional `JSONResponse`.
- Ruff check passed on the changed files with no auto-fix required after normalization.
- Ruff format check passed on the changed files.
- AST parsing passed for all six changed Python files.
- No frontend documentation was required because no external contract changed.
- Full tests were not run, per current scope and because router import validation requires the unavailable `redis` dependency.

Rollback:

- Reconnect the router to the previous use case/response path while preserving the new code for later retry.

### Phase 3 — Typed boundaries and adapter extraction

Risk: medium
Status: `done`

Purpose: remove the most direct application-to-infrastructure dependencies while preserving behavior.

Activities, in this order:

1. Reports export: introduce an application `ReportExporter` port and keep the PDF renderer as the existing adapter.
2. Cursor pagination: move encoding/decoding behind a neutral application boundary without changing cursor format.
3. Trial provisioning: introduce a port consumed by auth, initially backed by an adapter delegating to the current billing service.
4. Secret encryption: introduce a `SecretCipher` port before moving webhook secret logic.

Current progress:

- Reports PDF export now depends on an application `IReportExporter` port.
- `PdfSalesSummaryExporter` delegates to the existing ReportLab renderer.
- The use case returns the generated bytes that the existing router already expects.
- Route, query parameters, auth/role requirements, media type, filename, and response streaming remain unchanged.
- The existing renderer and report data shape were not redesigned.
- Cursor encoding/decoding now lives in `common.application.pagination.cursor`.
- The previous HTTP cursor module reexports the same helper objects for compatibility.
- Existing cursor consumers were migrated without changing token bytes, payload keys, or decode errors.
- Ruff check and format check passed for the reports and cursor boundary files.
- AST parsing passed for the changed Python files.
- A focused adapter check generated valid PDF bytes beginning with `%PDF`.
- Cursor compatibility checks passed for application imports, HTTP reexports, token payload, and malformed-token errors.
- The reports dependency module could not be imported end-to-end because `redis` is unavailable in this environment; no external service was contacted.
- Work-unit commit: `d486fb7 Refactor: separate application boundaries`.
- Trial provisioning work-unit commit: `fdf56c3 Refactor: isolate trial provisioning boundary`.
- Secret encryption work-unit commit: `62945e7 Refactor: isolate webhook secret encryption`.
- Phase 3 is complete; report-only architecture findings decreased from 177 to 170 after the boundary migrations.
- Phase 4 assessment and checker refinement commit: `e91aadc Fix: refine architecture boundary guard`.

No port may silently change serialization, error mapping, retry behavior, or transaction boundaries.

Contract handling:

- If the cursor token format, query parameter, response envelope, PDF filename, or any HTTP schema changes, stop the implementation, document the exact change under `fronend_doc/`, and wait for approval before continuing.
- Internal port introduction alone does not require frontend documentation.

Rollback:

- Restore the old concrete dependency through the compatibility adapter.

### Phase 4 — Sequential context migrations

Risk: medium to high
Status: `done`

Apply the validated pattern one context at a time, in this order:

1. `cattle` — pilot and remaining animal flows.
2. `calendar` — relatively isolated workflows.
3. `finance` — supplies and purchases.
4. `market` — buyers and sales.
5. `reports` — typed report results and exporter port.
6. `auth` — high fan-out and cross-context dependencies.
7. `common` domain-specific features — only after ownership is clear.
8. `billing` — deferred until the lower-risk patterns are proven.

For each context:

- inventory current contracts;
- select one feature slice;
- add characterization evidence;
- migrate one responsibility at a time;
- preserve compatibility imports where needed;
- update this document and todo before starting the next context.

Phase 4 assessment:

- The cattle list flow was migrated as the pilot in Phase 2.
- `calendar`, `finance`, and `market` application flows were inspected for a low-risk boundary slice.
- No additional high-value application-to-infrastructure violation was found in those contexts; the remaining findings are mostly shared authentication/presentation wiring or persistence implementation details.
- No artificial DTO or contract change was introduced merely to force a migration.
- The architecture checker was refined to exclude shared `common/infrastructure` from cross-context findings; reportable findings decreased from 170 to 56.
- The implementation proceeds to the composition phase earlier than initially ordered because the remaining context findings are not safe, meaningful low-risk slices.

A context is not considered complete because folders were renamed. It is complete when its dependencies follow the rules, its behavior is preserved, and its contract documentation is current.

### Phase 5 — Composition and dependency wiring

Risk: medium
Status: `done`

Purpose: reduce the responsibility of `auth_dependencies.py` and make construction explicit.

Activities:

- Extract composition factories by context.

Current progress:

- Trial provisioning construction moved from `auth_dependencies.py` to `src/auth/infrastructure/composition.py`.
- The `CreateTenantCase` dependency wiring remains behaviorally unchanged.
- Ruff and format checks passed for the composition files.
- Work-unit commit: `5428b5a Refactor: extract auth composition wiring`.
- Auth service factory work-unit commit: `c870563 Refactor: extract auth service wiring`.
- Auth use-case factory work-unit commit: `4460b19 Refactor: move auth case wiring to composition`.
- `auth_dependencies.py` now retains HTTP/request concerns and delegates construction to `auth/infrastructure/composition.py`.
- Ruff check and format check passed; AST parsing passed; pre-commit hooks passed.
- Phase 5 is complete; no HTTP or frontend contract changed.
- Keep FastAPI `Depends` as the integration mechanism; do not introduce a new DI framework.
- Preserve existing dependency aliases while moving their implementation.
- Ensure presentation modules do not construct concrete billing, persistence, or gateway services directly.
- Centralize cross-context adapters in composition modules.

Potential target:

```text
<context>/infrastructure/composition.py
common/infrastructure/composition.py
```

Rollback:

- Keep compatibility factory functions in the old dependency module until all imports migrate.

### Phase 6 — Unit of Work decomposition

Risk: high
Status: `done`

Prerequisite: characterization evidence for commit, rollback, tenant filtering, audit, outbox, hooks, refresh, and session disposal.

Characterization completed (read-only source/test inspection):

- Request scope: FastAPI `GetUnitOfWork` wraps the session provided by `GetSession`; `UnitOfWork.__aexit__` rolls back only when an exception exits the context, then closes the session. `GetSession` also closes its session in its own finalizer.
- Worker scope: Celery tasks construct `UnitOfWork` with `WorkerSessionMaker` (`NullPool`); the factory path creates a fresh session via `AsyncSessionMaker`.
- Commit order: synchronous hooks FIFO -> audit queue flush using the active connection -> outbox rows added to the same session -> `session.commit()`.
- Hook exception: calls rollback, clears audit/outbox queues through `rollback()`, then re-raises; later hooks and DB commit do not run.
- Explicit rollback clears both audit and outbox queues and calls session rollback.
- Repository construction: global registry maps interface to implementation; each call creates a new repository on the same session. Tenant-aware repositories receive `tenant_id` and `bypass_filter`; `AuditableRepositoryMixin` instances receive the shared audit repository, `current_user`, and tenant id.
- Existing focused tests inspect outbox serialization/ordering, rollback queue clearing, tenant propagation, and hook FIFO/failure. No tests were executed.
- Audit repository documentation/tests call its flush a hook, but the current implementation flushes explicitly in `UnitOfWork.commit()`; preserve actual execution behavior and avoid making the stale wording authoritative.
- `tests/unit/common/test_uow_tenant.py` patches `uow.repositories_list`; preserve that module binding while extracting repository construction, to avoid needlessly breaking the existing test seam.

First extraction selected: stateless `RepositoryFactory` delegated from `UnitOfWork.get_repository`, keeping the UnitOfWork public method/signature and registry binding unchanged. This moves only repository instantiation and injection mechanics, not transaction/tenant/audit/outbox ownership.

Completed extractions:

- `RepositoryFactory` now owns registry lookup, implementation construction, tenant kwargs, and audit context injection. `UnitOfWork.get_repository()` delegates while retaining the module-level `repositories_list` binding used by focused test seams.
- Focused fake-registry/session checks verified fresh construction, active-session identity, tenant/bypass propagation, audit identity/context, non-tenant constructor kwargs, and missing-repository error behavior.
- Work-unit commit: `5af97fa Refactor: extract repository construction from unit of work`.
- Mutable `TenantContext` groups `tenant_id`, `bypass_filter`, and `current_user`; writable UoW compatibility properties remain. `AuthService` mutations remain visible inside the active context; worker access to `uow.db` is untouched.
- Focused in-memory checks verified compatibility properties and repository injection before and during the async context.
- Work-unit commit: `2343fec Refactor: model unit of work tenant context`.
- `OutboxCollector` now owns event queueing, serialization, and session persistence; it receives the current `uow.db` at flush time. Public `outbox_events` remains the same backing list; FIFO, serializer alias, transaction order, and rollback clearing are preserved.
- Work-unit commit: `39a4cc8 Refactor: extract transactional outbox collector`.
- The application `IUoW` no longer exposes infrastructure-only `db` and `audit_repository` attributes or imports their concrete infrastructure types. Concrete `UnitOfWork` still retains both for infrastructure consumers; `outbox_events` and mutable tenant context remain in the port.
- Work-unit commit: `9abe52b Refactor: narrow UnitOfWork application port`.
- Targeted Ruff, format, AST, in-memory fake behavior, and Pyright checks passed (0 errors for the affected UoW files). Pre-commit passed. Tests, DB, and Redis were not run.

AuditCollector extraction was deliberately skipped: `AuditRepository` already owns the in-memory queue, JSON-safe recording, flush, and clear behavior. A second wrapper would add indirection without reducing responsibility; UoW keeps orchestration of its lifecycle.

Final Phase 6 work-unit commit: `9abe52b Refactor: narrow UnitOfWork application port`.

The UnitOfWork remains a transaction facade; no transaction ownership, audit timing, outbox atomicity, hook ordering, tenant filtering, or worker session behavior changed.

Do not change transaction ownership and Unit of Work decomposition in the same step.

Required safeguards:

- preserve commit/rollback semantics;
- preserve audit timing;
- preserve outbox atomicity;
- preserve tenant filtering and bypass behavior;
- preserve background worker session behavior;
- stop immediately if transaction behavior is ambiguous.

Rollback:

- Keep the current `UnitOfWork` as a facade while extracted collaborators are introduced.

### Phase 7 — Billing and webhook decomposition

Risk: highest
Status: `done`

Purpose: split the large payment webhook service only after the preceding boundaries are stable.

Read-only characterization:

- The public router validates the signature synchronously, spawns `handle_ipn()` as a background task, logs task failures, and returns HTTP 200 for valid signatures; invalid signatures raise HTTP 401.
- `handle_ipn()` validates the signature again when a configured secret exists. Keep this defense-in-depth behavior unchanged.
- `merchant_order` is currently a no-op; unknown topics log a warning and return.
- `payment` checks idempotency by MercadoPago payment ID before fetching details, persists the payment, and transitions subscriptions/events by status.
- `subscription_authorized_payment` checks idempotency by resolved MercadoPago payment ID, updates subscription state and emits events; tests cover dual-topic idempotency and deferred PAST_DUE behavior.
- `subscription_preapproval` fetches remote state, looks up the local subscription, maps status, updates dates/card id, and commits. Existing focused unit tests cover success and unknown-local-subscription paths.
- A low-risk first extraction is `subscription_preapproval` into an application handler while retaining the existing `PaymentWebhookService` dispatch method as a facade. This keeps the route, gateway signature, status rules, commit boundary, and event behavior stable; no event/outbox behavior is touched by this handler.
- The generic exploration subagent was unavailable (failed before tool use); the parent completed the read-only mapping instead. No tests or external systems were accessed.
- `SubscriptionPreapprovalHandler` now owns the subscription_preapproval operation; `PaymentWebhookService` retains the existing facade method and topic dispatch.
- Existing route, signature validation (including duplicate validation inside processing), UoW scope, local-subscription lookup, status mapping, date/card fallbacks, warning, update, and commit behavior were preserved.
- Ruff, format, AST, focused fake behavior, and pre-commit passed. Tests were not run.
- Work-unit commit: `8bd2fc4 Refactor: isolate subscription preapproval handler`.
- The `subscription_authorized_payment` flow is now isolated in `SubscriptionAuthorizedPaymentHandler`; the service constructor, topic dispatch, and private facade remain compatible.
- Existing transaction, idempotency, state changes, event payloads, and event-bus construction through the active UoW are preserved.
- Ruff, format, AST, focused fake gateway/UoW/repository/event-bus checks, and pre-commit passed. Tests were not run.
- Work-unit commit: `3617ab0 Refactor: isolate authorized payment handler`.
- The `payment` topic is now isolated in `PaymentNotificationHandler`; the service constructor, topic dispatch, and private facade remain compatible.
- Payment event-bus construction is behind `IPaymentEventBusFactory` with a billing infrastructure adapter, preserving wildcard/outbox-first registration and the active UoW. Commit: `0341ef8 Refactor: inject payment event bus factory`.
- Affected local constructor fixtures were updated as explicitly approved, but `tests/` is ignored by the existing `.gitignore`; they remain local and are not part of the commit.
- Event-bus typing now uses the shared `Handler[DomainEvent]` contract in the implementation and dunning handler. Commit: `e49c03d Fix: align event bus handler types`.
- Existing idempotency ordering, external-reference parsing, payment/subscription state transitions, MP-managed rejection behavior, event payloads, and same-UoW event dispatch are preserved.
- Ruff and format checks passed; focused fake-flow checks passed. The event-bus callback typing errors were subsequently corrected against the `Handler[DomainEvent]` contract in `e49c03d`.
- Work-unit commit: `a0bd381 Refactor: isolate payment notification handler`.
- Event-bus construction now uses `IPaymentEventBusFactory` and a billing infrastructure adapter. Wildcard outbox registration and event-handler ordering are preserved. Commit: `0341ef8 Refactor: inject payment event bus factory`.
- Webhook secret configuration is injected from infrastructure composition, removing the application service's settings import while preserving both synchronous and defense-in-depth validation paths. Commit: `db3aa9d Refactor: inject webhook secret configuration`.
- Affected local constructor fixtures were updated as approved, but `tests/` is ignored by the existing `.gitignore`; they remain local and are not part of commits.
- Event-bus typing now matches the shared `Handler[DomainEvent]` contract in the in-memory bus and payment-failure handler. Commit: `e49c03d Fix: align event bus handler types`.
- Ruff, format, pre-commit, and focused Pyright checks passed after these changes. No tests were run.
- At the Phase 7 checkpoint, one application-to-infrastructure finding remained: the subscription-status mapper. It was moved application-side in Phase 8 after preserving the missing-local behavior.

Target responsibilities:

```text
ProcessPaymentWebhook
ProcessSubscriptionWebhook
ProcessAuthorizedPayment
PaymentReconciliationService
SubscriptionSynchronizationService
BillingEventDispatcher
PaymentGatewayPort
```

Preserve exactly:

- signature validation;
- idempotency;
- payment and subscription states;
- transaction boundaries;
- event publication;
- retries and background behavior;
- MercadoPago response expectations.

Required evidence before each extraction:

- existing behavior characterization;
- focused success/failure/idempotency evidence;
- explicit mapping of old code path to new handler;
- no changed public contract unless documented and approved.

Rollback:

- route the webhook back to the previous service implementation while retaining the new handler behind an unselected adapter.

### Phase 8 — Final cleanup and enforcement

Risk: medium
Status: `in_progress`

Activities:

- remove compatibility reexports only after repository-wide reference search;

Current progress:

- Auth's tenant output now defines its own `PlanResponseSchema` with the original class name, exact fields/types/defaults; the previous billing output schema remains for compatibility. Commit `8084169 refactor(auth): localize tenant plan response schema`; the auth→billing presentation-schema finding is removed (14→13 violations; 30 allowed seams). Ruff, format, focused Pyright, and the report-only checker pass. Tests were not run.
- Tenant-plan persistence split implemented: Auth `TenantRepository` no longer imports/joins Billing's Plan ORM; it carries `plan_id`, and an Auth-owned reader port is implemented/registered by a Billing adapter. `GetTenantCase` hydrates the response through the same UoW session only when `plan_id` exists, preserving the exact prior `PlanEntity` row mapping and `plan=null` behavior. `get_by_slug`/`list_all` and non-response tenant identity reads no longer hydrate Plan. Update guard uses the persisted foreign key; `Tenant.plan_id` is a nullable FK to `plans.id` with `ON DELETE RESTRICT`, preserving the old existence guard for valid DB state. Static source gates pass; architecture falls 13→12 violations/30 allowed seams. No tests/DB run. Commit `7055759 refactor(auth): isolate tenant plan persistence query`.
- Finance purchase user-name separation is corrected and verified. The Auth adapter and registry now import the Finance-owned port; an ordered module/registry smoke check passed and confirmed `IUserNameReader` resolves to `UserProjectionReader`. Static Ruff/format/Pyright passed; architecture falls 12→11 violations/30 allowed seams. An initial adapter-first import smoke hit a package initialization cycle; the standard common-first bootstrap order passes. No tests/DB run. Commit `b3c6b7c refactor(finance): decouple purchase user projection`.
- The purchase repository no longer joins `auth.User`; Auth provides a batched, tenant-agnostic user-name adapter, and get/list/create cases enrich results within the same UoW. Missing-user `None`, purchase filters/order/pagination, and HTTP schemas are preserved.
- Calendar user-projection split implemented: CalendarEventRepository no longer imports/joins Auth's User ORM; it aggregates participant IDs, and a Calendar-owned batched reader port is implemented/registered by an Auth adapter. Calendar use cases and reminder service hydrate name/email from one batch per result set through the same UoW. Participant `{id,name}` and reminder `{name,email}` projections, unresolved-user filtering, ordering, list filters/pagination, and optional/global reminder tenant behavior are preserved; no HTTP schema changes. Full-source Ruff/format/Pyright, architecture, and common-first registry smoke passed; findings fall 11→10 (30 allowed seams). No tests/DB run. Pre-existing `CalendarEventRemindedParticipantEntity.name` UUID annotation mismatch remains unchanged; register/update still return their prior pre-write/pre-update participant snapshots. Commit `78da631 refactor(calendar): isolate user projection`. CRLF files were preserved; `git -c core.whitespace=cr-at-eol diff --check` passed without persisting config.
- Billing event-bus extraction completed in `0341ef8`; only constructor fixtures in ignored local tests were updated per user authorization and are not committed due the existing `tests` ignore rule.
- The event bus port already types handlers as `Callable[[DomainEvent], ...]`, but the in-memory implementation incorrectly annotated handlers as accepting `type[DomainEvent]`; this contradicts its runtime dispatch, which passes event instances, and causes existing source Pyright errors.
- One billing dunning handler narrows its call signature to `PaymentFailed`, while it is registered through an event-bus port that accepts `DomainEvent`; it uses `getattr` for event fields, so a base `DomainEvent` signature is compatible with actual behavior. This was corrected with no runtime behavior change in commit `e49c03d`.
- `PaymentWebhookService` no longer reads infrastructure settings directly; composition injects the webhook secret while preserving both validation paths. Commit `db3aa9d`.
- The application-owned subscription mapper now contains the same provider-status conversion; the original infrastructure mapper remains a compatibility re-export. Mapping still happens only after local subscription resolution, preserving unknown-local behavior.
- Commit: `e6a8936 Refactor: move subscription status mapping to application`.
- Ruff, format, targeted Pyright, mapping compatibility checks, and architecture scan passed; reportable dependency findings decreased from 53 to 52. No tests or external systems were used.
- Full source Ruff and format checks pass (606 files formatted). Latest full-source Pyright run reports 0 errors, down from the initial 34; this is now a blocking CI check.
- Read-only classification grouped the 47 cross-context findings into 18 composition roots, 13 shared-auth router imports, 15 persistence/report/GDPR couplings, and 1 schema reuse.
- User selected explicit, narrow exceptions for the 31 composition/shared-auth seams; the checker now reports them separately and keeps the 16 data/schema couplings as actual violations. It lists exact source/target pairs; no wildcard suppressions were added.
- After reports, tenant schema/plan, Finance purchase, and Calendar user projection migrations, the checker initially reported 10 violations. Controlled GDPR offboarding subsequently removed all 10; current architecture report and `--strict` both pass with 0 violations, 30 allowed seams, and 0 diagnostics.
- GDPR offboarding is implemented in `20ee844`, `a41c215`, `582132f`, and `5e63d5e`: self-service `DELETE /users/me/data` retired; admin soft-delete unlinks business FKs, clears `tenant_id`, deactivates the account, and revokes tokens in one UoW; GET export remains; historical PurchaseSchema identity fields are optional. Migration `3c7e91a4b6d2` was applied to the configured local database and verified at Alembic head.
- Full contract, rollout, and migration notes are in `fronend_doc/contracts/gdpr-user-data-offboarding.md`; frontend migration is pending. Tests and application-level DB behavior were not run.
- Reports inventory now uses a cattle-owned query port/adapter; SQL, explicit tenant filtering, zero-filled status/type rows, cache key/TTL, and HTTP response remain unchanged. Commit `3264298 Refactor: move inventory report query to cattle`.
- Reports sales aggregation now uses a Market-owned query port/adapter; weekly/monthly/totals SQL, inclusive date/tenant filters, rounding, cache reuse for PDF export, and JSON response remain unchanged. The old ReportsRepository/port/registry and global registry entry were removed. Commit `f5c77f3 Refactor: move sales report query to market`.
- Targeted Ruff/format/Pyright passed after Reports query migrations; architecture checker reported 14 violations and 30 allowed seams before the later Auth schema slice. Full-source tests/DB were not run. Local ignored `tests/unit/reports/test_reports_repository.py` still references the removed `ReportsRepository`; it was left untouched/unexecuted per test scope and would need migration if the local suite is revived.
- `LoginUserCase` now receives `REFRESH_TOKEN_EXPIRE_DAYS` from auth infrastructure composition instead of importing settings. The same value still determines persisted refresh expiry; TokenService JWT generation is unchanged. Ruff/format/focused Pyright passed; commit `c02c9de Refactor: inject login token expiry configuration`.
- The three direct-construction test fixtures were updated locally, but `tests/` is ignored and the fixtures were not force-added. Tests were not run.
- `TrialManagementService` now receives `settings.TRIAL_DAYS` from auth infrastructure composition instead of importing settings in application code; configured trial duration is unchanged. Ruff/format/focused Pyright passed; architecture findings 51→50. Commit `2bd4f32 Refactor: inject configured trial duration`.
- `MercadoPagoService` now receives the existing `MP_WEBHOOK_URL` from billing infrastructure dependencies, preserving Checkout `back_urls`, `notification_url`, and subscription `back_url`. Ruff/format/focused Pyright passed; commit `72f5b58 Refactor: inject MercadoPago webhook URL`.
- The architecture policy is now explicit: 30 exact composition/shared-auth pairs are accepted; the remaining reportable findings are true data/schema cross-context couplings. Domain/application-to-infrastructure findings are zero.
- `MercadoPagoService` now receives the unchanged `MP_WEBHOOK_URL` value from billing infrastructure composition; all preference back URLs, notification URL, and subscription back URL remain the same. Ruff/format/focused Pyright passed; commit `72f5b58 Refactor: inject MercadoPago webhook URL`.
- User approved and completed the `WebhookSubscription` ORM/domain split, including explicit worker persistence of `failure_count`; API output and secret handling remain unchanged. The optional-URL PUT correction was a separate approved and documented work unit.
- The webhook-subscription port and application service now use domain dataclasses; the infrastructure repository maps to/from the unchanged SQLAlchemy model. `event_tasks` persists failure-count increments explicitly in the same UoW. Commit `23685a3`; architecture report dropped from 47 to 48 in the verifier checkpoint, then is 47 after later settings extractions.
- PUT `/webhooks/{id}` now preserves the stored URL when the optional `url` is omitted or null; the frontend contract note was written before implementation. Commit `86e83bd`; no route/schema change.
- The webhook-subscription ORM/domain split is complete in `23685a3`; worker `failure_count` is persisted explicitly. The separate optional-URL partial-update defect was fixed and documented in `86e83bd`.
- CI enforces `ruff check src/`, `ruff format --check src/`, reports architecture findings in report-only mode, and now runs blocking Pyright after the full source baseline reached zero. CI commits: `2aa00d6`, `c2625e1`, `38c4ea0`.
- `role_dependencies.py` now imports the moved register-user factory from `auth.infrastructure.composition` directly; full Pyright surfaced the stale import, and focused Pyright passed after commit `a13d084 Fix: resolve auth composition factory import`.
- `ErrorCode` now includes the already-used billing and payment-gateway literals, aligning static typing with runtime exceptions and the error status map. Focused Pyright passed; commit `987d184 Fix: align billing error code types`.
- `UnitOfWork.get_repository()` now preserves the generic interface type declared by `IUoW`; concrete repository registry results use an explicit cast at the dynamic registry boundary. Targeted Pyright over UoW and three worker consumers dropped their repository assignment errors to zero. Ruff, format, and Pyright all passed. Work-unit commit: `61780e9 Refactor: preserve repository types through unit of work`.
- User approved fixing the un-awaited post-commit `TenantRegistered` dispatch. `CreateTenantCase` now awaits the async event bus after the transaction commits, allowing the already-registered welcome-email handler to run. Ruff, format, and focused Pyright passed; commit `a0b7e5d Fix: await tenant registration event dispatch`. This is a post-commit notification behavior correction, not an HTTP/frontend contract change.
- CI runs source formatting, report-only architecture checks, and blocking Pyright (`2aa00d6`, `c2625e1`, `38c4ea0`).
- `_rate_limit_handler` does not inspect its exception argument, so its annotation was widened to `Exception` to match FastAPI's handler protocol while registration remains restricted to `RateLimitExceeded`; focused Ruff/format/Pyright passed. Commit `4e93faa Fix: align rate limit handler annotation`.
- The WebSocket router now consumes `GetWsManager` directly as an `Annotated` dependency parameter; endpoint path, token validation, close codes, and connection behavior are unchanged. Ruff, format, Pyright, and runtime router import passed; commit `57f55eb Fix: use annotated websocket manager dependency`.
- Loguru format/filter callbacks now accept `object` at the callable boundary and cast locally to the record mapping used by existing logic; log output and filtering behavior are unchanged. Focused Ruff/format/Pyright passed. Commit `69d23b7 Fix: align logger callback record types`.
- Before the approved Market/Calendar contract slices, full-source Pyright reported 5 errors. The Redis, Market order-by, and calendar tenantless-flow findings have since been addressed; final full-source Pyright now passes with 0 errors.
- Read-only characterization found tenantless SUPER_ADMIN calendar list/update/delete can bypass tenant filtering, while create reaches a NOT NULL DB constraint.
- The user selected denying all calendar access when `tenant_id=None`; exact 403 envelope and frontend steps were documented in `fronend_doc/contracts/calendar-tenantless-access.md` before implementation.
- `GetCalendarTenantId` now guards list/create/update/delete before invoking use cases and provides a non-optional UUID to create/update. Ruff, format, and focused Pyright passed; commit `7077f3e Fix: guard calendar routes by tenant`.
- Existing cross-tenant bypass behavior for SUPER_ADMIN with a non-null tenant claim remains unchanged by this decision.
- `redis.asyncio.Redis.ping()` is now cast to its awaitable type at the adapter boundary, preserving the existing `run_until_complete` behavior and fallback semantics. Ruff/format/focused Pyright passed; commit `20e18e6 Fix: type async Redis rate-limit probe`.
- The user selected the domain-declared Market sort fields. Frontend migration details were documented in `fronend_doc/contracts/market-order-by-fields.md` before backend edits. Buyer values are `{name, created_at}`; sales values are `{sale_date, price, weight, created_at}`; both defaults are `created_at`; OpenAPI now exposes enums and the sales `ALLOWED_ORDER_BY` pseudo-parameter is removed.
- Backend contract implementation committed as `e40217a Refactor: align market sort contracts`; focused Pydantic/OpenAPI validation and Ruff/format/Pyright passed. Frontend migration remains pending.
- User selected denying calendar access with no tenant. The existing standard `permission_error` 403 envelope is applied to calendar list/create/update/delete before the use case. Commit `7077f3e Fix: guard calendar routes by tenant`; no routes/fields changed, but tenantless authorization behavior is now restricted. Frontend review remains pending.
- migrate `uses_cases/` to `use_cases/` context by context;
- correct remaining naming inconsistencies;
- remove obsolete architecture violations;
- enable source-only Ruff and Pyright gates in CI;
- enable the dependency guard as blocking after the existing baseline is cleared;
- update README and architecture documentation;
- close all frontend contract documentation entries.

No test linting or test formatting is included unless explicitly requested later.

## Frontend contract policy

The directory name is intentionally `fronend_doc/`, matching the requested name.

Create one document per intentional external contract change:

```text
fronend_doc/
├── README.md
├── contracts/
│   └── <version>-<feature>.md
└── migration-status.md
```

Each contract document must contain:

- endpoint or externally visible event name;
- current behavior;
- proposed behavior;
- exact request changes;
- exact response changes;
- status code changes;
- validation changes;
- auth/role changes;
- pagination or cursor changes;
- examples before and after;
- compatibility period;
- frontend migration steps;
- rollout order;
- rollback behavior;
- backend implementation phase;
- frontend implementation dependency;
- approval status.

Internal refactors that do not alter HTTP, WebSocket, authentication, pagination, error, or event contracts do not require a contract migration document, but they should be recorded in the status index when relevant.

## Phase status template

Every phase update must record:

```text
Status: pending | in_progress | blocked | done
Started:
Completed:
Scope:
Files changed:
Contract changed: yes | no
Frontend document: path or none
Checks run:
Checks skipped:
User approvals:
Rollback point:
Evidence:
Open questions:
```

## Approval gates

The assistant must ask the user immediately before executing any command that may:

- change git state;
- create commits, branches, tags, pushes, or pull requests;
- install, upgrade, or remove packages;
- apply, generate, or rollback database migrations;
- write to a database or external service;
- alter external tool state;
- perform destructive cleanup.

The assistant must stop and ask interactively when:

- an existing client contract is unclear;
- a proposed DTO may be externally visible;
- the owner of a cross-context capability is unclear;
- transaction behavior is not provable;
- a migration could require coordinated frontend work.

## Current status

Phases 1–7 are complete. Phase 8 source work and the authorized local GDPR schema migration are complete; frontend migrations remain pending. Full-source Ruff/format and Pyright pass; architecture report-only and strict modes pass with 0 violations, 30 explicitly allowed seams, and 0 diagnostics. Four external contract changes are documented in local `fronend_doc/contracts/`; frontend migration remains pending. The webhook ORM/domain split and worker failure-count persistence are complete. The user approved the exact allowlist policy; no checker-policy decision is pending.

The implementation branch `refactor/code-quality-architecture` was fast-forward merged into local `main` at `5e63d5e`; both local branches point to that commit. Nothing was pushed (`origin/main` remains at `daa6ca3`). The only working-tree modification is the pre-existing user-owned `.gitignore` change for local-only artifacts.

Phase 0 source-only baseline was authorized and executed on `src/`:

- `uv run ruff check src`: passed.
- `uv run ruff format --check src`: passed; 583 files already formatted.
- `uv run pyright`: informational failure with 34 existing errors in `src`; no fixes were applied.
- Test linting and formatting were not run, per user instruction.
- No tests, migrations, package installation, database writes, Git writes, or external-state operations were executed in this baseline.

The Pyright errors are recorded as baseline debt. They should be addressed opportunistically by the affected migration phase rather than through a broad unrelated typing rewrite.
