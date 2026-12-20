-- Complete the world-tick role permissions required by PostgresWorldService.
-- The tick worker inserts newly spawned entities and deletes expired/offscreen
-- entities. Keep these permissions separate from the shot service role.

BEGIN;

GRANT INSERT, DELETE ON TABLE world_fish TO fish_world_tick_runtime;

COMMIT;
