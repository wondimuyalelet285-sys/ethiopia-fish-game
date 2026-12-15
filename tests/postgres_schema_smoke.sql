-- Run after migrations/postgres/001_shared_world_ledger.sql with psql -v ON_ERROR_STOP=1.
BEGIN;

INSERT INTO players(user_id, username) VALUES (900001, 'schema_test');
INSERT INTO coin_accounts(user_id, balance) VALUES (900001, 500);
INSERT INTO coin_ledger(user_id, delta, balance_after, reason)
VALUES (900001, 500, 500, 'welcome_grant');

INSERT INTO game_worlds(world_id) VALUES ('schema-test-world');
INSERT INTO shot_commands(player_id, command_id, world_id, amount, request_x, request_y, result)
VALUES (
    900001,
    '00000000-0000-4000-8000-000000000001',
    'schema-test-world',
    1,
    0.5,
    0.5,
    '{"hit":false,"coins":500}'::jsonb
);

DO $$
BEGIN
    -- Negative balances must be rejected.
    BEGIN
        INSERT INTO coin_accounts(user_id, balance) VALUES (900002, -1);
        RAISE EXCEPTION 'negative balance unexpectedly accepted';
    EXCEPTION WHEN check_violation THEN
        NULL;
    END;

    -- Shot amount is bounded by the game rule.
    BEGIN
        INSERT INTO shot_commands(player_id, command_id, world_id, amount, request_x, request_y)
        VALUES (
            900001,
            '00000000-0000-4000-8000-000000000002',
            'schema-test-world',
            51,
            0.5,
            0.5
        );
        RAISE EXCEPTION 'invalid shot amount unexpectedly accepted';
    EXCEPTION WHEN check_violation THEN
        NULL;
    END;

    -- A shot cost must be negative and have a command ID.
    BEGIN
        INSERT INTO coin_ledger(user_id, delta, balance_after, reason, command_id)
        VALUES (
            900001,
            1,
            501,
            'shot_cost',
            '00000000-0000-4000-8000-000000000003'
        );
        RAISE EXCEPTION 'positive shot cost unexpectedly accepted';
    EXCEPTION WHEN check_violation THEN
        NULL;
    END;

    -- Same player + command + reason cannot be posted twice.
    BEGIN
        INSERT INTO coin_ledger(user_id, delta, balance_after, reason, command_id)
        VALUES (
            900001,
            -1,
            499,
            'shot_cost',
            '00000000-0000-4000-8000-000000000004'
        );
        INSERT INTO coin_ledger(user_id, delta, balance_after, reason, command_id)
        VALUES (
            900001,
            -1,
            498,
            'shot_cost',
            '00000000-0000-4000-8000-000000000004'
        );
        RAISE EXCEPTION 'duplicate command ledger entry unexpectedly accepted';
    EXCEPTION WHEN unique_violation THEN
        NULL;
    END;
END $$;

ROLLBACK;
