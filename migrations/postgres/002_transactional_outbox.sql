-- Durable transactional outbox for shared-world events.
-- Apply after 001_shared_world_ledger.sql. This is a prototype migration.
BEGIN;

CREATE TABLE IF NOT EXISTS world_event_outbox (
    outbox_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    event_id UUID NOT NULL UNIQUE,
    world_id TEXT NOT NULL REFERENCES game_worlds(world_id) ON DELETE RESTRICT,
    sequence BIGINT NOT NULL CHECK (sequence > 0),
    event_type VARCHAR(32) NOT NULL CHECK (
        event_type IN ('fish_moved', 'fish_removed', 'shot_resolved')
    ),
    payload JSONB NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    available_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    lease_until TIMESTAMPTZ,
    attempts INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    published_at TIMESTAMPTZ,
    last_error VARCHAR(500),
    UNIQUE (world_id, sequence)
);

CREATE INDEX IF NOT EXISTS world_event_outbox_pending_idx
    ON world_event_outbox(available_at, outbox_id)
    WHERE published_at IS NULL;

REVOKE UPDATE, DELETE, TRUNCATE ON world_event_outbox FROM PUBLIC;
-- The application role needs SELECT/INSERT/UPDATE on outbox rows to claim and
-- acknowledge deliveries. Grant these explicitly to that dedicated role.

COMMIT;
