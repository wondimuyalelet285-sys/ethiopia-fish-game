-- Least-privilege group roles for the isolated staging runtime.
-- Login roles/passwords are provisioned separately by the staging operator.
-- Apply only to the dedicated staging database after migrations 001 and 002.

BEGIN;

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
END
$$;

GRANT USAGE ON SCHEMA public
    TO fish_web_runtime, fish_world_tick_runtime, fish_outbox_runtime;

REVOKE ALL ON TABLE players, coin_accounts, coin_ledger, game_worlds,
    world_fish, shot_commands, world_event_outbox FROM PUBLIC;

-- Web gateway: identity/ban lookup and authoritative world snapshots only.
GRANT SELECT ON TABLE players, game_worlds, world_fish TO fish_web_runtime;

-- Single authoritative tick process: mutate world state and append outbox events.
GRANT SELECT ON TABLE game_worlds, world_fish TO fish_world_tick_runtime;
GRANT UPDATE ON TABLE game_worlds, world_fish TO fish_world_tick_runtime;
GRANT INSERT ON TABLE world_event_outbox TO fish_world_tick_runtime;
GRANT USAGE ON SEQUENCE world_event_outbox_outbox_id_seq TO fish_world_tick_runtime;

-- Outbox publisher: claim/lease/acknowledge events, but cannot alter game state.
GRANT SELECT, UPDATE ON TABLE world_event_outbox TO fish_outbox_runtime;

COMMIT;
