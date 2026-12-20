-- Server-authoritative arcade spawn/removal events and world-tick privileges.
-- Apply only to the isolated staging PostgreSQL database.
BEGIN;

ALTER TABLE world_event_outbox
    DROP CONSTRAINT IF EXISTS world_event_outbox_event_type_check;
ALTER TABLE world_event_outbox
    ADD CONSTRAINT world_event_outbox_event_type_check
    CHECK (event_type IN ('fish_moved', 'fish_removed', 'fish_spawned', 'shot_resolved'));

GRANT INSERT, DELETE ON TABLE world_fish TO fish_world_tick_runtime;
GRANT USAGE ON SEQUENCE world_event_outbox_outbox_id_seq TO fish_world_tick_runtime;

COMMIT;
