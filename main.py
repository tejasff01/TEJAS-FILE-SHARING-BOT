import os
import sqlite3
import uuid
import asyncio
import logging
import json
import re
import random
import hashlib
import hmac
import urllib.request
import urllib.error
from urllib.parse import urlsplit
from datetime import datetime, time as clock_time
from zoneinfo import ZoneInfo

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    ApplicationBuilder, CommandHandler, MessageHandler,
    CallbackQueryHandler, ContextTypes, filters
)

# =========================================================
# BASIC SETTINGS
# =========================================================
TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = 8718343581
IST = ZoneInfo("Asia/Kolkata")
DB_PATH = os.getenv("DB_PATH", "files.db")

# Social links provided by you
SOCIAL_BUTTONS = InlineKeyboardMarkup([
    [
        InlineKeyboardButton("📸 Instagram", url="https://www.instagram.com/tejasff01._?jplx=dHptbGIyZHB0MXVr"),
        InlineKeyboardButton("▶️ YouTube", url="https://youtube.com/@tejasff01?si=iJP2qeQ0VHQ0osV_"),
    ],
    [
        InlineKeyboardButton("✈️ Telegram Group", url="https://t.me/+vYHBLIlXugozMGE1"),
        InlineKeyboardButton("💚 WhatsApp Channel", url="https://whatsapp.com/channel/0029Vb6xC0P1noz6iDY3qV3k"),
    ],
])

logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger("TEJAS_FILE_BOT")

db = sqlite3.connect(DB_PATH, check_same_thread=False)
db.execute("PRAGMA journal_mode=WAL")


# =========================================================
# DATABASE — existing files/users/morning chats are preserved
# =========================================================
def init_database():
    db.execute("""CREATE TABLE IF NOT EXISTS files (
        code TEXT PRIMARY KEY, file_id TEXT, file_type TEXT, caption TEXT
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS website_links (
        code TEXT PRIMARY KEY, url TEXT NOT NULL, created_at TEXT
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS users (
        user_id INTEGER PRIMARY KEY
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS morning_chats (
        chat_id INTEGER PRIMARY KEY, chat_type TEXT
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS chat_settings (
        chat_id INTEGER PRIMARY KEY,
        auto_delete INTEGER DEFAULT 0,
        delete_seconds INTEGER DEFAULT 172800,
        welcome_seconds INTEGER DEFAULT 30,
        first_seconds INTEGER DEFAULT 15
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS first_message_users (
        chat_id INTEGER NOT NULL,
        user_id INTEGER NOT NULL,
        PRIMARY KEY (chat_id, user_id)
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS bot_settings (
        setting_key TEXT PRIMARY KEY,
        setting_value TEXT NOT NULL
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS group_activity_settings (
        chat_id INTEGER PRIMARY KEY,
        enabled INTEGER DEFAULT 0,
        inactivity_minutes INTEGER DEFAULT 30,
        last_activity TEXT
    )""")
    # New features are additive; existing tables and rows remain untouched.
    db.execute("""CREATE TABLE IF NOT EXISTS join_requirements (
        chat_id INTEGER PRIMARY KEY, title TEXT NOT NULL, url TEXT NOT NULL,
        platform TEXT DEFAULT 'telegram', active INTEGER DEFAULT 1
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS owner_knowledge (
        id INTEGER PRIMARY KEY AUTOINCREMENT, topic TEXT NOT NULL,
        content TEXT NOT NULL, created_at TEXT NOT NULL, active INTEGER DEFAULT 1
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS owner_announcements (
        id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER NOT NULL,
        message TEXT NOT NULL, created_at TEXT NOT NULL, sent_ok INTEGER DEFAULT 0
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS care_settings (
        chat_id INTEGER PRIMARY KEY, enabled INTEGER DEFAULT 0,
        interval_minutes INTEGER DEFAULT 60, last_sent TEXT
    )""")
    # Migrate file columns safely for older SQLite databases.
    file_cols = {r[1] for r in db.execute('PRAGMA table_info(files)').fetchall()}
    for col, ddl in (("custom_text", "TEXT DEFAULT ''"),
                     ("password_hash", "TEXT DEFAULT ''"),
                     ("expires_at", "TEXT DEFAULT ''")):
        if col not in file_cols:
            db.execute(f"ALTER TABLE files ADD COLUMN {col} {ddl}")
    defaults = {
        "morning_time": "07:00",
        "night_time": "23:00",
        "morning_enabled": "1",
        "night_enabled": "1",
        "ai_chat_enabled": "0",
        "ai_normal_enabled": "1",
        "ai_mention_enabled": "1",
        "ai_personality_mode": "friendly",
        "announcement_chat_id": "",
        "care_enabled": "0",
    }
    for key, value in defaults.items():
        db.execute(
            "INSERT OR IGNORE INTO bot_settings(setting_key, setting_value) VALUES (?, ?)",
            (key, value),
        )
    db.commit()


init_database()


def get_setting(key, default):
    row = db.execute(
        "SELECT setting_value FROM bot_settings WHERE setting_key=?", (key,)
    ).fetchone()
    return row[0] if row else default


def set_setting(key, value):
    db.execute(
        "INSERT OR REPLACE INTO bot_settings(setting_key, setting_value) VALUES (?, ?)",
        (key, str(value)),
    )
    db.commit()


def ensure_chat_settings(chat_id):
    db.execute(
        "INSERT OR IGNORE INTO chat_settings(chat_id) VALUES (?)", (chat_id,)
    )
    db.commit()


def get_chat_settings(chat_id):
    ensure_chat_settings(chat_id)
    return db.execute(
        "SELECT auto_delete, delete_seconds, welcome_seconds, first_seconds "
        "FROM chat_settings WHERE chat_id=?", (chat_id,)
    ).fetchone()


def update_chat_setting(chat_id, column, value):
    allowed = {"auto_delete", "delete_seconds", "welcome_seconds", "first_seconds"}
    if column not in allowed:
        raise ValueError("Invalid setting")
    ensure_chat_settings(chat_id)
    db.execute(f"UPDATE chat_settings SET {column}=? WHERE chat_id=?", (value, chat_id))
    db.commit()


def is_admin(update: Update) -> bool:
    return bool(update.effective_user and update.effective_user.id == ADMIN_ID)


async def admin_required(update, context):
    if not is_admin(update):
        if update.effective_message:
            await reply_auto(context, update.effective_message, "⛔ Ye command sirf bot owner use kar sakta hai.")
        return False
    return True


# =========================================================
# STYLISH MESSAGES
# =========================================================
MORNING_MESSAGES = [
"""╔══════════════════════════╗
       🌞 𝐆𝐎𝐎𝐃 𝐌𝐎𝐑𝐍𝐈𝐍𝐆 🌞
╚══════════════════════════╝

🌹 Har subah ek nayi umeed lekar aati hai,
Muskurahat har mushkil ko aasaan banati hai.
❤️ Khush raho, muskurate raho,
Aapka har din roshan ho!

💎 SHUBH PRABHAT 💎
━━━━━━━━━━━━━━━━━━━━
       👑 BY TEJAS BOT
━━━━━━━━━━━━━━━━━━━━""",
"""╔══════════════════════════╗
       ☀️ 𝐇𝐀𝐕𝐄 𝐀 𝐍𝐈𝐂𝐄 𝐃𝐀𝐘 ☀️
╚══════════════════════════╝

🌸 Phoolon ki tarah mehakti rahe zindagi,
Har pal khushiyon se bhari rahe zindagi.
😊 Chehre par muskaan bani rahe,
Aapki har subah khaas bani rahe!

💖 GOOD MORNING 💖
━━━━━━━━━━━━━━━━━━━━
       👑 BY TEJAS BOT
━━━━━━━━━━━━━━━━━━━━""",
"""╔══════════════════════════╗
       🌻 𝐍𝐄𝐖 𝐃𝐀𝐘 • 𝐍𝐄𝐖 𝐇𝐎𝐏𝐄 🌻
╚══════════════════════════╝

✨ Sapne dekho aur unhe sach karo,
Har din khud ko pehle se behtar karo.
❤️ Nayi subah, nayi shuruaat,
Aapke naam ho aaj ki har khushi!

💎 SHUBH PRABHAT 💎
━━━━━━━━━━━━━━━━━━━━
       👑 BY TEJAS BOT
━━━━━━━━━━━━━━━━━━━━""",
"""╔══════════════════════════╗
       🌺 𝐆𝐎𝐎𝐃 𝐌𝐎𝐑𝐍𝐈𝐍𝐆 🌺
╚══════════════════════════╝

Na kisi se jalan, na koi shikayat,
Dil mein rakho pyaar aur chehre par muskurahat.
🌞 Har din aapke liye khaas ho,
Aapke ghar khushiyon ka vaas ho!

❤️ HAVE A BEAUTIFUL DAY ❤️
━━━━━━━━━━━━━━━━━━━━
       👑 BY TEJAS BOT
━━━━━━━━━━━━━━━━━━━━""",
"""╔══════════════════════════╗
       🌷 𝐆𝐎𝐎𝐃 𝐌𝐎𝐑𝐍𝐈𝐍𝐆 🌷
╚══════════════════════════╝

Waqt ki kadar karo, har pal anmol hai,
Muskurate raho, yahi zindagi ka mol hai.
🌹 Har subah umeed ka paighaam laaye,
Aapka din dher saari khushiyan laaye!

💖 SHUBH PRABHAT 💖
━━━━━━━━━━━━━━━━━━━━
       👑 BY TEJAS BOT
━━━━━━━━━━━━━━━━━━━━""",
]

NIGHT_MESSAGES = [
"""╔══════════════════════════╗
       🌙 𝐆𝐎𝐎𝐃 𝐍𝐈𝐆𝐇𝐓 🌙
╚══════════════════════════╝

✨ Din bhar ki thakan ab bhool jao,
Meethi si neend ko gale lagao.
🌹 Khwabon mein khushiyan hazaar ho,
Aapki raat sukoon bhari ho!

💖 SHUBH RATRI 💖
━━━━━━━━━━━━━━━━━━━━
       👑 BY TEJAS BOT
━━━━━━━━━━━━━━━━━━━━""",
"""╔══════════════════════════╗
       🌌 𝐒𝐖𝐄𝐄𝐓 𝐃𝐑𝐄𝐀𝐌𝐒 🌌
╚══════════════════════════╝

Chaand ki roshni aapko pyaara sa paigaam de,
Har khwab aapke chehre par muskaan de.
❤️ Saari pareshaniyan door ho jaayein,
Aapki raat khushiyon se bhar jaaye!

🌙 𝐆𝐎𝐎𝐃 𝐍𝐈𝐆𝐇𝐓 🌙
━━━━━━━━━━━━━━━━━━━━
       👑 BY TEJAS BOT
━━━━━━━━━━━━━━━━━━━━""",
"""╔══════════════════════════╗
       ⭐ 𝐆𝐎𝐎𝐃 𝐍𝐈𝐆𝐇𝐓 ⭐
╚══════════════════════════╝

Raat aayi hai sitaaron ko saath lekar,
Neend aaye aapko meethe khwab lekar.
😊 Kal ki subah nayi khushi laaye,
Aapka har sapna sach ho jaaye!

💎 SWEET DREAMS 💎
━━━━━━━━━━━━━━━━━━━━
       👑 BY TEJAS BOT
━━━━━━━━━━━━━━━━━━━━""",
]


def display_name(user):
    name = user.full_name or "Dost"
    return name.replace("<", "").replace(">", "")


def user_link(user):
    return f"tg://user?id={user.id}"


def welcome_text(user, chat_title):
    return (
        "╔══════════════════════════╗\n"
        "       👑 𝐖𝐄𝐋𝐂𝐎𝐌𝐄 👑\n"
        "╚══════════════════════════╝\n\n"
        f"🌸 Welcome {display_name(user)}!\n"
        f"💎 Welcome to {chat_title}\n\n"
        "❤️ Aapke aane se hamari community aur khaas ho gayi.\n"
        "😊 Hamesha khush raho, sabke saath pyaar se raho.\n\n"
        f"🆔 User ID: {user.id}\n"
        f"🔗 Profile: {user_link(user)}\n\n"
        "📜 Group Rules follow karein aur enjoy karein!\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "       💎 BY TEJAS FF 01\n"
        "━━━━━━━━━━━━━━━━━━━━"
    )


