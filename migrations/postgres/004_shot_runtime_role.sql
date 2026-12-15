-- Least-privilege group role for the isolated PostgreSQL shot-command service.
-- Login credentials are provisioned separately by the staging operator.
-- Apply only to the dedicated staging database after migrations 001-003.

BEGIN;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'fish_shot_runtime') THEN
        CREATE ROLE fish_shot_runtime NOLOGIN;
    END IF;
END
$$;

GRANT USAGE ON SCHEMA public TO fish_shot_runtime;

REVOKE ALL ON TABLE players, coin_accounts, coin_ledger, game_worlds,
    world_fish, shot_commands, world_event_outbox FROM PUBLIC;

-- The shot service validates player state, locks the account and fish,
-- records an append-only ledger, consumes at most one fish, advances the
-- world sequence, and inserts its event into the transactional outbox.
GRANT SELECT ON TABLE players, coin_accounts, game_worlds, world_fish
    TO fish_shot_runtime;
GRANT SELECT, INSERT, UPDATE ON TABLE shot_commands TO fish_shot_runtime;
GRANT INSERT ON TABLE coin_ledger, world_event_outbox TO fish_shot_runtime;
GRANT UPDATE ON TABLE coin_accounts, game_worlds, shot_commands
    TO fish_shot_runtime;
GRANT DELETE ON TABLE world_fish TO fish_shot_runtime;

-- Identity columns use sequences; grant only the two sequences the service inserts into.
GRANT USAGE ON SEQUENCE coin_ledger_ledger_id_seq,
    world_event_outbox_outbox_id_seq TO fish_shot_runtime;

COMMIT;
