-- 006: Authoritative fish motion and spawn permissions for the shared world tick.
BEGIN;
ALTER TABLE world_fish
    ADD COLUMN IF NOT EXISTS velocity_x DOUBLE PRECISION NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS velocity_y DOUBLE PRECISION NOT NULL DEFAULT 0;
ALTER TABLE world_fish
    ADD CONSTRAINT world_fish_velocity_bounds
    CHECK (velocity_x BETWEEN -0.02 AND 0.02 AND velocity_y BETWEEN -0.02 AND 0.02);
GRANT SELECT ON fish_types TO fish_world_tick_runtime;
GRANT SELECT, INSERT, UPDATE, DELETE ON world_fish TO fish_world_tick_runtime;
GRANT UPDATE ON game_worlds TO fish_world_tick_runtime;
GRANT INSERT ON world_event_outbox TO fish_world_tick_runtime;
GRANT USAGE ON SEQUENCE world_event_outbox_outbox_id_seq TO fish_world_tick_runtime;
COMMIT;