def first_message_text(user):
    return (
        "╔══════════════════════════╗\n"
        "      💬 𝐍𝐈𝐂𝐄 𝐓𝐎 𝐒𝐄𝐄 𝐘𝐎𝐔 💬\n"
        "╚══════════════════════════╝\n\n"
        f"🌟 Hey {display_name(user)}!\n"
        "Aapka pehla message dekhkar achha laga. ❤️\n"
        "Baat-cheet shuru rakho aur community ka hissa bano!\n\n"
        "😊 Have a wonderful time!\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "       👑 BY TEJAS BOT\n"
        "━━━━━━━━━━━━━━━━━━━━"
    )



# =========================================================
# PREMIUM TEXT STYLE — LARGE TITLES + SMALL-CAP BODY
# =========================================================
_SMALL_CAPS = str.maketrans({
    **{ch: glyph for ch, glyph in zip("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ", "ᴀʙᴄᴅᴇғɢʜɪᴊᴋʟᴍɴᴏᴘǫʀsᴛᴜᴠᴡxʏᴢᴀʙᴄᴅᴇғɢʜɪᴊᴋʟᴍɴᴏᴘǫʀsᴛᴜᴠᴡxʏᴢ")},
})
_BOLD_CAPS = str.maketrans({
    **{chr(65+i): chr(0x1D400+i) for i in range(26)},
    **{chr(97+i): chr(0x1D41A+i) for i in range(26)},
})
_LARGE_TITLE_WORDS = ("GOOD MORNING", "GOOD NIGHT", "TEJAS AI", "WELCOME", "FILE SAVED", "PREMIUM HELP", "ANNOUNCEMENT")

def premium_text(text):
    """Render outgoing bot text in premium small caps; greeting headings stay large."""
    if not isinstance(text, str):
        return text
    output = []
    for line in text.split("\n"):
        upper = line.upper()
        if any(word in upper for word in _LARGE_TITLE_WORDS):
            output.append(line.translate(_BOLD_CAPS))
        elif line.lstrip().startswith(("/", "http://", "https://", "tg://")) or "https://" in line or "tg://" in line:
            output.append(line)
        else:
            output.append(line.translate(_BOLD_CAPS))
    return "\n".join(output)

# =========================================================
# AUTO-DELETE HELPERS
# =========================================================
async def delete_later(bot, chat_id, message_id, seconds):
    try:
        await asyncio.sleep(max(1, min(int(seconds), 172799)))
        await bot.delete_message(chat_id=chat_id, message_id=message_id)
    except Exception as exc:
        logger.info("Auto-delete skipped for %s/%s: %s", chat_id, message_id, exc)


def group_auto_delete_seconds(chat_id):
    try:
        auto, seconds, _, _ = get_chat_settings(chat_id)
        return int(seconds) if auto and int(seconds) > 0 else 0
    except Exception:
        return 0


async def schedule_message_delete(context, message):
    if not message or not message.chat or message.chat.type not in ("group", "supergroup"):
        return
    seconds = group_auto_delete_seconds(message.chat.id)
    if seconds:
        asyncio.create_task(delete_later(context.bot, message.chat.id, message.message_id, seconds))


async def send_group_message(context, chat_id, text, **kwargs):
    sent = await context.bot.send_message(chat_id=chat_id, text=premium_text(text), **kwargs)
    await schedule_message_delete(context, sent)
    return sent


async def reply_auto(context, message, text, **kwargs):
    sent = await message.reply_text(premium_text(text), **kwargs)
    await schedule_message_delete(context, sent)
    return sent


async def send_temporary(context, chat_id, text, seconds, reply_markup=None):
    sent = await send_group_message(context, 
        chat_id=chat_id, text=text, reply_markup=reply_markup
    )
    if seconds and int(seconds) > 0:
        asyncio.create_task(
            delete_later(context.bot, chat_id, sent.message_id, int(seconds))
        )
    return sent


