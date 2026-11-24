# GDPR-Controlled Tenant Offboarding

Status: `implementation-complete; frontend-rollout-pending`
Owner: parent Pi session
Branch: `main` (fast-forwarded from `refactor/code-quality-architecture` at `5e63d5e`; not pushed)
Feature type: ODD implementation; SDD not selected.

## Goal

Replace the broken, user-self-service GDPR unlink path with controlled tenant-admin offboarding while preserving business rows, audit history, and the GDPR export response.

## Accepted decisions

- The existing ADMIN `SoftDeleteUserCase` is the trigger for unlinking; retain its self, role, same-tenant, and last-OWNER guards.
- Offboarding sets `users.is_active=False`, clears `users.tenant_id`, revokes refresh tokens, and unlinks the account's business `user_id` references in the same Unit of Work/transaction.
- Keep business rows; set seven business `user_id` fields to `NULL`. Delete matching `calendar_event_participants` rows because `user_id` is part of a non-null composite primary key.
- Preserve the `users` row, its profile fields, and existing `audit_log` rows. This is controlled unlink/deactivation, not full PII erasure or anonymization.
- Retire self-service `DELETE /users/me/data`; preserve `GET /users/me/export` and its response keys/schema.
- Make `PurchaseSchema.user_id` and `user_name` nullable for historical purchases after offboarding; newly created purchases remain linked. Document this response change before source edits.
- Prepare the Alembic migration making the seven business `user_id` columns nullable. User authorized applying only revision `3c7e91a4b6d2` to the database configured in `alembic.ini`; it has now been applied after confirming the expected parent. No other migration was run.
- Keep GDPR findings reportable until the common cross-context model imports are actually removed; do not add allowlist entries.

## Constraints

- Preserve existing tenant/admin/last-owner authorization and transaction atomicity; all operations commit once or roll back together.
- Preserve business row contents and export payload shape/field selection; after unlink, rows whose `user_id` becomes NULL no longer appear in the corresponding user's export.
- Preserve `audit_log` and the retained user row for historical audit references.
- `fronend_doc/` is intentionally ignored/local-only. Do not force-add it; document the DELETE endpoint removal there before changing the router. This local doc will not receive a standalone Git commit.
- Tests and test lint/format are out of scope; do not edit ignored `tests/` or run pytest. No DB/Redis operations or package installs.
- Only revision `3c7e91a4b6d2` was applied after verifying its parent; no other DB writes or migration were run. Never stage or commit without asking the user immediately beforehand.
- Technical artifacts remain English.

## Task plan

1. [done] Documented self-service DELETE retirement, admin offboarding, and nullable purchase response fields in `fronend_doc/contracts/gdpr-user-data-offboarding.md` before route/schema changes. GET export remains; offboarding is unlink/deactivation, not profile PII erasure. The document is local-only and has no standalone Git commit.
2. [done] Added `alembic/versions/3c7e91a4b6d2_gdpr_user_id_nullable.py` (down revision `ee522a9be72a`), nullable ORM/domain types and PurchaseSchema fields, and safe purchase get/list handling for unlinked rows. `calendar_event_participants.user_id` remains non-null. Migration not executed. Commit `20ee844 feat(gdpr): prepare nullable offboarding links`.
3. [done] Added Calendar/Cattle/Finance/Market-owned repository ports and adapters for unlink/export, registered them in their own context registries, and preserved same-session query behavior. Commit `a41c215 refactor(gdpr): add context-owned data ports`.
4. [done] Rewired `GDPRExportUserDataCase` to Auth profile lookup, context-owned export readers, and a common audit-log query; removed the central cross-context export repo/port. Preserved response order, fields, filters, and audit order/limit. Commit `582132f refactor(gdpr): orchestrate export through context ports`.
5. [done] Rewired `SoftDeleteUserCase` to unlink through context-owned ports, clear `tenant_id`, deactivate the user, and revoke refresh tokens under existing guards and one UoW commit. Deleted the legacy common delete repository/port/use case/wiring and retired only the self-service DELETE route; retained GET export. Commit `5e63d5e feat(auth): unlink tenant data on admin offboarding`.
6. [done] Ran source-only Ruff check/format, full Pyright, architecture report, migration AST, and common-registry-first import/route smoke checks. Architecture is 0 true GDPR model-import violations, 30 explicitly allowed seams, and 0 diagnostics; strict mode exits 0. Tests and migration execution were not run.
7. [done] Verified configured local Alembic revision was `ee522a9be72a`, applied only `3c7e91a4b6d2`, and verified current revision is `3c7e91a4b6d2 (head)`. Database `information_schema` confirms all seven business `user_id` columns are nullable and `calendar_event_participants.user_id` remains NOT NULL. No tests or other migrations were run.

## Acceptance criteria

