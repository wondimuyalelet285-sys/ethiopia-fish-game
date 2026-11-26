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
2. Copy `.env.example` to `.env`.
3. Put your BotFather token in `BOT_TOKEN`.
4. Set `ALLOW_DEV_AUTH=true` only for local testing.
5. Install dependencies: `pip install -r requirements.txt`
6. Run: `python main.py`
7. Open `http://127.0.0.1:8000` in a browser for a local UI preview.

For Telegram Web App authentication, deploy behind HTTPS, set `WEBAPP_URL` to the HTTPS address, and set `ALLOW_DEV_AUTH=false`.

## Deploy
Use a Python host that supports a persistent process and HTTPS. Set environment variables in the host dashboard; do not upload `.env` or your BotFather token to GitHub.

## Admin
The configured `ADMIN_ID` is `5171693729`. Admin commands are available only to that Telegram account:
- `/admin`
- `/players`
- `/givecoins TELEGRAM_ID AMOUNT`
- `/ban TELEGRAM_ID`
- `/unban TELEGRAM_ID`

## Game rules in this starter
- Each shot costs 1 virtual coin.
- A successful hit awards a virtual payout selected by the server.
- This is a simple prototype, not a production-grade anti-cheat or commercial game.
