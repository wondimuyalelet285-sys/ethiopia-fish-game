-- Fence stale outbox workers so expired leases cannot be acked/retried by old owners.
-- Apply only to the isolated staging PostgreSQL database.
BEGIN;

ALTER TABLE world_event_outbox
    ADD COLUMN IF NOT EXISTS lease_token UUID;

COMMIT;
