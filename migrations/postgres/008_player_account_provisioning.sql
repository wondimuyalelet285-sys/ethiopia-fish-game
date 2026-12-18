-- One-time, transactional player and virtual-coin account provisioning.
-- Apply only to the isolated staging database after migrations 001-007.

BEGIN;

-- The shot-command process is the only runtime allowed to create player
-- identities and coin accounts. Ledger entries remain append-only.
GRANT INSERT ON TABLE players, coin_accounts TO fish_shot_runtime;

COMMIT;
