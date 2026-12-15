-- Ethiopia Fish Game: PostgreSQL foundation (virtual coins only).
-- Review and apply only after provisioning PostgreSQL and taking a backup.
-- This migration intentionally does not alter the live SQLite database.

BEGIN;

CREATE TABLE IF NOT EXISTS players (
    user_id BIGINT PRIMARY KEY CHECK (user_id > 0),
    username VARCHAR(64) NOT NULL DEFAULT '',
    banned BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Cached balance is updated in the same transaction as each ledger entry.
CREATE TABLE IF NOT EXISTS coin_accounts (
    user_id BIGINT PRIMARY KEY REFERENCES players(user_id) ON DELETE RESTRICT,
    balance BIGINT NOT NULL DEFAULT 0 CHECK (balance >= 0),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Append-only audit trail. Never update or delete posted entries in application code.
CREATE TABLE IF NOT EXISTS coin_ledger (
    ledger_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES players(user_id) ON DELETE RESTRICT,
    delta BIGINT NOT NULL CHECK (delta <> 0),
    balance_after BIGINT NOT NULL CHECK (balance_after >= 0),
    reason VARCHAR(32) NOT NULL CHECK (
        reason IN ('welcome_grant', 'shot_cost', 'fish_reward', 'admin_adjustment')
    ),
    command_id UUID,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (
        (reason = 'shot_cost' AND command_id IS NOT NULL AND delta < 0)
        OR (reason = 'fish_reward' AND command_id IS NOT NULL AND delta > 0)
        OR (reason = 'welcome_grant' AND command_id IS NULL AND delta > 0)
        OR (reason = 'admin_adjustment' AND command_id IS NULL)
    )
);

-- A single player command can create multiple ledger rows (cost + reward),
-- but each reason may be posted only once for that command.
CREATE UNIQUE INDEX IF NOT EXISTS coin_ledger_command_reason_uq
    ON coin_ledger(user_id, command_id, reason)
    WHERE command_id IS NOT NULL;

CREATE INDEX IF NOT EXISTS coin_ledger_user_created_idx
    ON coin_ledger(user_id, created_at DESC);

-- Prevent ordinary application roles (including PUBLIC) from rewriting audit history.
-- The migration owner/superuser can still administer the table; grant INSERT/SELECT
-- explicitly to the dedicated application role after it has been created.
REVOKE UPDATE, DELETE, TRUNCATE ON coin_ledger FROM PUBLIC;

CREATE TABLE IF NOT EXISTS game_worlds (
    world_id TEXT PRIMARY KEY,
    sequence BIGINT NOT NULL DEFAULT 0 CHECK (sequence >= 0),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS world_fish (
    world_id TEXT NOT NULL REFERENCES game_worlds(world_id) ON DELETE RESTRICT,
    fish_id UUID NOT NULL,
    x DOUBLE PRECISION NOT NULL CHECK (x BETWEEN 0 AND 1),
    y DOUBLE PRECISION NOT NULL CHECK (y BETWEEN 0 AND 1),
    vx DOUBLE PRECISION NOT NULL,
    vy DOUBLE PRECISION NOT NULL,
    radius DOUBLE PRECISION NOT NULL CHECK (radius > 0),
    reward BIGINT NOT NULL CHECK (reward >= 0),
    spawned_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (world_id, fish_id)
);

CREATE INDEX IF NOT EXISTS world_fish_world_spawned_idx
    ON world_fish(world_id, spawned_at);

-- Durable idempotency record for each client shot command.
-- Store final response JSON so retries return the exact original result.
CREATE TABLE IF NOT EXISTS shot_commands (
    player_id BIGINT NOT NULL REFERENCES players(user_id) ON DELETE RESTRICT,
    command_id UUID NOT NULL,
    world_id TEXT NOT NULL REFERENCES game_worlds(world_id) ON DELETE RESTRICT,
    amount BIGINT NOT NULL CHECK (amount BETWEEN 1 AND 50),
    request_x DOUBLE PRECISION NOT NULL CHECK (request_x BETWEEN 0 AND 1),
    request_y DOUBLE PRECISION NOT NULL CHECK (request_y BETWEEN 0 AND 1),
    result JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (player_id, command_id)
);

COMMIT;
