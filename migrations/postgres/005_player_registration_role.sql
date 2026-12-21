-- 005: Narrow player registration role for Telegram-authenticated users.
-- A caller must verify Telegram Web App initData before using this role.
-- Wallets are created once with the schema default; this role cannot change balances.
BEGIN;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'fish_player_runtime') THEN
        CREATE ROLE fish_player_runtime NOLOGIN;
    END IF;
END
$$;

GRANT USAGE ON SCHEMA public TO fish_player_runtime;
GRANT SELECT ON TABLE players, coin_accounts TO fish_player_runtime;
GRANT INSERT (user_id, username) ON TABLE players TO fish_player_runtime;
GRANT UPDATE (username) ON TABLE players TO fish_player_runtime;
GRANT INSERT (user_id) ON TABLE coin_accounts TO fish_player_runtime;

COMMIT;
