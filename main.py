import asyncio
import hashlib
import hmac
import json
import logging
from contextlib import contextmanager
import os
import random
import sqlite3
import time
from urllib.parse import parse_qsl

from aiogram import Bot, Dispatcher
from aiogram.filters import Command
from aiogram.types import Message, InlineKeyboardMarkup, InlineKeyboardButton, WebAppInfo, Update
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
import uvicorn

load_dotenv()
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("ethiopia_fish_game")
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
WEBAPP_URL = os.getenv("WEBAPP_URL", "").strip()
ADMIN_ID_RAW = os.getenv("ADMIN_ID", "").strip()
ALLOW_DEV_AUTH = os.getenv("ALLOW_DEV_AUTH", "false").lower() == "true"
DB_PATH = os.getenv("DB_PATH", "fish_game.db")

if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN is missing. Set it in the hosting environment.")
if not WEBAPP_URL.startswith("https://"):
    raise RuntimeError("WEBAPP_URL must be a valid HTTPS Telegram Web App URL.")
if not ADMIN_ID_RAW.isdigit() or int(ADMIN_ID_RAW) <= 0:
    raise RuntimeError("ADMIN_ID must be set to your Telegram numeric user ID.")
ADMIN_ID = int(ADMIN_ID_RAW)
WEBHOOK_PATH = "/telegram/webhook"
# Derive a stable Telegram webhook secret without adding another dashboard secret.
WEBHOOK_SECRET = hashlib.sha256(f"ethiopia-fish-game:{BOT_TOKEN}".encode()).hexdigest()
if ALLOW_DEV_AUTH and os.getenv("RENDER", "").lower() == "true":
    raise RuntimeError("ALLOW_DEV_AUTH must never be enabled in production.")

bot = Bot(BOT_TOKEN)
dp = Dispatcher()
app = FastAPI(title="Ethiopia Fish Game")


