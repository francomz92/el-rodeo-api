# Local architecture conventions

The codebase is organized around bounded contexts under `src/<context>/`, with
`domain/`, `application/`, and `infrastructure/` layers where present.

## Dependency direction

- **Domain** owns business rules and should not depend on infrastructure.
- **Application** coordinates domain behavior through domain types and ports; it
  should not depend directly on infrastructure implementations.
- **Infrastructure** implements ports and integrates external systems. It may
  depend on domain and application abstractions.
- A context should not reach into another context's infrastructure or
  persistence implementation. Cross-context collaboration should use an
  intentional application-facing contract or a shared domain-level abstraction.

These conventions are guidance for gradual cleanup, not a claim that the
current codebase already conforms.

## Report-only checker

Run `python3 scripts/check_architecture.py` to report detected imports. The
report-only mode exits successfully regardless of findings. Add `--strict` to
return a nonzero status when actual violations or diagnostics exist; explicitly
allowed seams do not fail strict mode. The summary always reports violations,
allowed seam occurrences, and diagnostics, for example:
`16 violation(s), 31 allowed seam(s), 0 diagnostic(s)`. Findings are sorted by
path, line, rule, and imported target so repeated runs are deterministic.

The checks report:

- imports from any recognized context's `infrastructure/` by a module in
  `domain/`;
- imports from any recognized context's `infrastructure/` by a module in
  `application/`; and
- imports from another bounded context's `infrastructure/` or `persistence/`
  by a module belonging to a context, except for the exact allowlisted seams
  below. Shared `common/infrastructure/` is not treated as another bounded
  context.

### Explicitly allowed seams

The checker allows only these source/target pairs. Their purpose is limited to
wiring the application at composition roots and using the existing shared auth
presentation dependency; they do not make cross-context infrastructure a
permitted general dependency direction.

**Composition roots (18 pairs).** These files assemble context components into
shared application entry points or wire the billing trial adapter into auth
composition:

- `src/common/infrastructure/persistence/repositories/_registry.py` may import:
  `src.auth.infrastructure.persistence.repositories._registry`,
  `src.billing.infrastructure.persistence.repositories._registry`,
  `src.calendar.infrastructure.persistence.repositories._registry`,
  `src.cattle.infrastructure.persistence.repositories._registry`,
  `src.finance.infrastructure.persistence.repositories._registry`,
  `src.market.infrastructure.persistence.repositories._registry`, and
  `src.reports.infrastructure.persistence.repositories._registry`.
- `src/common/infrastructure/presentation/routers/__init__.py` may import:
  `src.auth.infrastructure.presentation.routers`,
  `src.billing.infrastructure.presentation.routers`,
  `src.calendar.infrastructure.presentation.routers`,
  `src.cattle.infrastructure.presentation.routers`,
  `src.finance.infrastructure.presentation.routers`,
  `src.market.infrastructure.presentation.routers`, and
  `src.reports.infrastructure.presentation.routers.reports`.
- `src/common/infrastructure/workers/cron_tasks_register.py` may import:
  `src.billing.infrastructure.workers._expire_trials_task`,
  `src.billing.infrastructure.workers._monthly_billing_task`, and
  `src.calendar.infrastructure.workers.upcoming_events_tasks`.
- `src/auth/infrastructure/composition.py` may import
  `src.billing.infrastructure.adapters.trial_provisioner`.

**Shared auth presentation seams (13 pairs).** These routers may import only
`src.auth.infrastructure.presentation.dependencies.auth_dependencies` from
another context:

- `src/billing/infrastructure/presentation/routers/_payment_router.py`
- `src/billing/infrastructure/presentation/routers/_subscription_router.py`
- `src/calendar/infrastructure/presentation/routers/_calendar_events.py`
- `src/cattle/infrastructure/presentation/routers/_animal_protocols.py`
- `src/cattle/infrastructure/presentation/routers/_animal_types.py`
- `src/cattle/infrastructure/presentation/routers/_animals.py`
- `src/common/infrastructure/presentation/routers/webhook_subscriptions.py`
- `src/finance/infrastructure/presentation/routers/_animal_supplies.py`
- `src/finance/infrastructure/presentation/routers/_animal_supply_types.py`
- `src/finance/infrastructure/presentation/routers/_purchases.py`
- `src/market/infrastructure/presentation/routers/_buyers.py`
- `src/market/infrastructure/presentation/routers/_sales.py`
- `src/reports/infrastructure/presentation/routers/reports.py`

These are closed, exact source/target exceptions, not prefixes, wildcard
rules, or precedents for adding arbitrary cross-context dependencies. All other
cross-context infrastructure/persistence imports remain violations, including
the 15 persistence/report/GDPR data couplings and the auth-to-billing schema
reuse. Domain and application layer violations are unaffected. New dependencies
should use intentional application-facing contracts or shared domain-level
abstractions instead of copying these exceptions.

## Scope and limitations

The checker walks Python files under `src/` and inspects `import` and
`from ... import ...` statements with Python's standard-library AST parser. It
recognizes package contexts as immediate `src/` subdirectories containing
`__init__.py`; absolute names may be written as either `src.<context>...` or
`<context>...`. Relative imports are resolved from the importing file's package
path before applying the same checks. It does not import or execute project
code.

This is a conservative name-based check, not full Python import resolution.
For `from package import name`, it considers `name` a possible submodule when
needed to recognize an infrastructure or persistence path; that can report an
attribute import as a possible dependency. It does not follow re-exports or
resolve whether a named module exists. Dynamic imports (`importlib`,
`__import__`), dependencies assembled from strings, runtime monkey-patching,
and dependencies hidden behind aliases or other indirection are not detected.
Only recognized context paths are classified, so imports outside that package
layout may be missed. Parse or file-read failures are reported as diagnostics
and make `--strict` fail, while the default report-only mode still exits zero.
