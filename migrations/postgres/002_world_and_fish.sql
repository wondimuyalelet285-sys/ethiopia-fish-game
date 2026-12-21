-- 002: Shared game world, fish catalog, and live fish positions.
-- Rewards are virtual coins only. A reward is snapshotted onto each spawn.
BEGIN;

CREATE TABLE IF NOT EXISTS game_worlds (
    world_id TEXT PRIMARY KEY,
    sequence BIGINT NOT NULL DEFAULT 0 CHECK (sequence >= 0),
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS fish_types (
    fish_type_id TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    reward BIGINT NOT NULL CHECK (reward >= 0),
    hit_radius DOUBLE PRECISION NOT NULL CHECK (hit_radius > 0 AND hit_radius <= 1),
    is_special BOOLEAN NOT NULL DEFAULT FALSE,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS world_fish (
    fish_id UUID PRIMARY KEY,
    world_id TEXT NOT NULL REFERENCES game_worlds(world_id) ON DELETE CASCADE,
    fish_type_id TEXT NOT NULL REFERENCES fish_types(fish_type_id) ON DELETE RESTRICT,
    x DOUBLE PRECISION NOT NULL CHECK (x >= 0 AND x <= 1),
    y DOUBLE PRECISION NOT NULL CHECK (y >= 0 AND y <= 1),
    radius DOUBLE PRECISION NOT NULL CHECK (radius > 0 AND radius <= 1),
    reward BIGINT NOT NULL CHECK (reward >= 0),
    spawned_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at TIMESTAMPTZ,
    CHECK (expires_at IS NULL OR expires_at > spawned_at)
);

CREATE INDEX IF NOT EXISTS world_fish_world_spawned_idx
    ON world_fish(world_id, spawned_at, fish_id);
CREATE INDEX IF NOT EXISTS world_fish_world_position_idx
    ON world_fish(world_id, x, y);

INSERT INTO game_worlds(world_id)
VALUES ('ethiopia-public-ocean')
ON CONFLICT (world_id) DO NOTHING;

-- Initial virtual reward catalog. Tune values later through a reviewed migration.
INSERT INTO fish_types(fish_type_id, display_name, reward, hit_radius, is_special)
VALUES
    ('small_fish', 'Small Fish', 120, 0.035, FALSE),
    ('medium_fish', 'Medium Fish', 250, 0.050, FALSE),
    ('large_fish', 'Large Fish', 500, 0.070, FALSE),
    ('golden_fish', 'Golden Fish', 800, 0.060, TRUE),
    ('bomb', 'Bomb', 780, 0.055, TRUE)
ON CONFLICT (fish_type_id) DO NOTHING;

COMMIT;