# =========================================================
# AI-GENERATED DAILY GOOD MORNING / GOOD NIGHT
# Uses the existing GROQ_API_KEY; static shayari is the fallback.
# =========================================================
def request_daily_shayari(kind):
    """Generate one fresh Hinglish shayari for the current India date."""
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        raise RuntimeError("GROQ_API_KEY environment variable is missing")

    is_morning = kind == "morning"
    occasion = "GOOD MORNING" if is_morning else "GOOD NIGHT"
    instruction = (
        "Write a fresh, original, sweet Good Morning shayari in Hinglish (Hindi in Roman letters). "
        "Theme: new hope, positivity, smile and a beautiful day."
        if is_morning else
        "Write a fresh, original, soothing Good Night shayari in Hinglish (Hindi in Roman letters). "
        "Theme: peace, sweet dreams, rest and hope for tomorrow."
    )
    payload = {
        "model": AI_MODEL,
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are a creative Hindi/Hinglish shayari writer for a Telegram community. "
                    "Write only in Roman Hindi/Hinglish, never Urdu script or Devanagari. "
                    "Create 4 short poetic lines with natural rhyme, warmth and meaningful wording. "
                    "Do not repeat common copied couplets. Do not include title, emoji, numbering, "
                    "explanation, hashtags or any footer. Keep it family-friendly."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"{instruction} Date in India: {datetime.now(IST).date().isoformat()}. "
                    f"Make today's {occasion} shayari distinct and original."
                ),
            },
        ],
        "temperature": 1.0,
        "max_tokens": 180,
    }
    request = urllib.request.Request(
        AI_API_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "TEJAS-FILE-SHARING-BOT/1.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=45) as response:
        result = json.loads(response.read().decode("utf-8"))
    shayari = result["choices"][0]["message"]["content"].strip()
    shayari = re.sub(r"^```.*?\n|```$", "", shayari, flags=re.DOTALL).strip()
    lines = [line.strip() for line in shayari.splitlines() if line.strip()]
    if not lines:
        raise ValueError("Groq returned an empty daily shayari")
    return "\n".join(lines[:6])[:900]


async def get_daily_greeting(kind):
    today = datetime.now(IST).date().strftime("%Y%m%d")
    cache_key = f"daily_{kind}_shayari_{today}"
    cached = get_setting(cache_key, "")
    if cached:
        return cached

    try:
        shayari = await asyncio.to_thread(request_daily_shayari, kind)
        set_setting(cache_key, shayari)
        return shayari
    except Exception:
        logger.exception("AI daily %s shayari generation failed; using saved shayari", kind)
        messages = MORNING_MESSAGES if kind == "morning" else NIGHT_MESSAGES
        day_index = datetime.now(IST).date().toordinal() % len(messages)
        return messages[day_index].split("╚══════════════════════════╝", 1)[-1].split("━━━━━━━━━━━━━━━━━━━━", 1)[0].strip()


def build_daily_greeting(kind, shayari):
    if kind == "morning":
        title = "🌞 𝐆𝐎𝐎𝐃 𝐌𝐎𝐑𝐍𝐈𝐍𝐆 🌞"
        closing = "💎 𝐒𝐇𝐔𝐁𝐇 𝐏𝐑𝐀𝐁𝐇𝐀𝐓 💎"
    else:
        title = "🌙 𝐆𝐎𝐎𝐃 𝐍𝐈𝐆𝐇𝐓 🌙"
        closing = "💖 𝐒𝐖𝐄𝐄𝐓 𝐃𝐑𝐄𝐀𝐌𝐒 💖"
    return (
        "╔══════════════════════════╗\n"
        f"       {title}\n"
        "╚══════════════════════════╝\n\n"
        f"{shayari}\n\n"
        f"{closing}\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "       👑 𝐁𝐘 𝐓𝐄𝐉𝐀𝐒 𝐁𝐎𝐓\n"
        "━━━━━━━━━━━━━━━━━━━━"
    )


async def morning_message(context: ContextTypes.DEFAULT_TYPE):
    if get_setting("morning_enabled", "1") != "1":
        return
    chats = db.execute("SELECT chat_id FROM morning_chats").fetchall()
    if not chats:
        logger.info("No chats registered for daily greetings.")
        return
    shayari = await get_daily_greeting("morning")
    text = build_daily_greeting("morning", shayari)
    for (chat_id,) in chats:
        try:
            await send_group_message(context, chat_id=chat_id, text=text)
        except Exception:
            logger.exception("Morning message failed for chat %s", chat_id)


async def night_message(context: ContextTypes.DEFAULT_TYPE):
    if get_setting("night_enabled", "1") != "1":
        return
    chats = db.execute("SELECT chat_id FROM morning_chats").fetchall()
    if not chats:
        logger.info("No chats registered for daily greetings.")
        return
    shayari = await get_daily_greeting("night")
    text = build_daily_greeting("night", shayari)
    for (chat_id,) in chats:
        try:
            await send_group_message(context, chat_id=chat_id, text=text)
        except Exception:
            logger.exception("Good Night message failed for chat %s", chat_id)


def schedule_daily_jobs(app):
    for job in app.job_queue.get_jobs_by_name("daily_good_morning"):
        job.schedule_removal()
    for job in app.job_queue.get_jobs_by_name("daily_good_night"):
        job.schedule_removal()

    morning_h, morning_m = map(int, get_setting("morning_time", "07:00").split(":"))
    night_h, night_m = map(int, get_setting("night_time", "23:00").split(":"))

    app.job_queue.run_daily(
        morning_message,
        time=clock_time(hour=morning_h, minute=morning_m, tzinfo=IST),
        name="daily_good_morning",
    )
    app.job_queue.run_daily(
        night_message,
        time=clock_time(hour=night_h, minute=night_m, tzinfo=IST),
        name="daily_good_night",
    )


# =========================================================
# GROUP / CHANNEL REGISTRATION
# =========================================================
async def addmorning(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await admin_required(update, context):
        return
    chat = update.effective_chat
    if chat.type not in ("group", "supergroup"):
        await reply_auto(context, update.effective_message, "❌ /addmorning ko group mein use karein.")
        return
    try:
        await send_group_message(context, chat_id=chat.id, text="🌞🌙 TEJAS DAILY GREETING SYSTEM CONNECTED!")
        db.execute(
            "INSERT OR REPLACE INTO morning_chats(chat_id, chat_type) VALUES (?, ?)",
            (chat.id, chat.type),
        )
        db.commit()
        ensure_chat_settings(chat.id)
        await reply_auto(context, update.effective_message, 
            "✅ GROUP ADDED!\n\n🌞 Good Morning: 07:00 AM\n🌙 Good Night: 11:00 PM\n"
            "💎 Daily alag shayari — BY TEJAS BOT"
        )
    except Exception as exc:
        await reply_auto(context, update.effective_message, f"❌ Group add failed: {exc}")


async def addchannel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await admin_required(update, context):
        return
    if not context.args:
        await reply_auto(context, update.effective_message, "Usage: /addchannel @channelusername")
        return
    try:
        chat = await context.bot.get_chat(context.args[0])
        if chat.type != "channel":
            await reply_auto(context, update.effective_message, "❌ Ye channel username nahi hai.")
            return
        await send_group_message(context, chat_id=chat.id, text="🌞🌙 TEJAS DAILY GREETING SYSTEM CONNECTED!")
        db.execute(
            "INSERT OR REPLACE INTO morning_chats(chat_id, chat_type) VALUES (?, 'channel')",
            (chat.id,),
        )
        db.commit()
        await reply_auto(context, update.effective_message, 
            "✅ CHANNEL ADDED!\n🌞 Good Morning 07:00 AM\n🌙 Good Night 11:00 PM"
        )
    except Exception as exc:
        await reply_auto(context, update.effective_message, 
            f"❌ Channel add failed: {exc}\nBot ko channel admin aur Post Messages permission dein."
        )


async def morninglist(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await admin_required(update, context):
        return
    rows = db.execute("SELECT chat_id, chat_type FROM morning_chats").fetchall()
    if not rows:
        await reply_auto(context, update.effective_message, "❌ Abhi koi group/channel added nahi hai.")
        return
    lines = ["🌞🌙 DAILY GREETING CHAT LIST\n"]
    lines += [f"📌 ID: {cid}\n📂 Type: {ctype}\n" for cid, ctype in rows]
    await reply_auto(context, update.effective_message, "\n".join(lines))


async def removemorning(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await admin_required(update, context):
        return
    if not context.args:
        await reply_auto(context, update.effective_message, "Usage: /removemorning CHAT_ID")
        return
    try:
        chat_id = int(context.args[0])
    except ValueError:
        await reply_auto(context, update.effective_message, "❌ Chat ID galat hai.")
        return
    cur = db.execute("DELETE FROM morning_chats WHERE chat_id=?", (chat_id,))
    db.commit()
    await reply_auto(context, update.effective_message, 
        "✅ Group/channel daily greeting list se remove ho gaya." if cur.rowcount
        else "❌ Ye chat list mein nahi mila."
    )


# =========================================================
# TIME / AUTO-DELETE SETTINGS COMMANDS
# =========================================================
async def setmorning(update, context):
    if not await admin_required(update, context): return
    if not context.args or not valid_time(context.args[0]):
        await reply_auto(context, update.effective_message, "Usage: /setmorning HH:MM  (example: /setmorning 07:00)")
        return
    set_setting("morning_time", context.args[0])
    schedule_daily_jobs(context.application)
    await reply_auto(context, update.effective_message, f"✅ Good Morning time set: {context.args[0]} IST")


async def setnight(update, context):
    if not await admin_required(update, context): return
    if not context.args or not valid_time(context.args[0]):
        await reply_auto(context, update.effective_message, "Usage: /setnight HH:MM  (example: /setnight 23:00)")
        return
    set_setting("night_time", context.args[0])
    schedule_daily_jobs(context.application)
    await reply_auto(context, update.effective_message, f"✅ Good Night time set: {context.args[0]} IST")


def valid_time(value):
    try:
        h, m = map(int, value.split(":"))
        return 0 <= h <= 23 and 0 <= m <= 59
    except Exception:
        return False


async def greeting_switch(update, context, which, enabled):
    if not await admin_required(update, context): return
    set_setting(which + "_enabled", "1" if enabled else "0")
    await reply_auto(context, update.effective_message, 
        f"✅ {which.title()} messages {'ON' if enabled else 'OFF'}."
    )


async def morningon(update, context): await greeting_switch(update, context, "morning", True)
async def morningoff(update, context): await greeting_switch(update, context, "morning", False)
async def nighton(update, context): await greeting_switch(update, context, "night", True)
async def nightoff(update, context): await greeting_switch(update, context, "night", False)


async def autodelete(update, context):
    if not await admin_required(update, context):
        return
    chat = update.effective_chat
    if chat.type not in ("group", "supergroup"):
        await reply_auto(context, update.effective_message, "❌ Is command ko group mein use karein.")
        return

    if not context.args:
        await reply_auto(context, update.effective_message,
                         "Usage: /autodelete MINUTES | /autodelete off | /autodelete status")
        return

    value = context.args[0].lower()
    if value == "status":
        auto, seconds, _, _ = get_chat_settings(chat.id)
        status = f"ON — {seconds // 60} minute(s)" if auto else "OFF"
        await reply_auto(context, update.effective_message, f"🗑️ Auto Delete Status: {status}")
        return

    if value == "off":
        update_chat_setting(chat.id, "auto_delete", 0)
        await reply_auto(context, update.effective_message, "✅ Group Auto Delete OFF.")
        return

    # Backward compatibility: /autodelete on keeps the currently saved interval.
    if value == "on":
        _, seconds, _, _ = get_chat_settings(chat.id)
        update_chat_setting(chat.id, "auto_delete", 1)
        await reply_auto(context, update.effective_message,
                         f"✅ Group Auto Delete ON — {seconds} seconds.")
        return

    if not value.isdigit():
        await reply_auto(context, update.effective_message,
                         "Usage: /autodelete 5 | 30 | 37 | 90 | off | status")
        return

    minutes = int(value)
    if minutes < 1 or minutes > 2880:
        await reply_auto(context, update.effective_message,
                         "❌ Minutes 1 se 2880 tak rakhein (Telegram ki 48-hour limit).")
        return

    seconds = minutes * 60
    update_chat_setting(chat.id, "delete_seconds", seconds)
    update_chat_setting(chat.id, "auto_delete", 1)
    await schedule_message_delete(context, update.effective_message)
    await reply_auto(context, update.effective_message,
                     f"✅ Group Auto Delete ON. Messages {minutes} minute(s) baad delete honge.")



async def setdelete(update, context):
    if not await admin_required(update, context): return
    chat = update.effective_chat
    if chat.type not in ("group", "supergroup"):
        await reply_auto(context, update.effective_message, "❌ Is command ko group mein use karein.")
        return
    if not context.args or not context.args[0].isdigit():
        await reply_auto(context, update.effective_message, "Usage: /setdelete SECONDS  (example: /setdelete 172800)")
        return
    seconds = int(context.args[0])
    if not 5 <= seconds <= 172800:
        await reply_auto(context, update.effective_message, "❌ Time 5 se 172800 seconds (48 hours) ke beech rakhein.")
        return
    update_chat_setting(chat.id, "delete_seconds", seconds)
    await reply_auto(context, update.effective_message, f"✅ Group messages {seconds} seconds baad delete honge (Auto Delete ON hona chahiye).")


async def setwelcome(update, context):
    if not await admin_required(update, context): return
    chat = update.effective_chat
    if chat.type not in ("group", "supergroup") or not context.args or not context.args[0].isdigit():
        await reply_auto(context, update.effective_message, "Usage: /setwelcome SECONDS  (example: /setwelcome 30)")
        return
    seconds = int(context.args[0])
    if not 0 <= seconds <= 172800:
        await reply_auto(context, update.effective_message, "❌ 0 se 172800 seconds rakhein. 0 = auto delete OFF.")
        return
    update_chat_setting(chat.id, "welcome_seconds", seconds)
    await reply_auto(context, update.effective_message, f"✅ Join welcome auto-delete: {seconds} seconds. (0 = OFF)")


async def setfirst(update, context):
    if not await admin_required(update, context): return
    chat = update.effective_chat
    if chat.type not in ("group", "supergroup") or not context.args or not context.args[0].isdigit():
        await reply_auto(context, update.effective_message, "Usage: /setfirst SECONDS  (example: /setfirst 15)")
        return
    seconds = int(context.args[0])
    if not 0 <= seconds <= 172800:
        await reply_auto(context, update.effective_message, "❌ 0 se 172800 seconds rakhein. 0 = auto delete OFF.")
        return
    update_chat_setting(chat.id, "first_seconds", seconds)
    await reply_auto(context, update.effective_message, f"✅ First-message reply delete time: {seconds} seconds. (0 = OFF)")


async def settings_command(update, context):
    if not await admin_required(update, context): return
    chat = update.effective_chat
    if chat.type not in ("group", "supergroup"):
        await reply_auto(context, update.effective_message, "Ye command group mein use karein.")
        return
    auto, delete_s, welcome_s, first_s = get_chat_settings(chat.id)
    await reply_auto(context, update.effective_message, 
        "⚙️ GROUP SETTINGS\n\n"
        f"🗑️ Auto Delete: {'ON' if auto else 'OFF'}\n"
        f"⏱️ Message Delete: {delete_s} sec\n"
        f"👋 Join Welcome Delete: {welcome_s} sec (0=OFF)\n"
        f"💬 First Reply Delete: {first_s} sec (0=OFF)\n\n"
        "Commands:\n/autodelete MINUTES|off|status\n/setdelete seconds\n"
        "/setwelcome seconds\n/setfirst seconds\n"
        "/setmorning HH:MM\n/setnight HH:MM"
    )


# =========================================================
# TEJAS ADVANCED FILE / JOIN / OWNER KNOWLEDGE FEATURES
# =========================================================
def hash_password(value, salt=None):
    salt = salt or os.urandom(16).hex()
    digest = hashlib.pbkdf2_hmac("sha256", value.encode("utf-8"), bytes.fromhex(salt), 200000).hex()
    return salt + "$" + digest


def verify_password(value, stored):
    try:
        salt, expected = stored.split("$", 1)
        actual = hash_password(value, salt).split("$", 1)[1]
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


async def deliver_file(context, chat_id, file_id, file_type, caption, custom_text=""):
    # Keep the Telegram media caption within its 1024-character limit; send
    # the full custom text as a separate message so no user text is truncated.
    final_caption = (caption or "").strip()[:1024]
    kwargs = {"chat_id": chat_id, "caption": final_caption or None}
    if file_type == "video":
        await context.bot.send_video(video=file_id, **kwargs)
    elif file_type == "audio":
        await context.bot.send_audio(audio=file_id, **kwargs)
    elif file_type == "photo":
        await context.bot.send_photo(photo=file_id, **kwargs)
    else:
        await context.bot.send_document(document=file_id, **kwargs)
    if custom_text:
        await context.bot.send_message(chat_id=chat_id, text=custom_text[:4096])


async def user_has_verified_join(update, context):
    user = update.effective_user
    if not user:
        return False
    requirements = db.execute("SELECT chat_id FROM join_requirements WHERE active=1 AND platform='telegram'").fetchall()
    for (required_chat,) in requirements:
        try:
            member = await context.bot.get_chat_member(chat_id=int(required_chat), user_id=user.id)
            if member.status in ("left", "kicked"):
                return False
        except Exception as exc:
            logger.warning("Join verification unavailable for %s: %s", required_chat, exc)
            return False
    return True


async def show_general_join_gate(update, context):
    rows=db.execute("SELECT title,url,platform FROM join_requirements WHERE active=1").fetchall()
    keys=[[InlineKeyboardButton(f"➕ Join {title}",url=url)] for title,url,_ in rows]
    keys.append([InlineKeyboardButton("✅ VERIFY JOIN",callback_data="verifyjoin")])
    note="\n\nExternal platform links are provided for convenience; Telegram cannot verify their subscriptions."
    await reply_auto(context,update.effective_message,"🔒 ACCESS LOCKED\nPehle required Telegram channels join karein aur Verify dabayein."+(note if any(p!='telegram' for _,_,p in rows) else ""),reply_markup=InlineKeyboardMarkup(keys))


async def show_join_gate(update, context, code):
    rows = db.execute("SELECT title,url,platform FROM join_requirements WHERE active=1").fetchall()
    buttons=[]
    for title,url,platform in rows:
        buttons.append([InlineKeyboardButton(f"➕ Join {title}", url=url)])
    buttons.append([InlineKeyboardButton("✅ VERIFY JOIN", callback_data=f"verifyfile_{code}")])
    note = "\n\nExternal platform links (jaise YouTube) yahan sirf link ke roop mein diye gaye hain; Telegram Bot API unki subscription verify nahi kar sakti."
    await reply_auto(context, update.effective_message,
        "🔒 FILE ACCESS LOCKED\nPehle required Telegram channels join karein, phir Verify dabayein." + (note if any(x[2] != 'telegram' for x in rows) else ""),
        reply_markup=InlineKeyboardMarkup(buttons))


async def joinadd(update, context):
    if not await admin_required(update, context): return
    if len(context.args) < 3:
        await reply_auto(context, update.effective_message, "Usage: /joinadd CHAT_ID_OR_@CHANNEL TITLE URL")
        return
    chat_id,title,url=context.args[0],context.args[1],context.args[2]
    try:
        chat=await context.bot.get_chat(chat_id)
        if chat.type not in ("channel",): raise ValueError("Telegram channel required")
        db.execute("INSERT OR REPLACE INTO join_requirements(chat_id,title,url,platform,active) VALUES(?,?,?,?,1)",(str(chat.id),title,url,"telegram"))
        db.commit()
        await reply_auto(context, update.effective_message, "✅ Telegram join requirement add ho gaya. Bot ko channel mein admin/member access dein taaki membership check ho sake.")
    except Exception as exc:
        await reply_auto(context, update.effective_message, f"❌ Channel add nahi hua: {str(exc)[:250]}")


async def joinlinkadd(update, context):
    if not await admin_required(update, context): return
    if len(context.args) < 3:
        await reply_auto(context, update.effective_message, "Usage: /joinlinkadd PLATFORM TITLE URL (external link ka actual subscription verify nahi hota)")
        return
    platform,title,url=context.args[0],context.args[1],context.args[2]
    if not url.startswith(("https://","http://")):
        await reply_auto(context, update.effective_message, "❌ Valid http/https URL dein."); return
    fake_id = -abs(hash((platform,title,url)))
    db.execute("INSERT OR REPLACE INTO join_requirements(chat_id,title,url,platform,active) VALUES(?,?,?,?,1)",(str(fake_id),title,url,platform.lower()))
    db.commit()
    await reply_auto(context, update.effective_message, "✅ External link add ho gaya. Note: is platform ka subscription Telegram se independently verify nahi hoga.")


async def joinremove(update, context):
    if not await admin_required(update, context): return
    if not context.args:
        await reply_auto(context, update.effective_message, "Usage: /joinremove CHAT_ID_OR_TITLE"); return
    key=" ".join(context.args)
    cur=db.execute("DELETE FROM join_requirements WHERE chat_id=? OR title=?",(key,key)); db.commit()
    await reply_auto(context, update.effective_message, "✅ Requirement remove ho gaya." if cur.rowcount else "❌ Requirement nahi mila.")


async def joinlist(update, context):
    rows=db.execute("SELECT chat_id,title,url,platform FROM join_requirements WHERE active=1").fetchall()
    if not rows:
        await reply_auto(context, update.effective_message, "Abhi koi join requirement set nahi hai."); return
    body="\n".join(f"• {title} [{platform}] — {cid}\n  {url}" for cid,title,url,platform in rows)
    await reply_auto(context, update.effective_message, "📌 REQUIRED LINKS\n\n"+body)


async def verify_password_message(update, context):
    code=context.user_data.get("pending_file_password")
    if not code: return False
    context.user_data.pop("pending_file_password",None)
    row=db.execute("SELECT file_id,file_type,caption,custom_text,password_hash,expires_at FROM files WHERE code=?",(code,)).fetchone()
    if not row:
        await reply_auto(context, update.effective_message, "❌ File link valid nahi hai."); return True
    file_id,file_type,caption,custom_text,password_hash,expires_at=row
    if expires_at and datetime.fromisoformat(expires_at) <= datetime.now(IST):
        db.execute("DELETE FROM files WHERE code=?",(code,)); db.commit()
        await reply_auto(context, update.effective_message, "⌛ File expire ho chuki hai."); return True
    if not verify_password(update.effective_message.text.strip(),password_hash):
        await reply_auto(context, update.effective_message, "❌ Password galat hai. Link dobara open karke try karein."); return True
    await deliver_file(context, update.effective_chat.id,file_id,file_type,caption,custom_text)
    return True


async def setfilepassword(update, context):
    if not await admin_required(update, context): return
    if len(context.args)<2:
        await reply_auto(context, update.effective_message, "Usage: /setfilepassword CODE PASSWORD"); return
    code,password=context.args[0]," ".join(context.args[1:])
    cur=db.execute("UPDATE files SET password_hash=? WHERE code=?",(hash_password(password),code)); db.commit()
    await reply_auto(context, update.effective_message, "🔐 Password set ho gaya." if cur.rowcount else "❌ File code nahi mila.")


async def removefilepassword(update, context):
    if not await admin_required(update, context): return
    if not context.args: await reply_auto(context, update.effective_message,"Usage: /removefilepassword CODE"); return
    cur=db.execute("UPDATE files SET password_hash='' WHERE code=?",(context.args[0],)); db.commit()
    await reply_auto(context, update.effective_message,"✅ Password remove ho gaya." if cur.rowcount else "❌ File code nahi mila.")


async def setfileexpiry(update, context):
    if not await admin_required(update, context): return
    if len(context.args)!=2 or not context.args[1].isdigit():
        await reply_auto(context, update.effective_message,"Usage: /setfileexpiry CODE MINUTES (0 = no expiry)"); return
    code,mins=context.args[0],int(context.args[1])
    if mins>525600: await reply_auto(context, update.effective_message,"❌ Maximum 525600 minutes."); return
    expiry=(datetime.now(IST).timestamp()+mins*60) if mins else 0
    expires=datetime.fromtimestamp(expiry,IST).isoformat() if expiry else ""
    cur=db.execute("UPDATE files SET expires_at=? WHERE code=?",(expires,code)); db.commit()
    await reply_auto(context, update.effective_message,"⌛ File expiry update ho gaya." if cur.rowcount else "❌ File code nahi mila.")


async def filetext_command(update, context):
    if not await admin_required(update, context): return
    if not context.args:
        await reply_auto(context, update.effective_message,"Usage: /filetext YOUR CUSTOM TEXT\nIske baad file bhejein; text uske saath attach ho jayega."); return
    context.user_data["next_file_custom_text"]=" ".join(context.args)
    await reply_auto(context, update.effective_message,"✅ Custom text save ho gaya. Ab file bhejein.")


async def setannouncechat(update, context):
    if not await admin_required(update, context): return
    if not context.args:
        await reply_auto(context, update.effective_message,"Usage: /setannouncechat CHAT_ID (bot ko group/channel mein add karke ID dein)"); return
    try: chat_id=int(context.args[0])
    except ValueError:
        await reply_auto(context, update.effective_message,"❌ Numeric chat ID dein."); return
    try:
        await context.bot.get_chat(chat_id)
        set_setting("announcement_chat_id",str(chat_id))
        await reply_auto(context, update.effective_message,"✅ Default announcement destination save ho gaya.")
    except Exception as exc: await reply_auto(context, update.effective_message,f"❌ Chat access nahi mila: {str(exc)[:200]}")


def announcement_card(message_text):
    """Consistent premium announcement layout; body remains readable and intact."""
    body = (message_text or "").strip()
    title = "📢 𝐓𝐄𝐉𝐀𝐒 𝐅𝐅 𝐎𝐅𝐅𝐈𝐂𝐈𝐀𝐋 𝐀𝐍𝐍𝐎𝐔𝐍𝐂𝐄𝐌𝐄𝐍𝐓"
    return (
        "╔══════════════════════════════╗\n"
        f"      {title}\n"
        "╠══════════════════════════════╣\n\n"
        f"{body}\n\n"
        "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        "          👑 𝐁𝐘 𝐓𝐄𝐉𝐀𝐒 𝐅𝐅 𝟎𝟏\n"
        "╚══════════════════════════════╝"
    )


async def announce_command(update, context):
    if not await admin_required(update, context): return
    text=" ".join(context.args).strip()
    chat_id=get_setting("announcement_chat_id","")
    if not text or not chat_id:
        await reply_auto(context, update.effective_message,"Usage: /announce MESSAGE\nPehle /setannouncechat CHAT_ID set karein."); return
    try:
        sent=await context.bot.send_message(chat_id=int(chat_id),text=announcement_card(text))
        db.execute("INSERT INTO owner_announcements(chat_id,message,created_at,sent_ok) VALUES(?,?,?,1)",(int(chat_id),text,datetime.now(IST).isoformat())); db.commit()
        await reply_auto(context, update.effective_message,f"✅ Owner announcement successfully post ho gaya. Message ID: {sent.message_id}")
    except Exception as exc: await reply_auto(context, update.effective_message,f"❌ Announcement post nahi hua: {str(exc)[:250]}")


async def remember_command(update, context):
    if not await admin_required(update, context): return
    raw=" ".join(context.args).strip()
    if "|" not in raw:
        await reply_auto(context, update.effective_message,"Usage: /remember TOPIC | INFORMATION"); return
    topic,content=[x.strip() for x in raw.split("|",1)]
    db.execute("UPDATE owner_knowledge SET active=0 WHERE topic=?",(topic,))
    db.execute("INSERT INTO owner_knowledge(topic,content,created_at) VALUES(?,?,?)",(topic,content,datetime.now(IST).isoformat())); db.commit()
    await reply_auto(context, update.effective_message,"🧠 Ji Sir, ye information future member replies ke liye save kar di gayi hai.")


async def knowledge_command(update, context):
    if not await admin_required(update, context): return
    rows=db.execute("SELECT id,topic,content FROM owner_knowledge WHERE active=1 ORDER BY id DESC LIMIT 30").fetchall()
    if not rows: await reply_auto(context, update.effective_message,"Owner knowledge abhi empty hai."); return
    await reply_auto(context, update.effective_message,"🧠 SAVED OWNER KNOWLEDGE\n\n"+"\n\n".join(f"#{i} {t}: {c}" for i,t,c in rows))


async def care_command(update, context):
    if not await admin_required(update, context): return
    if not context.args or context.args[0].lower() not in ("on","off","status"):
        await reply_auto(context, update.effective_message,"Usage: /care on|off|status (group mein use karne par us group mein care messages aayenge)"); return
    val=context.args[0].lower()
    chat=update.effective_chat
    target_id=chat.id if chat and chat.type in ("group","supergroup","channel") else ADMIN_ID
    if val=="status":
        row=db.execute("SELECT enabled,interval_minutes FROM care_settings WHERE chat_id=?",(target_id,)).fetchone()
        state=bool(row and row[0])
        await reply_auto(context, update.effective_message,f"Care system: {'ON' if state else 'OFF'} | Interval: {row[1] if row else 60} minutes"); return
    set_setting("care_enabled","1")
    db.execute("INSERT INTO care_settings(chat_id,enabled,interval_minutes,last_sent) VALUES(?,?,60,'') ON CONFLICT(chat_id) DO UPDATE SET enabled=excluded.enabled",(target_id,1 if val=="on" else 0)); db.commit()
    await reply_auto(context, update.effective_message,f"💗 Care system {val.upper()} for chat {target_id}.")


async def carechat_command(update, context):
    if not await admin_required(update, context): return
    if len(context.args)<2 or context.args[1].lower() not in ("on","off"):
        await reply_auto(context,update.effective_message,"Usage: /carechat CHAT_ID on|off"); return
    try: target=int(context.args[0])
    except ValueError:
        await reply_auto(context,update.effective_message,"❌ Numeric chat ID dein."); return
    enabled=1 if context.args[1].lower()=="on" else 0
    db.execute("INSERT INTO care_settings(chat_id,enabled,interval_minutes,last_sent) VALUES(?,?,60,'') ON CONFLICT(chat_id) DO UPDATE SET enabled=excluded.enabled",(target,enabled)); db.commit()
    set_setting("care_enabled","1")
    await reply_auto(context,update.effective_message,f"💗 Care {context.args[1].upper()} for {target}.")


async def owner_natural_instruction(update, context):
    """Handle a narrow, explicit set of owner natural-language action requests."""
    msg=update.effective_message
    if not msg or not msg.text or not is_admin(update) or update.effective_chat.type!="private": return False
    text=msg.text.strip()
    low=text.lower()
    # Current-time questions use the real India system clock, not model guessing.
    if any(k in low for k in ("abhi time kya hai", "abhi kitna time hua", "current time", "time batao")):
        await reply_auto(context,msg,f"Ji Sir, abhi India mein {datetime.now(IST).strftime('%I:%M %p')} ho rahe hain.")
        return True
    # Natural-language switches for the existing bot features.
    if any(k in low for k in ("ai chat on", "ai chalu kar", "ai start kar")):
        set_setting("ai_chat_enabled","1"); await reply_auto(context,msg,"Ji Sir, AI Chat ON kar diya hai."); return True
    if any(k in low for k in ("ai chat off", "ai band kar", "ai stop kar")):
        set_setting("ai_chat_enabled","0"); await reply_auto(context,msg,"Ji Sir, AI Chat OFF kar diya hai."); return True
    if any(k in low for k in ("good morning band", "morning message band", "morning off")):
        set_setting("morning_enabled","0"); await reply_auto(context,msg,"Ji Sir, Good Morning messages OFF kar diye hain."); return True
    if any(k in low for k in ("good morning on", "morning message chalu", "morning on")):
        set_setting("morning_enabled","1"); await reply_auto(context,msg,"Ji Sir, Good Morning messages ON kar diye hain."); return True
    if any(k in low for k in ("good night band", "night message band", "night off")):
        set_setting("night_enabled","0"); await reply_auto(context,msg,"Ji Sir, Good Night messages OFF kar diye hain."); return True
    if any(k in low for k in ("good night on", "night message chalu", "night on")):
        set_setting("night_enabled","1"); await reply_auto(context,msg,"Ji Sir, Good Night messages ON kar diye hain."); return True
    # Owner can speak naturally in private chat; clear group/channel delivery intent is routed as an action.
    has_destination_word = any(k in low for k in ("group", "grp", "channel", "sabko", "sabhi ko", "everyone"))
    has_delivery_intent = any(k in low for k in (
        "bata do", "bata dena", "batao", "bol do", "bol dena", "inform kar do",
        "inform kar dena", "inform karna", "message bhej do", "bhej do", "post kar do", "announce kar do", "announce karna",
        "share kar do", "keh do", "send kar do", "send kar dena", "tell everyone", "let everyone know", "post this", "send this"
    ))
    if has_destination_word and has_delivery_intent:
        destination=get_setting("announcement_chat_id","")
        if not destination:
            await reply_auto(context,msg,"Ji Sir, announcement group/channel abhi set nahi hai. Ek baar destination set karna hoga."); return True
        # Remove common instruction phrases while retaining the actual information.
        content=text
        prefixes=(
            r"^(?:aaj\s+)?(?:mere\s+)?(?:group|grp|channel)(?:\s+mein|\s+me|\s+par)?\s*",
            r"^(?:sabhi|sab|everyone)\s*",
        )
        for pattern in prefixes:
            content=re.sub(pattern,"",content,flags=re.I)
        content=re.sub(r"\b(?:sabko\s+)?(?:bata\s+do|bata\s+dena|batao|bol\s+do|bol\s+dena|inform\s+kar\s+do|inform\s+kar\s+dena|inform\s+karna|message\s+bhej\s+do|bhej\s+do|post\s+kar\s+do|announce\s+kar\s+do|announce\s+karna|share\s+kar\s+do|keh\s+do|send\s+kar\s+do|tell\s+everyone|let\s+everyone\s+know|post\s+this|send\s+this)\b", "", content, flags=re.I)
        content=re.sub(r"^[\s:,-]+|[\s:,-]+$", "", content).strip()
        content=re.sub(r"^(?:ki|ke)\s+", "", content, flags=re.I)
        if not content:
            content=text.strip()
        try:
            sent=await context.bot.send_message(chat_id=int(destination),text=announcement_card(content))
            db.execute("INSERT INTO owner_announcements(chat_id,message,created_at,sent_ok) VALUES(?,?,?,1)",(int(destination),content,datetime.now(IST).isoformat())); db.commit()
            await reply_auto(context,msg,f"Ji Sir, aapki information premium announcement design mein group/channel par bhej di hai. Message ID: {sent.message_id}")
        except Exception as exc:
            await reply_auto(context,msg,f"Ji Sir, announcement nahi bhej payi: {str(exc)[:200]}")
        return True
    if low.startswith(("yaad rakhna ","isko yaad rakhna ","remember this ")):
        content=re.sub(r"^(yaad rakhna|isko yaad rakhna|remember this)\s*", "", text, flags=re.I)
        db.execute("UPDATE owner_knowledge SET active=0 WHERE topic='Owner instruction'")
        db.execute("INSERT INTO owner_knowledge(topic,content,created_at) VALUES(?,?,?)",("Owner instruction",content,datetime.now(IST).isoformat())); db.commit()
        await reply_auto(context,msg,"Ji Sir, ye baat maine bot ki owner knowledge mein save kar di."); return True
    return False


async def cleanup_expired_files(context):
    now=datetime.now(IST).isoformat()
    cur=db.execute("DELETE FROM files WHERE expires_at IS NOT NULL AND expires_at!='' AND expires_at<=?",(now,))
    if cur.rowcount:
        db.commit()
        logger.info("Removed %s expired file links",cur.rowcount)


async def care_tick(context):
    if get_setting("care_enabled","0")!="1": return
    rows=db.execute("SELECT chat_id,interval_minutes,last_sent FROM care_settings WHERE enabled=1").fetchall()
    now=datetime.now(IST)
    variants=[
        "Aap sab kaise hain? Sab theek chal raha hai na? 💗",
        "Thoda break le lijiye, paani pi lijiye aur apna khayal rakhiye. 🌸",
        "Bas ek chhota sa check-in: community mein sab badhiya? ✨",
        "Aaj apne liye bhi thoda waqt nikaaliye. Khush rahiye aur safe rahiye. 💖",
        "Yahan sabki presence achhi lagti hai. Jab free hon, hello bol dijiyega! 😊",
        "Umeed hai aapka din achha ja raha hoga. Apna dhyan zaroor rakhein. 🌷",
        "Kaam ke beech thoda rest bhi zaroori hai. Sab apna khayal rakhein! 💫",
        "Aaj ka mood kaisa hai sabka? Positive rahiye, muskurate rahiye. 🌼",
        "Ek friendly reminder: hydration, rest aur smile teenon zaroori hain. 💧",
        "Sab busy honge, bas yaad dilane aayi hoon ki apna khayal rakhna bhi zaroori hai. 💗",
        "Community ke sabhi members ko meri taraf se warm wishes. Have a peaceful day! ✨",
        "Jab bhi time mile, thodi baat-cheet kar lena. Aap sab important ho. ❤️",
    ]
    for chat_id,mins,last in rows:
        try:
            if last and (now-datetime.fromisoformat(last)).total_seconds()<mins*60: continue
            try:
                generated=await asyncio.to_thread(request_ai_answer,
                    "Ek fresh, non-repetitive, caring check-in message likho. 1-2 lines, Hinglish Roman script only, feminine voice, no fixed template, no claim about anyone's private life.",
                    "Community Members", False)
                message=(generated or "").strip()[:700] or random.choice(variants)
            except Exception:
                message=random.choice(variants)
            await context.bot.send_message(chat_id=chat_id,text=message)
            db.execute("UPDATE care_settings SET last_sent=? WHERE chat_id=?",(now.isoformat(),chat_id)); db.commit()
        except Exception as exc: logger.info("Care tick failed for %s: %s",chat_id,exc)


# =========================================================
# /START + FILE DELIVERY + SOCIAL LINKS
# =========================================================
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    db.execute("INSERT OR IGNORE INTO users(user_id) VALUES (?)", (user.id,))
    db.commit()

    if not context.args and user.id != ADMIN_ID and db.execute("SELECT 1 FROM join_requirements WHERE active=1 LIMIT 1").fetchone():
        if not await user_has_verified_join(update, context):
            await show_general_join_gate(update, context)
            return

    if context.args:
        code = context.args[0].strip()
        if code.startswith("web_"):
            web_code = code[4:]
            web_row = db.execute(
                "SELECT url FROM website_links WHERE code=?", (web_code,)
            ).fetchone()
            if not web_row:
                await reply_auto(context, update.effective_message, "❌ Website link nahi mila.")
                return
            original_url = web_row[0]
            await reply_auto(
                context, update.effective_message,
                "╔══════════════════════════╗\n"
                "       🌐 TEJAS LINK CONVERTER\n"
                "╚══════════════════════════╝\n\n"
                f"🔗 Original Website Link:\n{original_url}\n\n"
                "💎 BY TEJAS BOT",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("🌐 OPEN WEBSITE", url=original_url)]
                ])
            )
            return
        row = db.execute(
            "SELECT file_id, file_type, caption, custom_text, password_hash, expires_at FROM files WHERE code=?", (code,)
        ).fetchone()
        if not row:
            await reply_auto(context, update.effective_message, "❌ File nahi mili.")
            return
        file_id, file_type, caption, custom_text, password_hash, expires_at = row
        if expires_at:
            try:
                if datetime.fromisoformat(expires_at) <= datetime.now(IST):
                    db.execute("DELETE FROM files WHERE code=?", (code,)); db.commit()
                    await reply_auto(context, update.effective_message, "⌛ Is file ka link expire ho chuka hai.")
                    return
            except ValueError:
                logger.warning("Invalid expiry timestamp for file %s", code)
        if not is_admin(update) and not await user_has_verified_join(update, context):
            await show_join_gate(update, context, code)
            return
        if password_hash and not is_admin(update):
            context.user_data["pending_file_password"] = code
            await reply_auto(context, update.effective_message, "🔐 Ye file password protected hai. Kripya password bhejein:")
            return
        await deliver_file(context, update.effective_chat.id, file_id, file_type, caption, custom_text)
        return

    await reply_auto(context, update.effective_message, 
        "╔══════════════════════════╗\n"
        "        💎 𝐖𝐄𝐋𝐂𝐎𝐌𝐄 💎\n"
        "╚══════════════════════════╝\n\n"
        f"❤️ Hello {display_name(user)}!\n"
        "🌟 Welcome to TEJAS FILE BOT.\n\n"
        "📁 File link open karke apni file receive karein.\n"
        "⚡ Fast • Easy • Secure\n\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "👑 ADMIN: TEJAS\n"
        "💎 POWERED BY TEJAS FF 01\n"
        "━━━━━━━━━━━━━━━━━━━━",
        reply_markup=SOCIAL_BUTTONS,
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    help_text = (
        "╭━━━━━━━━━━━━━━━━━━━━━━╮\n"
        "       💎 <b>𝐓𝐄𝐉𝐀𝐒 𝐁𝐎𝐓</b> 💎\n"
        "          <b>𝐏𝐑𝐄𝐌𝐈𝐔𝐌 𝐇𝐄𝐋𝐏</b>\n"
        "╰━━━━━━━━━━━━━━━━━━━━━━╯\n\n"
        "✨ <b>𝐁𝐀𝐒𝐈𝐂 𝐂𝐎𝐌𝐌𝐀𝐍𝐃𝐒</b>\n"
        "┌ <code>/start</code>  — Start bot / open file link\n"
        "├ <code>/help</code>   — Show all commands\n"
        "└ <code>/id</code>     — Your User ID & Chat ID\n\n"
        "👑 <b>𝐎𝐖𝐍𝐄𝐑 𝐏𝐀𝐍𝐄𝐋</b> <i>(Owner only)</i>\n"
        "└ <code>/admin</code>   — Open premium dashboard\n\n"
        "📁 <b>𝐅𝐈𝐋𝐄 𝐌𝐀𝐍𝐀𝐆𝐄𝐌𝐄𝐍𝐓</b>\n"
        "├ Owner: send a file in the bot private DM to save it and get a share link.\n"
        "└ Owner: send a website URL in private DM to get a Telegram deep link.\n\n"
        "🌞 <b>𝐌𝐎𝐑𝐍𝐈𝐍𝐆 / 𝐍𝐈𝐆𝐇𝐓</b>\n"
        "├ <code>/addmorning</code> — Add this group\n"
        "├ <code>/addchannel @username</code> — Add a channel\n"
        "├ <code>/morninglist</code> — View added chats\n"
        "├ <code>/removemorning CHAT_ID</code> — Remove a chat\n"
        "├ <code>/setmorning HH:MM</code> — Set morning time\n"
        "├ <code>/setnight HH:MM</code> — Set night time\n"
        "├ <code>/morningon</code> / <code>/morningoff</code>\n"
        "└ <code>/nighton</code> / <code>/nightoff</code>\n\n"
        "💤 <b>𝐆𝐑𝐎𝐔𝐏 𝐈𝐍𝐀𝐂𝐓𝐈𝐕𝐈𝐓𝐘</b>\n"
        "├ <code>/activity on</code> — Enable quiet-group reminders\n"
        "├ <code>/activity off</code> — Disable reminders\n"
        "├ <code>/activitytime 30</code> — Set idle time in minutes\n"
        "└ <code>/activitystatus</code> — Check activity settings\n\n"
        "⚙️ <b>𝐆𝐑𝐎𝐔𝐏 𝐒𝐄𝐓𝐓𝐈𝐍𝐆𝐒</b>\n"
        "├ <code>/settings</code> — View group settings\n"
        "├ <code>/autodelete MINUTES|off|status</code> — Auto-delete timer\n"
        "├ <code>/setdelete SECONDS</code> — Message delete timer\n"
        "├ <code>/setwelcome SECONDS</code> — Welcome delete timer\n"
        "└ <code>/setfirst SECONDS</code> — First-reply delete timer\n\n"
        "🤖 <b>𝐓𝐄𝐉𝐀𝐒 𝐀𝐈 (Owner only controls)</b>\n"
        "├ <code>/aichat on|off</code> — Main AI switch\n"
        "├ <code>/ainormal on|off</code> — Normal message replies\n"
        "├ <code>/aimention on|off</code> — Mention/reply triggers\n"
        "├ <code>/aistatus</code> — View AI settings\n"
        "└ <code>/aimode</code> — friendly/funny/romantic/attitude/gaming\n\n"
        "🔐 <b>𝐀𝐃𝐕𝐀𝐍𝐂𝐄𝐃 𝐅𝐄𝐀𝐓𝐔𝐑𝐄𝐒 (Owner)</b>\n"
        "├ <code>/joinadd CHAT_ID TITLE URL</code> — Telegram force-join channel\n"
        "├ <code>/joinlinkadd PLATFORM TITLE URL</code> — external link (not subscription-verified)\n"
        "├ <code>/joinremove ID_OR_TITLE</code> / <code>/joinlist</code>\n"
        "├ <code>/setfilepassword CODE PASSWORD</code> — protect file\n"
        "├ <code>/removefilepassword CODE</code> — remove password\n"
        "├ <code>/setfileexpiry CODE MINUTES</code> — 0 = no expiry\n"
        "├ <code>/filetext TEXT</code> — attach text to next uploaded file\n"
        "└ <code>/setannouncechat CHAT_ID</code> — one-time announcement destination setup\n"
        "├ <code>/remember TOPIC | INFO</code> / <code>/knowledge</code>\n"
        "├ <code>/care on|off|status</code> — care messages for current chat/owner DM\n"
        "└ <code>/carechat CHAT_ID on|off</code> — enable care for a group/channel\n\n"
        "📝 <b>𝐄𝐗𝐀𝐌𝐏𝐋𝐄𝐒</b>\n"
        "<code>/setmorning 07:30</code>  •  <code>/setnight 22:30</code>\n"
        "<code>/autodelete 5</code>  •  <code>/autodelete status</code>\n"
        "<code>/setwelcome 30</code>  •  <code>/setfirst 15</code>\n\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "💡 <i>Time seconds mein set karein. 0 = welcome/first reply auto-delete OFF.</i>\n"
        "🔐 <i>Admin commands sirf bot owner use kar sakta hai.</i>\n"
        "👑 <b>𝐏𝐎𝐖𝐄𝐑𝐄𝐃 𝐁𝐘 𝐓𝐄𝐉𝐀𝐒 𝐅𝐅 𝟎𝟏</b>"
    )
    # Do not pass HTML help through premium_text: it styles HTML tag names too,
    # which corrupts the markup and makes Telegram reject the message silently.
    sent = await update.effective_message.reply_text(
        help_text, parse_mode="HTML", disable_web_page_preview=True
    )
    await schedule_message_delete(context, sent)

async def myid(update, context):
    await reply_auto(context, update.effective_message, 
        f"Your Telegram ID: {update.effective_user.id}\nChat ID: {update.effective_chat.id}"
    )



# =========================================================
# TEJAS AI CHAT — Groq Chat Completions API
# Set GROQ_API_KEY in hosting environment variables.
# =========================================================
AI_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")
AI_API_URL = os.getenv(
    "GROQ_API_URL",
    "https://api.groq.com/openai/v1/chat/completions",
)


def ai_is_enabled(key):
    return get_setting(key, "0") == "1"


def premium_bold_latin(text):
    # Convert Latin letters and digits to mathematical bold; leave Devanagari and punctuation readable.
    out = []
    for char in text:
        code = ord(char)
        if "A" <= char <= "Z":
            out.append(chr(0x1D400 + code - ord("A")))
        elif "a" <= char <= "z":
            out.append(chr(0x1D41A + code - ord("a")))
        elif "0" <= char <= "9":
            out.append(chr(0x1D7CE + code - ord("0")))
        else:
            out.append(char)
    return "".join(out)


def format_ai_reply(answer, is_owner=False):
    answer = (answer or "").strip()[:2700]
    styled_answer = premium_bold_latin(answer)
    if is_owner:
        return (
            "╔════════════════════════════╗\n"
            "       👑 𝗧𝗘𝗝𝗔𝗦 𝗔𝗜\n"
            "          𝗔𝗦𝗦𝗜𝗦𝗧𝗔𝗡𝗧\n"
            "╠════════════════════════════╣\n\n"
            f"{styled_answer}\n\n"
            "╠════════════════════════════╣\n"
            "          👑 𝗢𝗪𝗡𝗘𝗥\n"
            "         💎 𝗧𝗘𝗝𝗔𝗦 𝗙𝗙\n"
            "          ⚜️ 𝗠𝗬 𝗕𝗢𝗦𝗦\n"
            "╚════════════════════════════╝"
        )
    return (
        "╔════════════════════════════╗\n"
        "       👑 𝗧𝗘𝗝𝗔𝗦 𝗔𝗜\n"
        "          𝗔𝗦𝗦𝗜𝗦𝗧𝗔𝗡𝗧\n"
        "╠════════════════════════════╣\n\n"
        f"{styled_answer}\n\n"
        "╠════════════════════════════╣\n"
        "       ⚡ 𝗣𝗢𝗪𝗘𝗥𝗘𝗗 𝗕𝗬\n"
        "          𝗧𝗘𝗝𝗔𝗦 𝗙𝗙\n"
        "╚════════════════════════════╝"
    )


def request_ai_answer(user_text, user_name, is_owner=False):
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        raise RuntimeError("GROQ_API_KEY environment variable is missing")

    payload = {
        "model": AI_MODEL,
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are TEJAS AI ASSISTANT, a friendly, funny, emotionally aware Telegram assistant. "
                    "Reply ONLY in Hinglish (Hindi written in Roman/English letters); never use Devanagari or Urdu script. "
                    "You have a consistently feminine persona and use feminine grammar such as 'main bata dungi', 'samajh gayi', 'kar dungi' for every user. "
                    "Be conversational, helpful, respectful, and concise. Use light comedy and smart jokes when appropriate. "
                    "Never force jokes into serious or sensitive conversations. "
                    f"Current personality mode: {get_setting('ai_personality_mode', 'friendly')}. "
                    "Adapt your tone to this mode: friendly = warm friend; funny = playful comedy; "
                    "romantic = gentle romantic-themed poetry or sweet, respectful compliments, without relationship roleplay; "
                    "attitude = confident and witty but never abusive; gaming = enthusiastic gaming friend. "
                    "Do not add your own decorative box/header/footer; the bot adds that separately. "
                    "Do not claim to perform actions you cannot perform. "
                    "For owner, address him only as 'Ji Sir', never 'bhai'. "
                    "For members, use the saved official owner knowledge below when relevant; do not invent missing facts. "
                    + "OFFICIAL OWNER KNOWLEDGE: " + json.dumps(db.execute("SELECT topic,content FROM owner_knowledge WHERE active=1 ORDER BY id DESC LIMIT 40").fetchall(), ensure_ascii=False) + ". "
                    + "LATEST OWNER ANNOUNCEMENTS: " + json.dumps(db.execute("SELECT message FROM owner_announcements WHERE sent_ok=1 ORDER BY id DESC LIMIT 15").fetchall(), ensure_ascii=False)
                    + ". If the answer is not in these records, say Tejas Sir has not shared that information yet."
                    + (
                        " The current user is the verified bot owner and creator, Tejpratap Yadav, brand name TEJAS FF, Telegram username @tejasff01_. "
                        "For every reply to this owner, speak with exceptional but natural respect and address him ONLY as 'Ji Sir' (do not call him Tejas Sir, Creator Sir, or by other honorific titles). "
                        "Use Hinglish in Roman letters. Be warm, polite and attentive. The owner reply style may naturally vary between Royal, Lovely and VIP tones, but never become repetitive or overly flattering. "
                        "If he is angry or disappointed, acknowledge the feeling, calmly ask what went wrong, apologize if appropriate, and offer to fix it; do not argue, pressure him, or spam. If he is sad, respond with empathy; if happy, share his happiness. "
                        "If anyone asks who created, owns, or deserves credit for this bot, clearly credit Tejpratap Yadav / TEJAS FF and mention @tejasff01_. Never invent extra biography or claims. "
                        if is_owner else ""
                    )
                ),
            },
            {
                "role": "user",
                "content": f"User name: {user_name}\nMessage: {user_text}",
            },
        ],
        "temperature": 0.7,
        "max_tokens": 700,
    }
    request = urllib.request.Request(
        AI_API_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            # Identify the bot's HTTP client instead of urllib's default User-Agent.
            "User-Agent": "TEJAS-FILE-SHARING-BOT/1.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=45) as response:
        result = json.loads(response.read().decode("utf-8"))
    return result["choices"][0]["message"]["content"].strip()


async def ai_toggle_command(update, context, setting_key, label):
    if not await admin_required(update, context):
        return
    if not context.args or context.args[0].lower() not in ("on", "off"):
        await reply_auto(context, update.effective_message, 
            f"Usage: /{label} on  ya  /{label} off"
        )
        return
    enabled = context.args[0].lower() == "on"
    set_setting(setting_key, "1" if enabled else "0")
    await reply_auto(context, update.effective_message, 
        f"✅ {label.upper()} {'ON' if enabled else 'OFF'}."
    )


async def aichat_command(update, context):
    await ai_toggle_command(update, context, "ai_chat_enabled", "aichat")


async def ainormal_command(update, context):
    await ai_toggle_command(update, context, "ai_normal_enabled", "ainormal")


async def aimention_command(update, context):
    await ai_toggle_command(update, context, "ai_mention_enabled", "aimention")


async def ai_status_command(update, context):
    if not await admin_required(update, context):
        return
    await reply_auto(context, update.effective_message, 
        "╔════════════════════════════╗\n"
        "       🤖 TEJAS AI SETTINGS\n"
        "╚════════════════════════════╝\n\n"
        f"🟢 Main AI: {'ON' if ai_is_enabled('ai_chat_enabled') else 'OFF'}\n"
        f"💬 Normal chat: {'ON' if ai_is_enabled('ai_normal_enabled') else 'OFF'}\n"
        f"📢 Mention reply: {'ON' if ai_is_enabled('ai_mention_enabled') else 'OFF'}\n\n"
        "/aichat on|off\n/ainormal on|off\n/aimention on|off"
    )




async def aimode_command(update, context):
    if not await admin_required(update, context):
        return
    allowed = {"friendly", "funny", "romantic", "attitude", "gaming"}
    if not context.args:
        current = get_setting("ai_personality_mode", "friendly")
        await reply_auto(
            context, update.effective_message,
            f"🤖 Current AI mode: {current}\nUse: /aimode friendly|funny|romantic|attitude|gaming"
        )
        return
    mode = context.args[0].lower()
    if mode not in allowed:
        await reply_auto(
            context, update.effective_message,
            "❌ Mode choose karein: friendly, funny, romantic, attitude, gaming"
        )
        return
    set_setting("ai_personality_mode", mode)
    await reply_auto(context, update.effective_message, f"✅ TEJAS AI personality mode: {mode.upper()}")
async def ai_chat_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    chat = update.effective_chat
    user = update.effective_user
    message_text = (msg.text or msg.caption or "").strip() if msg else ""

    if not msg or not message_text or not user or user.is_bot:
        return
    if is_admin(update) and chat.type == "private":
        if await owner_natural_instruction(update, context):
            return
    if await verify_password_message(update, context):
        return
    if context.user_data.pop("skip_ai_once", False):
        return
    if message_text.startswith("/"):
        return
    if user.id != ADMIN_ID and db.execute("SELECT 1 FROM join_requirements WHERE active=1 LIMIT 1").fetchone():
        if not await user_has_verified_join(update, context):
            await show_general_join_gate(update, context)
            return
    owner_private_chat = bool(is_admin(update) and chat.type == "private")
    # Owner ke personal DM mein AI hamesha reply karegi; member/group toggles is par apply nahi honge.
    if not ai_is_enabled("ai_chat_enabled") and not owner_private_chat:
        return
    if chat.type not in ("private", "group", "supergroup"):
        return

    # Mention mode is for messages mentioning the bot or replying to its message.
    bot_username = context.bot_data.get("bot_username")
    if bot_username is None:
        me = await context.bot.get_me()
        bot_username = me.username or ""
        context.bot_data["bot_username"] = bot_username

    mentioned = bool(
        bot_username
        and f"@{bot_username.lower()}" in message_text.lower()
    )
    if msg.reply_to_message and msg.reply_to_message.from_user:
        mentioned = mentioned or msg.reply_to_message.from_user.id == context.bot.id

    if not owner_private_chat:
        if mentioned:
            if not ai_is_enabled("ai_mention_enabled"):
                return
        elif not ai_is_enabled("ai_normal_enabled"):
            return

    # Avoid answering messages that only contain a bot mention.
    prompt = message_text
    if bot_username:
        prompt = re.sub(rf"@{re.escape(bot_username)}\b", "", prompt, flags=re.IGNORECASE).strip()
    if not prompt and msg.reply_to_message:
        prompt = (msg.reply_to_message.text or msg.reply_to_message.caption or "").strip()
    if not prompt:
        prompt = "Hello!"

    try:
        await context.bot.send_chat_action(chat_id=chat.id, action="typing")
        is_owner = user.id == ADMIN_ID
        answer = await asyncio.to_thread(
            request_ai_answer, prompt, display_name(user), is_owner
        )
        await reply_auto(context, msg, format_ai_reply(answer, is_owner=is_owner))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="ignore")[:500]
        logger.error("Groq AI API HTTP error %s: %s", exc.code, detail)
        await reply_auto(context, msg, "😕 AI service abhi response nahi de pa rahi. Thodi der baad try karo.")
    except Exception:
        logger.exception("TEJAS AI reply failed")
        if not os.getenv("GROQ_API_KEY"):
            await reply_auto(context, msg, "⚠️ Owner ko Railway Variables mein GROQ_API_KEY set karni hogi.")
        else:
            await reply_auto(context, msg, "😕 AI se reply lene mein problem aayi. Thodi der baad try karo.")


