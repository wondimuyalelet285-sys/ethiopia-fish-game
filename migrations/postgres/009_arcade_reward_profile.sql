-- Enforce the arcade reward contract at the database boundary.
-- Ordinary fish award 1..1000 virtual coins; golden fish award exactly 80;
-- hazards award zero. These remain non-cash virtual coins.
BEGIN;

ALTER TABLE world_fish
    DROP CONSTRAINT IF EXISTS world_fish_reward_profile_check;

ALTER TABLE world_fish
    ADD CONSTRAINT world_fish_reward_profile_check
    CHECK (
        (entity_type = 'fish' AND reward BETWEEN 1 AND 1000)
        OR (entity_type = 'golden_fish' AND reward = 80)
        OR (entity_type IN ('shark', 'scorpion', 'bomb') AND reward = 0)
    );

COMMIT;
