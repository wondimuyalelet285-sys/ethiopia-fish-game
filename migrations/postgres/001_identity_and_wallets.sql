-- 001: Player identity and virtual-coin wallets.
-- Safe for a fresh, isolated staging database. No production data is touched.
BEGIN;

CREATE TABLE IF NOT EXISTS players (
    user_id BIGINT PRIMARY KEY CHECK (user_id > 0),
    username VARCHAR(64) NOT NULL DEFAULT '',
    banned BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS coin_accounts (
    user_id BIGINT PRIMARY KEY REFERENCES players(user_id) ON DELETE RESTRICT,
    balance BIGINT NOT NULL DEFAULT 500 CHECK (balance >= 0),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

COMMIT;
