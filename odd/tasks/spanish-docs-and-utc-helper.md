# Spanish code documentation + current-datetime helper — el-rodeo-api

Objective: translate the existing English docstrings and comments inside `src/` to neutral professional Spanish (documentation only, zero behavior change), align `README.md` with the real repository structure, and route every direct current-datetime construction in `src/` through `src/common/utils/date_utils.get_current_datetime()`.
Branch: feat/spanish-docs-and-utc-helper | Delivery: one work-unit commit per context (T1..T8) so the translation is reviewable slice by slice.
Gates: `uv run ruff check src/`, `uv run ruff format --check src/`, `uv run pyright`, `uv run python scripts/check_architecture.py`, `uv run pytest tests/unit`.

## Specs

- S1 (user, verbatim): "traduzcamos la documentacion existente del codigo del proyecto al Español, luego actualiza el README.md, y por ultimo quiero que veas en donde se crean fechas actuales al estilo datetime.no(tz.utc) o similares y reemplacemosla por la utilidad que esta en common que hace esto mismo que se llama get_current_datetime o algo asi, cualquier duda o sugerencia que tengas me la consultas antes de asumirlo o hacer algo"
- S2 (user, verbatim scope answer): "Docstring y comentarios en src/, tene en cuenta que si existe un string multilinea y es asignado a una variable por ejemplo ese string no es documentación". Applies to: module/class/function docstrings and `#` comments under `src/`. Excluded from translation: any string assigned to a name, SQL/query templates, report templates, email bodies and subjects, log messages, user-facing API messages (the `es` catalog already exists), enum members and their values, DB column/table names, Pydantic `Field` descriptions that are served in OpenAPI, identifiers, and commented-out dead code.
- S3 (user, verbatim): "quiero que veas en donde se crean fechas actuales al estilo datetime.no(tz.utc) o similares y reemplacemosla por la utilidad que esta en common que hace esto mismo que se llama get_current_datetime o algo asi". The utility is `src/common/utils/date_utils.get_current_datetime()` and currently returns `datetime.now(timezone.utc)`.
- S4 (user, verbatim scope answer): "Solo src/, dejar date.today()". Tests are out of scope; `date.today()` calls stay untouched.
- S5 (user, verbatim): "luego actualiza el README.md" with the answered mode "Alinearlo con la estructura real". The README must match verified repository facts: 8 top-level `src/` packages, granian `server.py` as real entry point (`uvicorn` is not even a dependency), the `reports` and `common` contexts that the current README omits, and the real quality gates and commands.
- S6 Translation style: neutral professional Spanish, no regional forms, technical terms that are established identifiers stay as-is (`tenant`, `repository`, `use case`, `endpoint`, `payload`, `outbox`, `webhook`, `Celery`, `Alembic`). No translation may alter a string literal, a code token, an import, a type annotation, or a test-asserted value.

## Tasks

- T1 S3,S4 — replace direct current-datetime construction with `get_current_datetime()` across `src/` (inline) — DONE (`93023ad`)
- T2 S1,S2,S6 — translate documentation of `src/common/` (worker) — domain+application DONE (`b71d455`); infrastructure translated, commit pending
- T3 S1,S2,S6 — translate documentation of `src/billing/` (worker) — DONE, commit pending (domain+application, infrastructure)
- T4 S1,S2,S6 — translate documentation of `src/auth/` (worker) — DONE, commit pending
- T5 S1,S2,S6 — translate documentation of `src/cattle/` (worker) — in progress
- T6 S1,S2,S6 — translate documentation of `src/calendar/` and `src/finance/` (worker) — in progress
- T7 S1,S2,S6 — translate documentation of `src/market/` and `src/reports/` (worker) — DONE, commit pending
- T8 S5 — align `README.md` with verified structure and commands (inline) — written and verified, commit pending
- T9 — run the gates and close the feature (inline/verifier) — pending

## Log

- L1 (user, verbatim): "traduzcamos la documentacion existente del codigo del proyecto al Español, luego actualiza el README.md, y por ultimo quiero que veas en donde se crean fechas actuales al estilo datetime.no(tz.utc) o similares y reemplacemosla por la utilidad que esta en common que hace esto mismo que se llama get_current_datetime o algo asi, cualquier duda o sugerencia que tengas me la consultas antes de asumirlo o hacer algo"
- L2 (user decisions, verbatim): docs scope = "Docstring y comentarios en src/, tene en cuenta que si existe un string multilinea y es asignado a una variable por ejemplo ese string no es documentación"; README mode = "Alinearlo con la estructura real"; datetime scope = "Solo src/, dejar date.today()".
- L3 (evidence, exploration): `src/common/utils/date_utils.py:6` defines `get_current_datetime()` returning `datetime.now(timezone.utc)`; 23 direct `datetime.now/utcnow/today` hits exist in `src/`, one of them being the utility itself. English documentation inventory: ~257 files, ~510 comment lines, ~833 docstrings, ~2140 lines to touch; `src/billing/` (~720) and `src/common/` (~687) are the heavy ones. Already-Spanish spots that must not be rewritten: `src/calendar/infrastructure/adapters/http/input/calendar_event_schemas.py`, `src/common/application/ports/uow.py:22,27`. Real README contradictions: claims Uvicorn (not a dependency; production runs granian via `server.py`), claims "4 bounded contexts" and lists 6 while `src/` has 8, omits `reports` and `common`, omits `ruff format --check` and `scripts/check_architecture.py`.
- L4 (incident, worker quota): launching eight translation workers in one pass exhausted the subagent provider quota and seven of them died mid-task, leaving 108 partially edited files. Nothing was corrupted: an AST comparison against `HEAD` with docstrings stripped proved all 108 files semantically identical, so the partial work was safe to resume. Recovered by running three workers per wave; the first probe (16 pending items) succeeded, which confirmed the cause was concurrency saturation rather than a task defect.
- L5 (evidence, verification defect): the first docs-only checker stripped only the docstring at `body[0]`, so translating a PEP 258 attribute docstring inside the `TenantEntitlements` dataclass (`src/billing/application/ports/tenant_entitlements.py`) was reported as a semantic change. The worker was right and the checker was wrong. Fixed by stripping every bare string expression statement in every block, which is sound because such a statement is unreachable at runtime. Lesson: a docs-only proof must cover attribute docstrings, not just module/class/function docstrings.