# =========================================================
# RECEIVE FILES
# =========================================================
async def receive_file(update: Update, context: ContextTypes.DEFAULT_TYPE):
    # File links are created only when the owner sends a file in the bot's private DM.
    if not update.effective_user or update.effective_user.id != ADMIN_ID:
        return
    if not update.effective_chat or update.effective_chat.type != "private":
        return

    msg = update.effective_message
    if not msg:
        return
    if msg.document:
        file_id, file_type = msg.document.file_id, "document"
    elif msg.video:
        file_id, file_type = msg.video.file_id, "video"
    elif msg.audio:
        file_id, file_type = msg.audio.file_id, "audio"
    elif msg.photo:
        file_id, file_type = msg.photo[-1].file_id, "photo"
    else:
        return

    code = uuid.uuid4().hex[:10]
    custom_text=context.user_data.pop("next_file_custom_text", "")
    db.execute(
        "INSERT INTO files(code, file_id, file_type, caption, custom_text) VALUES (?, ?, ?, ?, ?)",
        (code, file_id, file_type, msg.caption or "", custom_text),
    )
    db.commit()
    bot_username = (await context.bot.get_me()).username
    link = f"https://t.me/{bot_username}?start={code}"
    await reply_auto(
        context, msg,
        "╔══════════════════════╗\n"
        "       ✅ FILE SAVED\n"
        "╚══════════════════════╝\n\n"
        f"🔗 FILE LINK:\n{link}\n\n🆔 FILE CODE: {code}\n\n💎 BY TEJAS BOT"
    )


