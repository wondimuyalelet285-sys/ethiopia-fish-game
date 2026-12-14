# Ethiopia Fish Game

A Telegram fish-shooting game starter project with **virtual, non-cashable coins**.

## Included
- Telegram `/start` command with a Web App launch button
- Fish-shooting mini-game interface
- Server-side virtual coin balance and shot results
- SQLite player database
- Admin Telegram commands: `/admin`, `/players`, `/givecoins`, `/ban`, `/unban`
- Amharic and English labels in the game interface

## Important
This starter uses virtual coins only. Coins have no cash value and cannot be deposited, sold, transferred for money, or withdrawn. Do not add real-money wagering or cash prizes without checking applicable law and obtaining required approvals.

## Run locally
1. Install Python 3.11 or newer.
2. Copy `.env.example` to `.env` and fill in every required value.
3. Set `BOT_TOKEN` from BotFather, `ADMIN_ID` to your numeric Telegram user ID, and `WEBAPP_URL` to your deployed HTTPS URL.
4. Keep `ALLOW_DEV_AUTH=false` in production. Local browser preview without Telegram authentication is intentionally disabled unless you explicitly enable it for local development.
5. Install dependencies: `pip install -r requirements.txt`
6. Run: `python main.py`

Telegram Web App authentication verifies Telegram's HMAC signature, rejects duplicate fields and invalid/future timestamps, and accepts data no older than one hour. Never expose your bot token or `.env` file.

## Deploy
Use a Python host that supports a persistent process and HTTPS. Set environment variables in the host dashboard; do not upload `.env` or your BotFather token to GitHub.

## Admin
Set `ADMIN_ID` in the host environment to your own numeric Telegram user ID. Do not commit real IDs or secrets. Admin commands are available only to that configured account:
- `/admin`
- `/players`
- `/givecoins TELEGRAM_ID AMOUNT`
- `/ban TELEGRAM_ID`
- `/unban TELEGRAM_ID`

## Game rules in this starter
- Each shot costs 1 virtual coin.
- A successful hit awards a virtual payout selected by the server.
- This is a simple prototype, not a production-grade anti-cheat or commercial game. Run exactly one Render web-service instance while Telegram long polling is enabled; multiple instances can cause Telegram `getUpdates` conflicts. Set `BOT_POLLING_ENABLED=false` on extra web instances, or use a single dedicated bot worker. Use persistent storage for SQLite; an ephemeral host filesystem can lose player balances on redeploy/restart.