- `DELETE /users/me/data` is absent from routing/OpenAPI after the frontend migration note exists; `GET /users/me/export` remains and returns the same schema/key set.
- ADMIN soft-delete still rejects self-deactivation, cross-tenant users, insufficient roles, and last OWNER; authorized offboarding additionally nulls business actor FKs, deletes participant links, clears `tenant_id`, disables the account, and revokes refresh tokens in one transaction.
- No business rows or audit rows are deleted; account/profile row remains. No claim of full PII erasure is made.
- A failure in any per-context update rolls back all offboarding changes.
- The seven affected DB columns are nullable in migration and ORM typing. Participant association `user_id` remains non-null and is deleted as a row.
- Common GDPR repositories no longer import models from Auth/Calendar/Cattle/Finance/Market; checker reports only the 30 approved seams and no GDPR violations.
- Source gates pass. Migration revision and target column nullability were verified in the configured local DB. Tests and broader application-level DB behavior remain unverified.

## Resolved API contract decision

User approved nullable `PurchaseSchema.user_id` and `user_name` for historical purchases after unlink. New purchase creation continues to include the authenticated user's values. The frontend contract note must show both before/after examples before model/schema source edits.

## Verification evidence

- Read-only scout confirmed current GDPR delete writes `user_id = NULL` to seven columns declared NOT NULL and therefore rolls back for users with business rows; exact live DB schema remains unknown.
- User explicitly authorized applying only migration `3c7e91a4b6d2`; no other migration/DB write is authorized.
- User selected admin-triggered unlink, clearing tenant association, preserving audit/user rows, and retiring self-service DELETE; user approved nullable `PurchaseSchema.user_id`/`user_name` for historical rows.
- Task 2 implementation committed as `20ee844 feat(gdpr): prepare nullable offboarding links`; the migration file was prepared there and applied later in Task 7.
- Task 2 checks: full Ruff and format pass (615 files formatted), Pyright 0 errors, migration AST parse and CRLF-aware `git diff --check` pass; independent verifier and architecture spot-check report 10 violations/30 allowed seams/0 diagnostics. Tests and migration execution were not run.
- Task 3 implementation: added Calendar/Cattle/Finance/Market-owned unlink/export ports, plain same-session adapters, and registry mappings; Calendar deletes participant links rather than nulling PKs. No common orchestration/use cases changed yet.
- Task 3 checks: full Ruff/format/Pyright pass; architecture remains 10 violations/30 allowed seams/0 diagnostics; common-first registry smoke resolves all four ports; CRLF-aware diff check passes. No tests/DB/migration run. Existing `.gitignore` change predates this task and was left untouched.
- Task 3 implementation committed as `a41c215 refactor(gdpr): add context-owned data ports` (12 files, 312 insertions). Full Ruff/format/Pyright, common-first registry smoke, CRLF-aware diff check, and independent verification passed; architecture remains 10 findings/30 allowed seams because the legacy common GDPR repositories remain until Tasks 4/5.
- Task 4 implementation: replaced common cross-context export repository/port with Auth user lookup, four context-owned export ports, and a common audit query port/adapter. Preserved profile fields, response key order, all-column exports, and audit filter/order/limit. Deleted only the obsolete common export repo/port; GET route remains.
- Task 4 checks: Ruff/format/full Pyright and common-first registry smoke passed; architecture fell 10→5 violations (30 allowed seams, 0 diagnostics); independent verification and parent-directed architecture spot-check passed. No tests/DB/migration run. Commit `582132f`.
- Task 4 implementation committed as `582132f refactor(gdpr): orchestrate export through context ports`; GET export remains routed.
- Task 5 implementation committed as `5e63d5e feat(auth): unlink tenant data on admin offboarding`; the context unlink ports run within one UoW, tenant_id is cleared, account deactivated and refresh tokens revoked; self-service DELETE and legacy common delete flow are removed; GET export remains.
- Task 5 checks: full Ruff/format/Pyright passed, import/route smoke passed with the project venv, architecture is 0 violations/30 allowed seams, CRLF-aware diff check passed; independent verification and parent spot-check passed. No tests/DB/migration run at that task's stage; Task 7 applied the migration afterward.
- Task 6 final gates: Ruff check and format pass (620 formatted files); Pyright 0 errors; architecture report and `--strict` both exit 0 with 0 violations/30 allowed seams; migration AST, project-venv registry/router smoke, and CRLF-aware diff check pass. No tests, DB, or migration execution.
- Initial migration status check: configured target is `localhost:5432/el_rodeo`; the first read-only `alembic current` failed with `ConnectionRefusedError` while PostgreSQL was stopped. No changes occurred in that attempt. Repository compose has no Postgres service; the external helper (which also starts Redis) was not run.
- Task 7 migration execution: initial read-only check was refused while PostgreSQL was stopped; user started it. Re-check showed parent `ee522a9be72a`; only `alembic upgrade 3c7e91a4b6d2` ran. Final `alembic current` reports `3c7e91a4b6d2 (head)`; all seven target columns report nullable and `calendar_event_participants.user_id` reports NOT NULL. No tests, other migrations, or other DB writes ran.
- Local merge: fast-forwarded `refactor/code-quality-architecture` into `main` at `5e63d5e`; both local branches point to the same commit. No push was performed.
- Next step: coordinate frontend migration for the documented contract changes; backend implementation, source gates, and the authorized local schema migration are complete.