@contextmanager
def db():
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db():
    with db() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS players (
            user_id INTEGER PRIMARY KEY,
            username TEXT DEFAULT '',
            coins INTEGER NOT NULL DEFAULT 500,
            banned INTEGER NOT NULL DEFAULT 0,
            created_at INTEGER NOT NULL
        )""")
        conn.execute("""CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )""")
        conn.execute("INSERT OR IGNORE INTO settings(key,value) VALUES('shot_cost','1')")
        conn.execute("INSERT OR IGNORE INTO settings(key,value) VALUES('daily_bonus','100')")


def get_player(user_id: int, username: str = ""):
    with db() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO players(user_id,username,coins,created_at) VALUES(?,?,500,?)",
            (user_id, username or "", int(time.time()))
        )
        if username:
            conn.execute("UPDATE players SET username=? WHERE user_id=?", (username, user_id))
        row = conn.execute("SELECT * FROM players WHERE user_id=?", (user_id,)).fetchone()
        return dict(row)


def verify_init_data(init_data: str):
    if ALLOW_DEV_AUTH and not init_data:
        return {"id": ADMIN_ID, "username": "local_test"}
    if not init_data:
        raise HTTPException(401, "Open this game from its Telegram bot.")
    if len(init_data) > 8192:
        raise HTTPException(401, "Telegram login data is too large.")
    try:
        pairs = parse_qsl(init_data, keep_blank_values=True, strict_parsing=True)
        if len(pairs) != len({key for key, _ in pairs}):
            raise ValueError("Duplicate fields")
        values = dict(pairs)
    except ValueError:
        raise HTTPException(401, "Invalid Telegram login data.")
    received_hash = values.pop("hash", None)
    if not received_hash:
        raise HTTPException(401, "Invalid Telegram login data.")
    data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(values.items()))
    secret_key = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
    calculated = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(calculated, received_hash):
        raise HTTPException(401, "Telegram login could not be verified.")
    try:
        auth_date = int(values.get("auth_date", "0"))
    except (TypeError, ValueError):
        raise HTTPException(401, "Invalid Telegram login timestamp.")
    now = int(time.time())
    if auth_date <= 0 or auth_date > now + 30:
        raise HTTPException(401, "Invalid Telegram login timestamp.")
    if now - auth_date > 3600:
        raise HTTPException(401, "Telegram login data expired. Reopen the game.")
    try:
        user = json.loads(values["user"])
        if not isinstance(user, dict) or type(user.get("id")) is not int or user["id"] <= 0:
            raise ValueError("Invalid user")
    except (KeyError, TypeError, ValueError, json.JSONDecodeError):
        raise HTTPException(401, "Telegram user data is missing or invalid.")
    return user


async def current_player(request: Request):
    init_data = request.headers.get("X-Telegram-Init-Data", "")
    user = verify_init_data(init_data)
    player = get_player(user["id"], str(user.get("username", ""))[:64])
    if player["banned"]:
        raise HTTPException(403, "This account is blocked.")
    return player


@app.get("/")
async def home():
    return FileResponse("index.html", headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer"})

@app.get("/api/state")
async def state(request: Request):
    player = await current_player(request)
    with db() as conn:
        shot_cost = int(conn.execute("SELECT value FROM settings WHERE key='shot_cost'").fetchone()[0])
    return {"user_id": player["user_id"], "coins": player["coins"], "shot_cost": shot_cost}



@app.post("/api/shoot")
async def shoot(request: Request):
    player = await current_player(request)

    try:
        payload = await request.json()
        amount = payload.get("amount", 1)

        if type(amount) is not int or not 1 <= amount <= 50:
            raise HTTPException(
                status_code=400,
                detail="Shot amount must be between 1 and 50."
            )
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid shot request.")

    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")

        fresh = conn.execute(
            "SELECT coins FROM players WHERE user_id=?",
            (player["user_id"],)
        ).fetchone()

        if not fresh or fresh["coins"] < amount:
            raise HTTPException(400, "Not enough virtual coins.")

        hit = random.random() < 0.62
        reward = random.choice([2, 5, 10]) if hit else 0

        new_balance = fresh["coins"] - amount + reward

        conn.execute(
            "UPDATE players SET coins=? WHERE user_id=?",
            (new_balance, player["user_id"])
        )

    return {
        "hit": hit,
        "amount": amount,
        "reward": reward,
        "coins": new_balance
    }



def is_admin(user_id: int):
    return user_id == ADMIN_ID


@dp.message(Command("start"))
async def start(message: Message):
    keyboard = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="🐟 Play Ethiopia Fish Game", web_app=WebAppInfo(url=WEBAPP_URL))
    ]])
    await message.answer(
        "🇪🇹 Welcome to Ethiopia Fish Game!\n"
        "You start with 500 virtual coins.\n"
        "Coins are for play only and have no cash value.",
        reply_markup=keyboard
    )


@dp.message(Command("admin"))
async def admin(message: Message):
    if not message.from_user or not is_admin(message.from_user.id):
        return await message.answer("⛔ Admin access only.")
    await message.answer(
        "👑 Admin commands:\n"
        "/players - player count\n"
        "/givecoins TELEGRAM_ID AMOUNT\n"
        "/ban TELEGRAM_ID\n"
        "/unban TELEGRAM_ID"
    )


@dp.message(Command("players"))
async def players(message: Message):
    if not message.from_user or not is_admin(message.from_user.id):
        return await message.answer("⛔ Admin access only.")
    with db() as conn:
        count = conn.execute("SELECT COUNT(*) FROM players").fetchone()[0]
    await message.answer(f"👥 Registered players: {count}")


@dp.message(Command("givecoins"))
async def givecoins(message: Message):
    if not message.from_user or not is_admin(message.from_user.id):
        return await message.answer("⛔ Admin access only.")
    parts = (message.text or "").split()
    if len(parts) != 3:
        return await message.answer("Use: /givecoins TELEGRAM_ID AMOUNT")
    try:
        target, amount = int(parts[1]), int(parts[2])
        if amount <= 0 or amount > 100000:
            raise ValueError()
    except ValueError:
        return await message.answer("Enter a valid Telegram ID and amount (1–100000).")
    get_player(target)
    with db() as conn:
        conn.execute("UPDATE players SET coins=coins+? WHERE user_id=?", (amount, target))
    await message.answer(f"✅ Added {amount} virtual coins to {target}.")


async def set_ban(message: Message, banned: int):
    if not message.from_user or not is_admin(message.from_user.id):
        return await message.answer("⛔ Admin access only.")
    parts = (message.text or "").split()
    if len(parts) != 2:
        return await message.answer("Use this command with a Telegram ID.")
    try:
        target = int(parts[1])
    except ValueError:
        return await message.answer("Telegram ID must be a number.")
    get_player(target)
    with db() as conn:
        conn.execute("UPDATE players SET banned=? WHERE user_id=?", (banned, target))
    await message.answer("✅ Account unblocked." if not banned else "🚫 Account blocked.")


@dp.message(Command("ban"))
async def ban(message: Message):
    await set_ban(message, 1)


@dp.message(Command("unban"))
async def unban(message: Message):
    await set_ban(message, 0)


@app.post(WEBHOOK_PATH)
async def telegram_webhook(request: Request):
    # Telegram includes this header only when the configured webhook secret matches.
    received_secret = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
    if not hmac.compare_digest(received_secret, WEBHOOK_SECRET):
        raise HTTPException(status_code=403, detail="Invalid webhook secret.")

    try:
        payload = await request.json()
        update = Update.model_validate(payload, context={"bot": bot})
    except (ValueError, TypeError):
        raise HTTPException(status_code=400, detail="Invalid Telegram update.")

    # Let processing errors return 5xx so Telegram can retry the update.
    await dp.feed_update(bot, update)
    return {"ok": True}


@app.on_event("startup")
async def startup():
    init_db()
    webhook_url = f"{WEBAPP_URL.rstrip('/')}{WEBHOOK_PATH}"
    await bot.set_webhook(
        url=webhook_url,
        secret_token=WEBHOOK_SECRET,
        allowed_updates=dp.resolve_used_update_types(),
        max_connections=10,
        drop_pending_updates=False,
    )
    logger.info("Telegram webhook configured successfully.")


@app.on_event("shutdown")
async def shutdown():
    # Keep the webhook configured across Render restarts and deployments.
    await bot.session.close()


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("PORT", "8000")))
