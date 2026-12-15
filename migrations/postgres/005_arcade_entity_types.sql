-- Add authoritative entity types for the staging arcade.
-- Existing rows remain ordinary fish; no live SQLite database is changed.
BEGIN;

ALTER TABLE world_fish
    ADD COLUMN IF NOT EXISTS entity_type TEXT NOT NULL DEFAULT 'fish';

ALTER TABLE world_fish
    DROP CONSTRAINT IF EXISTS world_fish_entity_type_check;

ALTER TABLE world_fish
    ADD CONSTRAINT world_fish_entity_type_check
    CHECK (entity_type IN ('fish', 'golden_fish', 'shark', 'scorpion', 'bomb'));

-- Hazards must never award coins. Their future damage/penalty rules are
-- intentionally not implied by this schema-only milestone.
ALTER TABLE world_fish
    DROP CONSTRAINT IF EXISTS world_fish_hazard_no_reward_check;

ALTER TABLE world_fish
    ADD CONSTRAINT world_fish_hazard_no_reward_check
    CHECK (entity_type IN ('fish', 'golden_fish') OR reward = 0);

COMMIT;