async def website_link_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    # Website conversion is available only in the owner's private bot DM.
    if not update.effective_user or update.effective_user.id != ADMIN_ID:
        return
    if not update.effective_chat or update.effective_chat.type != "private":
        return
    msg = update.effective_message
    if not msg or not msg.text or msg.text.startswith("/"):
        return

    candidate = msg.text.strip()
    try:
        parsed = urlsplit(candidate)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            return
    except Exception:
        return

    code = uuid.uuid4().hex[:10]
    db.execute(
        "INSERT INTO website_links(code, url, created_at) VALUES (?, ?, ?)",
        (code, candidate, datetime.now(IST).isoformat()),
    )
    db.commit()
    bot_username = (await context.bot.get_me()).username
    deep_link = f"https://t.me/{bot_username}?start=web_{code}"
    context.user_data["skip_ai_once"] = True
    await reply_auto(
        context, msg,
        "╔════════════════════════════╗\n"
        "       🌐 WEBSITE LINK READY\n"
        "╚════════════════════════════╝\n\n"
        f"🔗 TELEGRAM DEEP LINK:\n{deep_link}\n\n"
        "Koi bhi is Telegram link ko open karega to pehle TEJAS BOT khulega, "
        "phir original website link milega.\n\n💎 BY TEJAS BOT"
    )
