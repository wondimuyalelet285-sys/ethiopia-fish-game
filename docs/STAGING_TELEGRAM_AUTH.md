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
