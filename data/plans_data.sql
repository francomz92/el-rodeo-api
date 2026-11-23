-- ============================================================================
-- plans_data.sql
--
-- Seeds the billing plan catalog: entitlements (features) and resource
-- quotas (quotas) consumed by the PRO feature gate and by CheckQuotaCase.
--
-- Apply manually, same as the other files in this directory:
--     psql "$DATABASE_URL" -f data/plans_data.sql
--
-- Idempotent: safe to run repeatedly. Relies on UNIQUE (plan_type).
-- On conflict it refreshes features/quotas/description ONLY; it never
-- overwrites price_monthly, price_yearly, name or is_active, so real prices
-- already set in a live database are preserved.
--
-- ENUM NOTE: plans.plan_type is the native PostgreSQL enum type `plan_type`
-- with labels 'free' | 'pro' | 'enterprise' (see migration
-- 6e2e88a276fe_unify_enum_strategy_native_pg_enums_). The casts below are
-- required.
--
-- ============================================================================
-- ENTITLEMENT MATRIX
-- ============================================================================
--
-- feature key       FREE    PRO    ENTERPRISE
-- ----------------  ------  -----  ----------
-- cattle.read       yes     yes    yes
-- cattle.write      yes     yes    yes
-- calendar.read     yes     yes    yes
-- calendar.write    no      yes    yes
-- finance.read      no      yes    yes
-- finance.write     no      yes    yes
-- market.read       no      yes    yes
-- market.write      no      yes    yes
-- reports.read      no      yes    yes
-- reports.export    no      no     yes
--
-- Rationale:
--   * FREE is the herd core: full cattle CRUD (bounded by the `animals`
--     quota) plus read-only calendar. Calendar WRITE is PRO+ because it is
--     what drives event proximity notifications and alerts, which are
--     value-add services.
--   * PRO adds calendar write, finance, market and JSON reports.
--   * ENTERPRISE adds the file export (XLSX/PDF) and lifts the quotas.
--   * billing and auth are intentionally absent: billing must stay reachable
--     on every plan so a FREE tenant can upgrade.
--
-- READ SEMANTICS (contract for the gate):
--   A feature present with "enabled": false MUST be treated exactly as an
--   absent feature: denied. The gate fails closed. All ten keys are listed
--   explicitly on every plan so the catalog is self-describing and so a
--   missing key is always a defect rather than an accident.
--
-- QUOTA SEMANTICS (contract for CheckQuotaCase):
--   limit = -1 means unlimited (already handled at check_quota_case.py:68).
--   A resource with no quota entry is allowed (check_quota_case.py:62-65).
--
-- ============================================================================
-- PRICE WARNING
-- ============================================================================
-- The price_monthly / price_yearly values below are PLACEHOLDERS taken from
-- the test fixtures (tests/integration/billing/plan_stub.py). They are only
-- used when the plan row does not exist yet. Verify them against the real
-- catalog before running this in production: monthly_billing_case.py skips
-- FREE and zero-price plans when creating MercadoPago preferences, so a wrong
-- price here becomes a wrong charge.
-- ============================================================================