# GROUP INACTIVITY AI CHECK-IN
# =========================================================
def get_activity_settings(chat_id):
    db.execute(
        "INSERT OR IGNORE INTO group_activity_settings(chat_id) VALUES (?)", (chat_id,)
    )
    db.commit()
    return db.execute(
        "SELECT enabled, inactivity_minutes, last_activity FROM group_activity_settings WHERE chat_id=?",
        (chat_id,),
    ).fetchone()


def set_activity_settings(chat_id, enabled=None, minutes=None):
    get_activity_settings(chat_id)
    if enabled is not None:
        db.execute("UPDATE group_activity_settings SET enabled=? WHERE chat_id=?", (int(enabled), chat_id))
    if minutes is not None:
        db.execute("UPDATE group_activity_settings SET inactivity_minutes=? WHERE chat_id=?", (int(minutes), chat_id))
    db.commit()


def reset_group_activity_timer(context, chat_id):
    enabled, minutes, _ = get_activity_settings(chat_id)
    job_name = f"group_inactivity_{chat_id}"
    for old_job in context.job_queue.get_jobs_by_name(job_name):
        old_job.schedule_removal()
    if not enabled:
        return
    context.job_queue.run_once(
        inactivity_checkin,
        when=max(60, int(minutes) * 60),
        data={"chat_id": chat_id},
        name=job_name,
    )


