-- Strong scorpion kills award 300 virtual coins per shot coin (1..50).
-- Spawned entities store zero; reward is calculated from the trusted shot amount.
-- This migration applies only to the isolated staging PostgreSQL schema.
BEGIN;

ALTER TABLE world_fish
    DROP CONSTRAINT IF EXISTS world_fish_entity_type_check;

ALTER TABLE world_fish
    ADD CONSTRAINT world_fish_entity_type_check
    CHECK (entity_type IN ('fish', 'golden_fish', 'shark', 'scorpion', 'strong_scorpion', 'bomb'));

ALTER TABLE world_fish
    DROP CONSTRAINT IF EXISTS world_fish_reward_profile_check;

ALTER TABLE world_fish
    ADD CONSTRAINT world_fish_reward_profile_check
    CHECK (
        (entity_type = 'fish' AND reward BETWEEN 1 AND 1000)
        OR (entity_type = 'golden_fish' AND reward = 80)
        OR (entity_type = 'shark' AND reward BETWEEN 30 AND 400)
        OR (entity_type IN ('scorpion', 'strong_scorpion', 'bomb') AND reward = 0)
    );

COMMIT;