INSERT INTO public.plans (
    id,
    plan_type,
    name,
    description,
    features,
    quotas,
    price_monthly,
    price_yearly,
    is_active,
    created_at,
    updated_at
)
VALUES
-- ---------------------------------------------------------------------------
-- FREE — herd core, read-only calendar
-- ---------------------------------------------------------------------------
(
    '86562067-bd9c-46b3-940c-efb00b051b54'::uuid,
    'free'::plan_type,
    'Free',
    'Núcleo ganadero: gestión completa del rodeo y calendario de solo lectura. '
    || 'Hasta 50 animales y 2 usuarios.',
    '[
        {"name": "cattle.read",     "enabled": true},
        {"name": "cattle.write",    "enabled": true},
        {"name": "calendar.read",   "enabled": true},
        {"name": "calendar.write",  "enabled": false},
        {"name": "finance.read",    "enabled": false},
        {"name": "finance.write",   "enabled": false},
        {"name": "market.read",     "enabled": false},
        {"name": "market.write",    "enabled": false},
        {"name": "reports.read",    "enabled": false},
        {"name": "reports.export",  "enabled": false}
    ]'::jsonb,
    '[
        {"name": "animals", "limit": 15, "description": "Cantidad máxima de animales registrados"},
        {"name": "users",   "limit": 2,  "description": "Cantidad máxima de usuarios activos"}
    ]'::jsonb,
    NULL,
    NULL,
    true,
    now(),
    now()
),
-- ---------------------------------------------------------------------------
-- PRO — full operations, JSON reports, no file export
-- ---------------------------------------------------------------------------
(
    'b466e7e4-bcbe-42ec-9b11-126ae8a8e69c'::uuid,
    'pro'::plan_type,
    'Pro',
    'Operación completa: rodeo sin límite, calendario con notificaciones y alertas, '
    || 'finanzas, comercialización y reportes. Hasta 10 usuarios.',
    '[
        {"name": "cattle.read",     "enabled": true},
        {"name": "cattle.write",    "enabled": true},
        {"name": "calendar.read",   "enabled": true},
        {"name": "calendar.write",  "enabled": true},
        {"name": "finance.read",    "enabled": true},
        {"name": "finance.write",   "enabled": true},
        {"name": "market.read",     "enabled": true},
        {"name": "market.write",    "enabled": true},
        {"name": "reports.read",    "enabled": true},
        {"name": "reports.export",  "enabled": false}
    ]'::jsonb,
    '[
        {"name": "animals", "limit": 100, "description": "Cantidad máxima de animales registrados"},
        {"name": "users",   "limit": 5, "description": "Cantidad máxima de usuarios activos"}
    ]'::jsonb,
    15000.00,
    150000.00,
    true,
    now(),
    now()
),
-- ---------------------------------------------------------------------------
-- ENTERPRISE — everything plus file export and lifted quotas
-- ---------------------------------------------------------------------------
(
    'a2277a25-eeaf-40b9-9ff4-cdff37d0b53a'::uuid,
    'enterprise'::plan_type,
    'Enterprise',
    'Todo lo de Pro más exportación de reportes en PDF y XLSX, y usuarios ilimitados.',
    '[
        {"name": "cattle.read",     "enabled": true},
        {"name": "cattle.write",    "enabled": true},
        {"name": "calendar.read",   "enabled": true},
        {"name": "calendar.write",  "enabled": true},
        {"name": "finance.read",    "enabled": true},
        {"name": "finance.write",   "enabled": true},
        {"name": "market.read",     "enabled": true},
        {"name": "market.write",    "enabled": true},
        {"name": "reports.read",    "enabled": true},
        {"name": "reports.export",  "enabled": true}
    ]'::jsonb,
    '[
        {"name": "animals", "limit": -1, "description": "Sin límite de animales"},
        {"name": "users",   "limit": -1, "description": "Sin límite de usuarios"}
    ]'::jsonb,
    150000.00,
    1500000.00,
    true,
    now(),
    now()
)
ON CONFLICT (plan_type) DO UPDATE
SET features    = EXCLUDED.features,
    quotas      = EXCLUDED.quotas,
    description = EXCLUDED.description,
    updated_at  = now();

-- ============================================================================
-- VERIFICATION
-- ============================================================================
-- Run after applying to confirm the catalog landed correctly:
--
--   SELECT plan_type,
--          jsonb_array_length(features) AS feature_count,
--          jsonb_array_length(quotas)   AS quota_count,
--          price_monthly
--   FROM public.plans
--   ORDER BY plan_type;
--
-- Expected: feature_count = 10 for all three plans,
--           quota_count   = 2  for all three plans.
--
-- Inspect the enabled keys of one plan:
--
--   SELECT jsonb_agg(f ->> 'name') FILTER (WHERE (f ->> 'enabled')::boolean)
--            AS enabled_features,
--          jsonb_agg(f ->> 'name') FILTER (WHERE NOT (f ->> 'enabled')::boolean)
--            AS denied_features
--   FROM public.plans, jsonb_array_elements(features) AS f
--   WHERE plan_type = 'free';
--
-- ============================================================================
-- ROLLBACK
-- ============================================================================
-- This seed is additive to the catalog. To restore the pre-seed state
-- (columns present, entitlements empty):
--
--   UPDATE public.plans
--   SET features = '[]'::jsonb,
--       quotas   = '[]'::jsonb;
--
-- Deleting the rows is NOT recommended: tenants.plan_id has
-- ON DELETE RESTRICT and live subscriptions reference plans.id.
-- ============================================================================