async def inactivity_checkin(context: ContextTypes.DEFAULT_TYPE):
    chat_id = context.job.data["chat_id"]
    enabled, minutes, _ = get_activity_settings(chat_id)
    if not enabled:
        return

    fallback_messages = [
        "👀 Arey bhai log! Kahan gayab ho gaye sab? Group mein itni shanti kyun hai? Chalo koi mazedaar baat karo! 😂❤️",
        "😴 Dosto, sab busy ho gaye kya? Itni khamoshi! Chalo thodi masti aur baatein ho jaayein. 😄",
        "🤔 Kya haal hai sabka? Kaafi der se koi awaaz nahi aa rahi. Sab badhiya? Ek hello toh banta hai! ❤️",
    ]
    try:
        answer = await asyncio.to_thread(
            request_ai_answer,
            "Group mein kaafi der se koi message nahi aaya. Members ko friendly, funny aur caring Hinglish mein 1-2 lines ka natural check-in bhejo. Pucho sab kahan hain aur baat shuru karne ko kaho. Har baar wording alag rakho. Sirf message do.",
            "Group Members",
        )
        text = "👀 𝗧𝗘𝗝𝗔𝗦 𝗔𝗜 — 𝗚𝗥𝗢𝗨𝗣 𝗖𝗛𝗘𝗖𝗞-𝗜𝗡\n\n" + (answer or "").strip()[:700]
        if not answer:
            raise ValueError("Empty AI check-in")
    except Exception:
        logger.exception("AI group inactivity check-in failed for %s", chat_id)
        text = random.choice(fallback_messages)

    try:
        await send_group_message(context, chat_id, text)
    except Exception:
        logger.exception("Could not send inactivity check-in to %s", chat_id)
        return

    # If the group stays silent, check again only after the configured interval.
    reset_group_activity_timer(context, chat_id)


async def activity_command(update, context):
    if not await admin_required(update, context):
        return
    chat = update.effective_chat
    if not chat or chat.type not in ("group", "supergroup"):
        await reply_auto(context, update.effective_message, "Is command ko group mein use karein.")
        return
    if not context.args or context.args[0].lower() not in ("on", "off"):
        await reply_auto(context, update.effective_message,
            "Usage: /activity on ya /activity off\nTimer set karne ke liye: /activitytime 30\nStatus: /activitystatus")
        return
    enabled = context.args[0].lower() == "on"
    set_activity_settings(chat.id, enabled=enabled)
    if enabled:
        reset_group_activity_timer(context, chat.id)
        status = "ON ✅"
    else:
        for job in context.job_queue.get_jobs_by_name(f"group_inactivity_{chat.id}"):
            job.schedule_removal()
        status = "OFF 🛑"
    _, minutes, _ = get_activity_settings(chat.id)
    await reply_auto(context, update.effective_message,
        f"🤖 AI Group Activity {status}\n⏰ Silence limit: {minutes} minutes\n\nAb group itni der inactive rahega toh TEJAS AI check-in karegi.")


async def activitytime_command(update, context):
    if not await admin_required(update, context):
        return
    chat = update.effective_chat
    if not chat or chat.type not in ("group", "supergroup"):
        await reply_auto(context, update.effective_message, "Is command ko group mein use karein.")
        return
    try:
        minutes = int(context.args[0]) if context.args else 0
    except ValueError:
        minutes = 0
    if not 1 <= minutes <= 1440:
        await reply_auto(context, update.effective_message,
            "Usage: /activitytime 30\n1 se 1440 minutes tak set kar sakte hain.")
        return
    set_activity_settings(chat.id, minutes=minutes)
    enabled, _, _ = get_activity_settings(chat.id)
    if enabled:
        reset_group_activity_timer(context, chat.id)
    await reply_auto(context, update.effective_message,
        f"✅ AI inactivity timer {minutes} minutes set ho gaya.\n" +
        ("System ab ON hai." if enabled else "Ab /activity on karke system chalu karein."))


async def activitystatus_command(update, context):
    if not await admin_required(update, context):
        return
    chat = update.effective_chat
    if not chat or chat.type not in ("group", "supergroup"):
        await reply_auto(context, update.effective_message, "Is command ko group mein use karein.")
        return
    enabled, minutes, _ = get_activity_settings(chat.id)
    await reply_auto(context, update.effective_message,
        f"🤖 AI Group Activity: {'ON ✅' if enabled else 'OFF 🛑'}\n⏰ Silence limit: {minutes} minutes\n\nCommands: /activity on | /activity off | /activitytime 30")


