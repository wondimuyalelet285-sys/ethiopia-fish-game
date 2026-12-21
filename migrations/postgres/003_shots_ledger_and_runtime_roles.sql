-- 003: Auditable virtual-coin ledger, idempotent shot commands, event outbox,
-- and least-privilege runtime group roles used by migration 004.
BEGIN;

CREATE TABLE IF NOT EXISTS coin_ledger (
    ledger_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES coin_accounts(user_id) ON DELETE RESTRICT,
    delta BIGINT NOT NULL CHECK (delta <> 0),
    balance_after BIGINT NOT NULL CHECK (balance_after >= 0),
    reason TEXT NOT NULL CHECK (reason IN ('shot_cost', 'fish_reward', 'admin_adjustment', 'daily_bonus')),
    command_id UUID,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS coin_ledger_user_created_idx
    ON coin_ledger(user_id, created_at DESC);
CREATE UNIQUE INDEX IF NOT EXISTS coin_ledger_command_reason_uidx
    ON coin_ledger(user_id, command_id, reason)
    WHERE command_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS shot_commands (
    player_id BIGINT NOT NULL REFERENCES players(user_id) ON DELETE RESTRICT,
    command_id UUID NOT NULL,
    world_id TEXT NOT NULL REFERENCES game_worlds(world_id) ON DELETE RESTRICT,
    amount INTEGER NOT NULL CHECK (amount BETWEEN 1 AND 50),
    request_x DOUBLE PRECISION NOT NULL CHECK (request_x >= 0 AND request_x <= 1),
    request_y DOUBLE PRECISION NOT NULL CHECK (request_y >= 0 AND request_y <= 1),
    result JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (player_id, command_id)
);

CREATE TABLE IF NOT EXISTS world_event_outbox (
    outbox_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    event_id UUID NOT NULL UNIQUE,
    world_id TEXT NOT NULL REFERENCES game_worlds(world_id) ON DELETE RESTRICT,
    sequence BIGINT NOT NULL CHECK (sequence > 0),
    event_type TEXT NOT NULL,
    payload JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    published_at TIMESTAMPTZ,
    UNIQUE(world_id, sequence)
);
CREATE INDEX IF NOT EXISTS world_event_outbox_pending_idx
    ON world_event_outbox(created_at, outbox_id)
    WHERE published_at IS NULL;

-- Runtime roles are group roles, never login roles. Credentials are provisioned
-- separately by the staging operator; the application must not use a superuser.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'fish_web_runtime') THEN
        CREATE ROLE fish_web_runtime NOLOGIN;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'fish_world_tick_runtime') THEN
        CREATE ROLE fish_world_tick_runtime NOLOGIN;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'fish_outbox_runtime') THEN
        CREATE ROLE fish_outbox_runtime NOLOGIN;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'fish_shot_runtime') THEN
        CREATE ROLE fish_shot_runtime NOLOGIN;
    END IF;
END
$$;

GRANT USAGE ON SCHEMA public TO fish_web_runtime, fish_world_tick_runtime,
    fish_outbox_runtime, fish_shot_runtime;

-- Web API can read public game state only; it cannot change balances or fish.
GRANT SELECT ON players, game_worlds, world_fish, fish_types TO fish_web_runtime;

-- World tick may update spawns/world sequence and append events, but not wallets.
GRANT SELECT, UPDATE ON game_worlds, world_fish TO fish_world_tick_runtime;
GRANT SELECT ON fish_types TO fish_world_tick_runtime;
GRANT INSERT ON world_event_outbox TO fish_world_tick_runtime;
GRANT USAGE ON SEQUENCE world_event_outbox_outbox_id_seq TO fish_world_tick_runtime;

-- Outbox publisher can claim/publish events, but cannot read player or wallet data.
GRANT SELECT, UPDATE ON world_event_outbox TO fish_outbox_runtime;

-- Shot service's narrowly scoped privileges. Migration 004 will re-assert these
-- grants and revoke PUBLIC table access as an explicit hardening step.
GRANT SELECT ON players, game_worlds, world_fish, coin_accounts TO fish_shot_runtime;
GRANT SELECT, INSERT, UPDATE ON shot_commands TO fish_shot_runtime;
GRANT INSERT ON coin_ledger, world_event_outbox TO fish_shot_runtime;
GRANT UPDATE ON coin_accounts, game_worlds TO fish_shot_runtime;
GRANT DELETE ON world_fish TO fish_shot_runtime;
GRANT USAGE ON SEQUENCE coin_ledger_ledger_id_seq,
    world_event_outbox_outbox_id_seq TO fish_shot_runtime;

COMMIT;
