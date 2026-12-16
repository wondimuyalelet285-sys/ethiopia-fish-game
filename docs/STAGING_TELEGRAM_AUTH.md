# Telegram Web App initData verifier

## What this module does

`staging_telegram_auth.py` implements Telegram's bot-token HMAC validation for
Web App `initData`. It rejects duplicate fields, malformed signatures,
modified payloads, missing/invalid user IDs, expired timestamps, and
timestamps too far in the future. It returns only the user object whose
signature and timestamp have been verified.

## Safe integration contract

- Load the bot token from a staging-only secret manager/environment variable.
- Construct the verifier as a closure, for example
  `lambda raw: verify_telegram_init_data(raw, staging_bot_token)`.
- Inject that closure into `create_staging_app`; never accept a browser-supplied
  player ID as authentication.
- Keep production bot tokens separate from staging bot tokens.
- Do not log raw initData, bot tokens, signatures, or full user payloads.
- The configured maximum age defaults to 24 hours; use a shorter lifetime
  appropriate to the staging session policy.

## What remains

This is a tested verifier module, not a deployed authentication service.
It is not yet wired to a secret manager or staging launcher, and does not
provision infrastructure or modify `main.py`. Before public staging exposure,
add staging-only secret injection, rate limits, monitoring, and end-to-end
Telegram Mini App tests. Live Render remains unchanged.

## First-login account provisioning

The authenticated shot-command API now provisions a player account after
verifying Telegram initData and before returning a balance or processing a
shot. It uses only the verified Telegram user ID; browser-supplied player IDs
are never accepted. A verified Telegram username is stored only when present.

The first successful account creation receives **500 virtual coins**. Player
creation, coin-account creation, and the matching append-only
`welcome_grant` ledger row occur in one PostgreSQL transaction. The account's
unique user ID and `INSERT ... ON CONFLICT DO NOTHING` ensure simultaneous
first logins create one account and one welcome grant. Later logins do not
grant additional coins. Existing accounts keep their current balance.

Migration `008_player_account_provisioning.sql` grants the shot-command group
role INSERT access to `players` and `coin_accounts`; it does not grant
permission to update player identity fields or rewrite ledger history.
Integration tests cover repeat login and concurrent first login.

This remains staging code and schema preparation: migration 008 has not been
applied to a provisioned staging or production database, and the live Render
service is unchanged.
