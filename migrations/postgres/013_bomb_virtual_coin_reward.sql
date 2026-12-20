-- Bomb kills award a fixed 780 non-cash virtual coins.
-- This migration changes only the isolated staging PostgreSQL schema.
BEGIN;

ALTER TABLE world_fish
    DROP CONSTRAINT IF EXISTS world_fish_reward_profile_check;

ALTER TABLE world_fish
    ADD CONSTRAINT world_fish_reward_profile_check
    CHECK (
        (entity_type = 'fish' AND reward BETWEEN 1 AND 1000)
        OR (entity_type = 'golden_fish' AND reward = 80)
        OR (entity_type = 'shark' AND reward BETWEEN 30 AND 400)
        OR (entity_type = 'bomb' AND reward = 780)
        OR (entity_type IN ('scorpion', 'strong_scorpion') AND reward = 0)
    );

COMMIT;
