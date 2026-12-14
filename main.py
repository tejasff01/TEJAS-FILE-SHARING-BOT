import os
import sqlite3
import uuid
import asyncio
import logging
import json
import re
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
    db.execute("""CREATE TABLE IF NOT EXISTS user_languages (
        user_id INTEGER PRIMARY KEY,
        language TEXT NOT NULL DEFAULT 'auto'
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
    defaults = {
        "morning_time": "07:00",
        "night_time": "23:00",
        "morning_enabled": "1",
        "night_enabled": "1",
        "ai_chat_enabled": "0",
        "ai_normal_enabled": "1",
        "ai_mention_enabled": "1",
        "ai_personality_mode": "friendly",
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


def get_user_language(user_id):
    row = db.execute(
        "SELECT language FROM user_languages WHERE user_id=?", (user_id,)
    ).fetchone()
    return row[0] if row else "auto"


def set_user_language(user_id, language):
    if language not in {"hindi", "english", "auto"}:
        raise ValueError("Unsupported language")
    db.execute(
        "INSERT OR REPLACE INTO user_languages(user_id, language) VALUES (?, ?)",
        (user_id, language),
    )
    db.commit()


def language_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🇮🇳 हिंदी", callback_data="lang_hindi")],
        [InlineKeyboardButton("🇬🇧 English", callback_data="lang_english")],
        [InlineKeyboardButton("🌐 Auto Detect", callback_data="lang_auto")],
    ])


async def language_command(update, context):
    user = update.effective_user
    if not user:
        return
    current = get_user_language(user.id)
    labels = {
        "hindi": "हिंदी",
        "english": "English",
        "auto": "Auto Detect",
    }
    await reply_auto(
        context,
        update.effective_message,
        "╔════════════════════════════╗\n"
        "       🌐 𝗟𝗔𝗡𝗚𝗨𝗔𝗚𝗘 𝗦𝗘𝗧𝗧𝗜𝗡𝗚𝗦\n"
        "╚════════════════════════════╝\n\n"
        f"अभी चुनी गई भाषा: {labels.get(current, 'Auto Detect')}\n"
        "अपनी पसंद की भाषा चुनें:",
        reply_markup=language_keyboard(),
    )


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
       🌞 GOOD MORNING 🌞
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
       ☀️ HAVE A NICE DAY ☀️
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
       🌻 NEW DAY • NEW HOPE 🌻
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
       🌺 GOOD MORNING 🌺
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
       🌷 GOOD MORNING 🌷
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
       🌙 GOOD NIGHT 🌙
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
       🌌 SWEET DREAMS 🌌
╚══════════════════════════╝

Chaand ki roshni aapko pyaara sa paigaam de,
Har khwab aapke chehre par muskaan de.
❤️ Saari pareshaniyan door ho jaayein,
Aapki raat khushiyon se bhar jaaye!

🌙 GOOD NIGHT 🌙
━━━━━━━━━━━━━━━━━━━━
       👑 BY TEJAS BOT
━━━━━━━━━━━━━━━━━━━━""",
"""╔══════════════════════════╗
       ⭐ GOOD NIGHT ⭐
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
    sent = await context.bot.send_message(chat_id=chat_id, text=text, **kwargs)
    await schedule_message_delete(context, sent)
    return sent


async def reply_auto(context, message, text, **kwargs):
    sent = await message.reply_text(text, **kwargs)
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
# SCHEDULED GOOD MORNING / GOOD NIGHT
# =========================================================
async def morning_message(context: ContextTypes.DEFAULT_TYPE):
    if get_setting("morning_enabled", "1") != "1":
        return
    chats = db.execute("SELECT chat_id FROM morning_chats").fetchall()
    if not chats:
        logger.info("No chats registered for daily greetings.")
        return
    day_index = datetime.now(IST).date().toordinal() % len(MORNING_MESSAGES)
    for (chat_id,) in chats:
        try:
            await send_group_message(context, chat_id=chat_id, text=MORNING_MESSAGES[day_index])
        except Exception:
            logger.exception("Morning message failed for chat %s", chat_id)


async def night_message(context: ContextTypes.DEFAULT_TYPE):
    if get_setting("night_enabled", "1") != "1":
        return
    chats = db.execute("SELECT chat_id FROM morning_chats").fetchall()
    if not chats:
        logger.info("No chats registered for daily greetings.")
        return
    day_index = datetime.now(IST).date().toordinal() % len(NIGHT_MESSAGES)
    for (chat_id,) in chats:
        try:
            await send_group_message(context, chat_id=chat_id, text=NIGHT_MESSAGES[day_index])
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
# /START + FILE DELIVERY + SOCIAL LINKS
# =========================================================
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    db.execute("INSERT OR IGNORE INTO users(user_id) VALUES (?)", (user.id,))
    db.commit()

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
            "SELECT file_id, file_type, caption FROM files WHERE code=?", (code,)
        ).fetchone()
        if not row:
            await reply_auto(context, update.effective_message, "❌ File nahi mili.")
            return
        file_id, file_type, caption = row
        caption = caption or "❤️ TEJAS FILE BOT"
        if file_type == "video":
            await context.bot.send_video(chat_id=update.effective_chat.id, video=file_id, caption=caption)
        elif file_type == "audio":
            await context.bot.send_audio(chat_id=update.effective_chat.id, audio=file_id, caption=caption)
        elif file_type == "photo":
            await context.bot.send_photo(chat_id=update.effective_chat.id, photo=file_id, caption=caption)
        else:
            await context.bot.send_document(chat_id=update.effective_chat.id, document=file_id, caption=caption)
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
        "📝 <b>𝐄𝐗𝐀𝐌𝐏𝐋𝐄𝐒</b>\n"
        "<code>/setmorning 07:30</code>  •  <code>/setnight 22:30</code>\n"
        "<code>/autodelete 5</code>  •  <code>/autodelete status</code>\n"
        "<code>/setwelcome 30</code>  •  <code>/setfirst 15</code>\n\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "💡 <i>Time seconds mein set karein. 0 = welcome/first reply auto-delete OFF.</i>\n"
        "🔐 <i>Admin commands sirf bot owner use kar sakta hai.</i>\n"
        "👑 <b>𝐏𝐎𝐖𝐄𝐑𝐄𝐃 𝐁𝐘 𝐓𝐄𝐉𝐀𝐒 𝐅𝐅 𝟎𝟏</b>"
    )
    await reply_auto(context, update.effective_message, help_text, parse_mode="HTML", disable_web_page_preview=True)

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


def format_ai_reply(answer):
    answer = (answer or "").strip()
    answer = answer[:3300]
    styled_answer = premium_bold_latin(answer)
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
def request_ai_answer(user_text, user_name, language="auto"):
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
                    "LANGUAGE RULE (MUST FOLLOW): The selected language setting is: "
                    f"{language}. If it is 'hindi', reply only in natural Hindi using Devanagari script. "
                    "If it is 'english', reply only in English. If it is 'auto', detect the language and script "
                    "of the user's latest message and reply in that same language/script: Hindi in Devanagari, "
                    "Roman Hindi/Hinglish in Roman Hindi/Hinglish, and English in English. "
                    "Do not add English phrases when the selected/detected language is Hindi, unless the user "
                    "specifically asks for English or the phrase is a proper name/technical term. "
                    "Do not announce the language rule. "
                    "Be conversational, helpful, respectful, and concise. Use light comedy and smart jokes when appropriate. "
                    "Never force jokes into serious or sensitive conversations. "
                    f"Current personality mode: {get_setting('ai_personality_mode', 'friendly')}. "
                    "Adapt your tone to this mode: friendly = warm friend; funny = playful comedy; "
                    "romantic = gentle romantic-themed poetry or sweet, respectful compliments, without relationship roleplay; "
                    "attitude = confident and witty but never abusive; gaming = enthusiastic gaming friend. "
                    "Do not add your own decorative box/header/footer; the bot adds that separately. "
                    "Do not claim to perform actions you cannot perform."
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

    if not msg or not msg.text or not user or user.is_bot:
        return
    if context.user_data.pop("skip_ai_once", False):
        return
    if msg.text.startswith("/") or not ai_is_enabled("ai_chat_enabled"):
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
        and f"@{bot_username.lower()}" in msg.text.lower()
    )
    if msg.reply_to_message and msg.reply_to_message.from_user:
        mentioned = mentioned or msg.reply_to_message.from_user.id == context.bot.id

    if mentioned:
        if not ai_is_enabled("ai_mention_enabled"):
            return
    elif not ai_is_enabled("ai_normal_enabled"):
        return

    # Avoid answering messages that only contain a bot mention.
    prompt = msg.text.strip()
    if bot_username:
        prompt = re.sub(rf"@{re.escape(bot_username)}\b", "", prompt, flags=re.IGNORECASE).strip()
    if not prompt and msg.reply_to_message:
        prompt = (msg.reply_to_message.text or msg.reply_to_message.caption or "").strip()
    if not prompt:
        prompt = "Hello!"

    try:
        await context.bot.send_chat_action(chat_id=chat.id, action="typing")
        answer = await asyncio.to_thread(
            request_ai_answer, prompt, display_name(user), get_user_language(user.id)
        )
        await reply_auto(context, msg, format_ai_reply(answer))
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
    db.execute(
        "INSERT INTO files(code, file_id, file_type, caption) VALUES (?, ?, ?, ?)",
        (code, file_id, file_type, msg.caption or ""),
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
# GROUP MEMBER JOIN + FIRST MESSAGE + AUTO DELETE
# =========================================================
async def group_activity(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    chat = update.effective_chat
    if not msg or not chat or chat.type not in ("group", "supergroup"):
        return

    ensure_chat_settings(chat.id)
    auto, delete_seconds, welcome_seconds, first_seconds = get_chat_settings(chat.id)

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
    data = query.data or ""

    # Language preferences are personal and available to every user.
    if data.startswith("lang_"):
        language = data[5:]
        if language not in {"hindi", "english", "auto"}:
            await query.answer("Invalid language option.", show_alert=True)
            return
        set_user_language(query.from_user.id, language)
        labels = {"hindi": "हिंदी", "english": "English", "auto": "Auto Detect"}
        await query.answer(f"Language set: {labels[language]}")
        try:
            await query.edit_message_text(
                "╔════════════════════════════╗\n"
                "       🌐 𝗟𝗔𝗡𝗚𝗨𝗔𝗚𝗘 𝗦𝗘𝗧𝗧𝗜𝗡𝗚𝗦\n"
                "╚════════════════════════════╝\n\n"
                f"✅ आपकी भाषा सेट हो गई: {labels[language]}",
            )
        except Exception:
            pass
        return

    if query.from_user.id != ADMIN_ID:
        await query.answer("⛔ Access Denied!", show_alert=True)
        return
    await query.answer()

    if data == "home":
        await query.edit_message_text(dashboard_text(), reply_markup=dashboard_keyboard())

    elif data == "greetings":
        await query.edit_message_text(
            "🌞🌙 DAILY GREETING SETTINGS\n\n"
            f"🌞 Morning: {get_setting('morning_time', '07:00')} IST ({'ON' if get_setting('morning_enabled','1') == '1' else 'OFF'})\n"
            f"🌙 Night: {get_setting('night_time', '23:00')} IST ({'ON' if get_setting('night_enabled','1') == '1' else 'OFF'})\n\n"
            "/addmorning — current group add\n/addchannel @username — channel add\n"
            "/morninglist — list\n/removemorning CHAT_ID — remove\n"
            "/setmorning HH:MM — time change\n/setnight HH:MM — time change\n"
            "/morningon /morningoff\n/nighton /nightoff",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Back", callback_data="home")]])
        )

    elif data == "settings_help":
        await query.edit_message_text(
            "⚙️ GROUP AUTO DELETE & WELCOME\n\n"
            "/autodelete MINUTES|off|status\n/setdelete SECONDS\n"
            "/setwelcome SECONDS\n/setfirst SECONDS\n/settings\n\n"
            "🤖 AI CONTROLS (Owner only)\n"
            "/aichat on|off\n/ainormal on|off\n/aimention on|off\n/aistatus\n/aimode friendly|funny|romantic|attitude|gaming\n\n"
            "Note: Bot ko group admin banayein aur Delete Messages permission dein.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Back", callback_data="home")]])
        )

    elif data == "stats":
        f = db.execute("SELECT COUNT(*) FROM files").fetchone()[0]
        u = db.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        c = db.execute("SELECT COUNT(*) FROM morning_chats").fetchone()[0]
        await query.edit_message_text(
            f"📊 BOT STATISTICS\n\n📁 Files: {f}\n👥 Users: {u}\n🌞🌙 Greeting Chats: {c}",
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
            f"📂 FILE MANAGEMENT\nShowing {len(rows)} latest files.\nSelect to delete:",
            reply_markup=InlineKeyboardMarkup(keys)
        )

    elif data.startswith("delete_"):
        code = data[len("delete_"):]
        db.execute("DELETE FROM files WHERE code=?", (code,))
        db.commit()
        await query.edit_message_text(
            "✅ File deleted.",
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

    # Commands
    commands = [
        ("start", start), ("help", help_command), ("id", myid), ("language", language_command),
        ("admin", admin_panel),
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
        MessageHandler(filters.TEXT & ~filters.COMMAND, ai_chat_message),
        group=3,
    )
    app.add_error_handler(error_handler)

    logger.info("TEJAS FILE BOT running | Morning %s | Night %s IST",
                get_setting("morning_time", "07:00"), get_setting("night_time", "23:00"))
    app.run_polling()


if __name__ == "__main__":
    main()