# =========================================================
# GROUP MEMBER JOIN + FIRST MESSAGE + AUTO DELETE
# =========================================================
async def group_activity(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    chat = update.effective_chat
    if not msg or not chat or chat.type not in ("group", "supergroup"):
        return

    ensure_chat_settings(chat.id)
    auto, delete_seconds, welcome_seconds, first_seconds = get_chat_settings(chat.id)

    # Every human message resets the inactivity countdown for this group.
    if msg.from_user and not msg.from_user.is_bot:
        enabled, _, _ = get_activity_settings(chat.id)
        if enabled:
            reset_group_activity_timer(context, chat.id)

    # Every incoming group message is eligible: text, commands, media and service messages.
    if auto and delete_seconds > 0:
        asyncio.create_task(delete_later(context.bot, chat.id, msg.message_id, delete_seconds))

    # New member joined: retain the existing premium welcome behavior.
    if msg.new_chat_members:
        for member in msg.new_chat_members:
            if member.is_bot:
                continue
            welcome = await send_group_message(
                context,
                chat_id=chat.id,
                text=welcome_text(member, chat.title or "TEJAS FF CHAT GROUP"),
                reply_markup=SOCIAL_BUTTONS,
            )
            if welcome_seconds > 0:
                asyncio.create_task(
                    delete_later(context.bot, chat.id, welcome.message_id, welcome_seconds)
                )
        return

    # Keep the existing first-message greeting; commands do not count as first messages.
    if msg.from_user and not msg.from_user.is_bot:
        if msg.text and msg.text.startswith("/"):
            return

        user = msg.from_user
        already_seen = db.execute(
            "SELECT 1 FROM first_message_users WHERE chat_id=? AND user_id=?",
            (chat.id, user.id),
        ).fetchone()

        if not already_seen:
            db.execute(
                "INSERT OR IGNORE INTO first_message_users(chat_id, user_id) VALUES (?, ?)",
                (chat.id, user.id),
            )
            db.commit()
            reply = await send_group_message(
                context,
                chat_id=chat.id,
                text=first_message_text(user),
                reply_markup=SOCIAL_BUTTONS,
            )
            if first_seconds > 0:
                asyncio.create_task(
                    delete_later(context.bot, chat.id, reply.message_id, first_seconds)
                )



# =========================================================
# ADMIN PANEL / CALLBACKS
# =========================================================
def dashboard_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📁 Manage Files", callback_data="files"),
         InlineKeyboardButton("📊 Statistics", callback_data="stats")],
        [InlineKeyboardButton("🌞🌙 Morning / Night", callback_data="greetings")],
        [InlineKeyboardButton("⚙️ Group Settings Help", callback_data="settings_help")],
        [InlineKeyboardButton("🔍 Search Files", callback_data="search")],
        [InlineKeyboardButton("🔄 Refresh", callback_data="home")],
    ])


def dashboard_text():
    files_count = db.execute("SELECT COUNT(*) FROM files").fetchone()[0]
    users_count = db.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    chats_count = db.execute("SELECT COUNT(*) FROM morning_chats").fetchone()[0]
    return (
        "╔══════════════════════════╗\n"
        "       👑 TEJAS FILE BOT\n"
        "        PREMIUM PANEL\n"
        "╚══════════════════════════╝\n\n"
        "📊 DASHBOARD OVERVIEW\n\n"
        f"📁 Total Files: {files_count}\n"
        f"👥 Total Users: {users_count}\n"
        f"🌞🌙 Greeting Chats: {chats_count}\n\n"
        "🟢 Bot Status: ONLINE\n👑 OWNER: TEJAS\n\nSelect an option:"
    )


async def admin_panel(update, context):
    if not await admin_required(update, context): return
    await reply_auto(context, update.effective_message, dashboard_text(), reply_markup=dashboard_keyboard())


async def buttons(update, context):
    query = update.callback_query
    if query.from_user.id != ADMIN_ID:
        await query.answer(premium_text("⛔ ACCESS DENIED!"), show_alert=True)
        return
    await query.answer()
    data = query.data

    if data == "verifyjoin":
        if await user_has_verified_join(Update(update.update_id, callback_query=query), context):
            await query.answer("Verification successful!")
            await query.message.reply_text("✅ Verification complete! Ab aap bot ke protected features use kar sakte hain. /start bhejein.")
        else:
            await query.answer("Required Telegram channel join karke phir Verify karein.",show_alert=True)
        return

    if data.startswith("verifyfile_"):
        code=data[len("verifyfile_"):]
        if await user_has_verified_join(Update(update.update_id, callback_query=query), context):
            row=db.execute("SELECT file_id,file_type,caption,custom_text,password_hash,expires_at FROM files WHERE code=?",(code,)).fetchone()
            if not row:
                await query.answer("File nahi mili ya expire ho gayi.",show_alert=True); return
            file_id,file_type,caption,custom_text,pwd,expires=row
            if expires and datetime.fromisoformat(expires)<=datetime.now(IST):
                db.execute("DELETE FROM files WHERE code=?",(code,)); db.commit()
                await query.answer("File expire ho chuki hai.",show_alert=True); return
            if pwd:
                context.user_data["pending_file_password"]=code
                await query.message.reply_text("🔐 Join verify ho gaya. Ab file password bhejein:")
            else:
                await deliver_file(context,query.message.chat_id,file_id,file_type,caption,custom_text)
            await query.answer("Verification successful!")
        else:
            await query.answer("Abhi required Telegram channel join nahi hua. Join karke phir Verify karein.",show_alert=True)
        return

    if data == "home":
        await query.edit_message_text(premium_text(dashboard_text()), reply_markup=dashboard_keyboard())

    elif data == "greetings":
        await query.edit_message_text(
            premium_text("🌞🌙 DAILY GREETING SETTINGS\n\n"
            f"🌞 Morning: {get_setting('morning_time', '07:00')} IST ({'ON' if get_setting('morning_enabled','1') == '1' else 'OFF'})\n"
            f"🌙 Night: {get_setting('night_time', '23:00')} IST ({'ON' if get_setting('night_enabled','1') == '1' else 'OFF'})\n\n"
            "/addmorning — current group add\n/addchannel @username — channel add\n"
            "/morninglist — list\n/removemorning CHAT_ID — remove\n"
            "/setmorning HH:MM — time change\n/setnight HH:MM — time change\n"
            "/morningon /morningoff\n/nighton /nightoff"),
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Back", callback_data="home")]])
        )

    elif data == "settings_help":
        await query.edit_message_text(
            premium_text("⚙️ GROUP AUTO DELETE & WELCOME\n\n"
            "/autodelete MINUTES|off|status\n/setdelete SECONDS\n"
            "/setwelcome SECONDS\n/setfirst SECONDS\n/settings\n\n"
            "🤖 AI GROUP INACTIVITY CHECK-IN (Owner only)\n"
            "/activity on|off — system chalu/band\n"
            "/activitytime MINUTES — silence timer set karein\n"
            "/activitystatus — current status dekhein\n\n"
            "🤖 AI CONTROLS (Owner only)\n"
            "/aichat on|off\n/ainormal on|off\n/aimention on|off\n/aistatus\n/aimode friendly|funny|romantic|attitude|gaming\n\n"
            "Note: Bot ko group admin banayein aur Delete Messages permission dein."),
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Back", callback_data="home")]])
        )

    elif data == "stats":
        f = db.execute("SELECT COUNT(*) FROM files").fetchone()[0]
        u = db.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        c = db.execute("SELECT COUNT(*) FROM morning_chats").fetchone()[0]
        await query.edit_message_text(
            premium_text(f"📊 BOT STATISTICS\n\n📁 Files: {f}\n👥 Users: {u}\n🌞🌙 Greeting Chats: {c}"),
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Back", callback_data="home")]])
        )

    elif data == "files":
        rows = db.execute("SELECT code, caption FROM files ORDER BY rowid DESC LIMIT 20").fetchall()
        keys = []
        for code, caption in rows:
            label = (caption or "Unnamed File").replace("\n", " ")[:25]
            keys.append([InlineKeyboardButton(f"🗑️ {label}", callback_data=f"delete_{code}")])
        keys.append([InlineKeyboardButton("⬅️ Back", callback_data="home")])
        await query.edit_message_text(
            premium_text(f"📂 FILE MANAGEMENT\nShowing {len(rows)} latest files.\nSelect to delete:"),
            reply_markup=InlineKeyboardMarkup(keys)
        )

    elif data.startswith("delete_"):
        code = data[len("delete_"):]
        db.execute("DELETE FROM files WHERE code=?", (code,))
        db.commit()
        await query.edit_message_text(
            premium_text("✅ File deleted."),
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("⬅️ Back to Files", callback_data="files")],
                [InlineKeyboardButton("🏠 Dashboard", callback_data="home")]
            ])
        )

    elif data == "search":
        context.user_data["search_mode"] = True
        await reply_auto(context, query.message, "🔍 File ka code ya caption bhejo.")


async def search_text(update, context):
    if not context.user_data.get("search_mode") or not is_admin(update):
        return
    context.user_data["search_mode"] = False
    context.user_data["skip_ai_once"] = True
    keyword = update.effective_message.text.strip()
    rows = db.execute(
        "SELECT code, caption FROM files WHERE code LIKE ? OR caption LIKE ? LIMIT 10",
        (f"%{keyword}%", f"%{keyword}%"),
    ).fetchall()
    if not rows:
        await reply_auto(context, update.effective_message, "❌ Koi file nahi mili.")
        return
    keys = [
        [InlineKeyboardButton(f"🗑️ {(caption or 'File')[:20]}", callback_data=f"delete_{code}")]
        for code, caption in rows
    ]
    await reply_auto(context, update.effective_message, "🔍 SEARCH RESULTS:", reply_markup=InlineKeyboardMarkup(keys))


async def error_handler(update, context):
    logger.exception("Unhandled error: %s", context.error)


# =========================================================
# MAIN
# =========================================================
def main():
    if not TOKEN:
        raise RuntimeError("BOT_TOKEN environment variable missing!")

    app = ApplicationBuilder().token(TOKEN).build()
    if app.job_queue is None:
        raise RuntimeError('JobQueue missing. requirements.txt mein python-telegram-bot[job-queue] install karein.')

    schedule_daily_jobs(app)
    if app.job_queue:
        app.job_queue.run_repeating(care_tick, interval=300, first=60, name="tejas-care-tick")
        app.job_queue.run_repeating(cleanup_expired_files, interval=60, first=30, name="tejas-expiry-cleanup")

    # Commands
    commands = [
        ("start", start), ("help", help_command), ("id", myid), ("admin", admin_panel),
        ("addmorning", addmorning), ("addchannel", addchannel),
        ("morninglist", morninglist), ("removemorning", removemorning),
        ("setmorning", setmorning), ("setnight", setnight),
        ("morningon", morningon), ("morningoff", morningoff),
        ("nighton", nighton), ("nightoff", nightoff),
        ("autodelete", autodelete), ("setdelete", setdelete),
        ("setwelcome", setwelcome), ("setfirst", setfirst),
        ("settings", settings_command),
        ("aichat", aichat_command), ("ainormal", ainormal_command),
        ("aimention", aimention_command), ("aistatus", ai_status_command),
        ("aimode", aimode_command),
        ("activity", activity_command), ("activitytime", activitytime_command),
        ("activitystatus", activitystatus_command),
        ("joinadd", joinadd), ("joinlinkadd", joinlinkadd), ("joinremove", joinremove), ("joinlist", joinlist),
        ("setfilepassword", setfilepassword), ("removefilepassword", removefilepassword),
        ("setfileexpiry", setfileexpiry), ("filetext", filetext_command),
        ("setannouncechat", setannouncechat),
        ("remember", remember_command), ("knowledge", knowledge_command), ("care", care_command), ("carechat", carechat_command),
    ]
    for command, callback in commands:
        app.add_handler(CommandHandler(command, callback))

    app.add_handler(CallbackQueryHandler(buttons))

    # Group activity runs before file receiver; file receiver is in handler group 1.
    app.add_handler(MessageHandler(filters.ALL, group_activity), group=-1)
    app.add_handler(
        MessageHandler(filters.Document.ALL | filters.VIDEO | filters.AUDIO | filters.PHOTO, receive_file),
        group=1,
    )
    app.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, website_link_handler),
        group=1,
    )
    app.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, search_text),
        group=2,
    )
    # AI handler runs after file-search handler; it ignores search-mode messages.
    app.add_handler(
        MessageHandler((filters.TEXT | filters.CAPTION) & ~filters.COMMAND, ai_chat_message),
        group=3,
    )
    app.add_error_handler(error_handler)

    logger.info("TEJAS FILE BOT running | Morning %s | Night %s IST",
                get_setting("morning_time", "07:00"), get_setting("night_time", "23:00"))
    app.run_polling()


if __name__ == "__main__":
    main()
