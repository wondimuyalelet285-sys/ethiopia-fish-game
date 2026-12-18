-- Permit a small off-screen margin so fish can enter and leave naturally.
-- The authoritative world worker removes fish after they cross this margin.
-- Apply only to the isolated staging PostgreSQL database.
BEGIN;

ALTER TABLE world_fish
    DROP CONSTRAINT IF EXISTS world_fish_x_check;
ALTER TABLE world_fish
    DROP CONSTRAINT IF EXISTS world_fish_y_check;

ALTER TABLE world_fish
    ADD CONSTRAINT world_fish_x_check CHECK (x BETWEEN -0.12 AND 1.12);
ALTER TABLE world_fish
    ADD CONSTRAINT world_fish_y_check CHECK (y BETWEEN -0.12 AND 1.12);

COMMIT;
