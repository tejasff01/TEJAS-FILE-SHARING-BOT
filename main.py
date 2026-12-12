import os
import sqlite3
import uuid
import asyncio
import logging
import random

from datetime import datetime, time
from zoneinfo import ZoneInfo

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup
)

from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    filters
)


# =====================================
# BASIC SETTINGS
# =====================================

TOKEN = os.getenv("BOT_TOKEN")

ADMIN_ID = 8718343581

IST = ZoneInfo("Asia/Kolkata")

logging.basicConfig(
    level=logging.INFO
)

db = sqlite3.connect(
    "files.db",
    check_same_thread=False
)


# =====================================
# DATABASE
# =====================================

db.execute("""
CREATE TABLE IF NOT EXISTS files (
    code TEXT PRIMARY KEY,
    file_id TEXT,
    file_type TEXT,
    caption TEXT
)
""")

db.execute("""
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY
)
""")

db.execute("""
CREATE TABLE IF NOT EXISTS morning_chats (
    chat_id INTEGER PRIMARY KEY,
    chat_type TEXT
)
""")

db.commit()


# =====================================
# ADMIN CHECK
# =====================================

def is_admin(update):

    return (
        update.effective_user is not None
        and update.effective_user.id == ADMIN_ID
    )


# =====================================
# ADMIN KEYBOARD
# =====================================

def dashboard_keyboard():

    return InlineKeyboardMarkup([

        [
            InlineKeyboardButton(
                "📁 Manage Files",
                callback_data="files"
            ),

            InlineKeyboardButton(
                "📊 Statistics",
                callback_data="stats"
            )
        ],

        [
            InlineKeyboardButton(
                "🔍 Search Files",
                callback_data="search"
            )
        ],

        [
            InlineKeyboardButton(
                "🌞 Morning System",
                callback_data="morning"
            )
        ],

        [
            InlineKeyboardButton(
                "🔄 Refresh",
                callback_data="home"
            )
        ]

    ])


# =====================================
# GOOD MORNING SHAYARI
# =====================================

MORNING_MESSAGES = [

"""
╔══════════════════════╗
   🌞 GOOD MORNING 🌞
╚══════════════════════╝

🌹 Har Subah Ek Nayi Umeed
Lekar Aati Hai.

❤️ Muskurate Raho Kyunki
Zindagi Bahut Khoobsurat Hai.

✨ Aapka Din Khushiyon Se
Bhara Rahe!

💖 SHUBH PRABHAT 💖

━━━━━━━━━━━━━━━━━━━━
      💎 BY TEJAS BOT
━━━━━━━━━━━━━━━━━━━━
""",

"""
╔══════════════════════╗
   ☀️ GOOD MORNING ☀️
╚══════════════════════╝

🌸 Phoolon Ki Tarah
Mehakti Rahe Aapki Zindagi.

❤️ Har Din Aapke Chehre Par
Muskaan Rahe.

✨ Khush Raho, Muskurate Raho!

💖 HAVE A NICE DAY 💖

━━━━━━━━━━━━━━━━━━━━
      💎 BY TEJAS BOT
━━━━━━━━━━━━━━━━━━━━
""",

"""
╔══════════════════════╗
   🌻 GOOD MORNING 🌻
╚══════════════════════╝

✨ Sapne Dekhna Kabhi Mat Chhodo.

Kyunki Sapne Hi Zindagi Ko
Khoobsurat Banate Hain.

❤️ Har Nayi Subah
Ek Nayi Shuruaat Hai.

🌹 Keep Smiling!

━━━━━━━━━━━━━━━━━━━━
      💎 BY TEJAS BOT
━━━━━━━━━━━━━━━━━━━━
""",

"""
╔══════════════════════╗
   🌺 GOOD MORNING 🌺
╚══════════════════════╝

❤️ Na Kisi Se Jalan,
Na Kisi Se Koi Shikayat.

😊 Bas Apni Zindagi Mein
Khush Raho Aur Sabko Khush Rakho.

🌞 Aapka Din Shubh Ho!

━━━━━━━━━━━━━━━━━━━━
      💎 BY TEJAS BOT
━━━━━━━━━━━━━━━━━━━━
""",

"""
╔══════════════════════╗
   🌷 GOOD MORNING 🌷
╚══════════════════════╝

🌹 Waqt Aur Kismat Par
Kabhi Ghamand Mat Karna.

✨ Har Subah Ek Nayi
Umeed Lekar Aati Hai.

❤️ Hamesha Khush Raho!

━━━━━━━━━━━━━━━━━━━━
      💎 BY TEJAS BOT
━━━━━━━━━━━━━━━━━━━━
"""

]


# =====================================
# MORNING SCHEDULER
# =====================================

async def morning_message(context):

    chats = db.execute(
        "SELECT chat_id FROM morning_chats"
    ).fetchall()

    if not chats:
        logging.info("No morning chats registered.")
        return

    today = datetime.now(IST).date()

    index = today.toordinal() % len(MORNING_MESSAGES)

    message = MORNING_MESSAGES[index]

    for (chat_id,) in chats:

        try:

            await context.bot.send_message(
                chat_id=chat_id,
                text=message
            )

            logging.info(
                f"Morning message sent to {chat_id}"
            )

        except Exception as e:

            logging.error(
                f"Morning error {chat_id}: {e}"
            )


# =====================================
# ADD GROUP
# =====================================

async def addmorning(update, context):

    if not is_admin(update):

        await update.message.reply_text(
            "⛔ Only Admin Can Use This Command!"
        )
        return

    chat = update.effective_chat

    if chat.type not in ["group", "supergroup"]:

        await update.message.reply_text(
            "❌ Is Command Ko Group Mein Use Karein."
        )
        return

    try:

        await context.bot.send_message(
            chat_id=chat.id,
            text="🌞 TEJAS MORNING SYSTEM CONNECTED!"
        )

        db.execute(
            "INSERT OR REPLACE INTO morning_chats VALUES (?, ?)",
            (chat.id, chat.type)
        )

        db.commit()

        await update.message.reply_text(
            "✅ GROUP SUCCESSFULLY ADDED!\n\n"
            "🌞 Daily Good Morning\n"
            "⏰ Time: 07:00 AM\n"
            "🌹 Daily Shayari\n\n"
            "💎 BY TEJAS BOT"
        )

    except Exception as e:

        await update.message.reply_text(
            f"❌ Group Add Failed!\n{e}"
        )


# =====================================
# ADD CHANNEL
# =====================================

async def addchannel(update, context):

    if not is_admin(update):

        await update.message.reply_text(
            "⛔ Only Admin Can Use This Command!"
        )
        return

    if not context.args:

        await update.message.reply_text(
            "Usage:\n/addchannel @channelusername"
        )
        return

    try:

        chat = await context.bot.get_chat(
            context.args[0]
        )

        await context.bot.send_message(
            chat_id=chat.id,
            text="🌞 TEJAS MORNING SYSTEM CONNECTED!"
        )

        db.execute(
            "INSERT OR REPLACE INTO morning_chats VALUES (?, ?)",
            (chat.id, "channel")
        )

        db.commit()

        await update.message.reply_text(
            "✅ CHANNEL SUCCESSFULLY ADDED!\n\n"
            "🌞 Daily Good Morning\n"
            "⏰ Time: 07:00 AM\n"
            "🌹 Daily Shayari\n\n"
            "💎 BY TEJAS BOT"
        )

    except Exception as e:

        await update.message.reply_text(
            f"❌ Channel Add Failed!\n\n{e}\n\n"
            "Bot Ko Channel Mein Admin Banayein."
        )


# =====================================
# MORNING LIST
# =====================================

async def morninglist(update, context):

    if not is_admin(update):
        return

    rows = db.execute(
        "SELECT chat_id, chat_type FROM morning_chats"
    ).fetchall()

    if not rows:

        await update.message.reply_text(
            "❌ Abhi Koi Group Ya Channel Added Nahi Hai."
        )
        return

    text = "🌞 MORNING CHAT LIST\n\n"

    for chat_id, chat_type in rows:

        text += (
            f"📌 ID: {chat_id}\n"
            f"📂 Type: {chat_type}\n\n"
        )

    await update.message.reply_text(text)


# =====================================
# REMOVE GROUP / CHANNEL
# =====================================

async def removemorning(update, context):

    if not is_admin(update):
        return

    if not context.args:

        await update.message.reply_text(
            "Usage:\n/removemorning CHAT_ID"
        )
        return

    try:

        chat_id = int(context.args[0])

        cursor = db.execute(
            "DELETE FROM morning_chats WHERE chat_id=?",
            (chat_id,)
        )

        db.commit()

        if cursor.rowcount:

            await update.message.reply_text(
                "✅ Group/Channel Removed!"
            )

        else:

            await update.message.reply_text(
                "❌ Ye Chat List Mein Nahi Hai."
            )

    except ValueError:

        await update.message.reply_text(
            "❌ Invalid Chat ID!"
        )


# =====================================
# ADMIN PANEL
# =====================================

async def admin_panel(update, context):

    if not is_admin(update):

        await update.message.reply_text(
            "⛔ Access Denied!"
        )
        return

    total_files = db.execute(
        "SELECT COUNT(*) FROM files"
    ).fetchone()[0]

    total_users = db.execute(
        "SELECT COUNT(*) FROM users"
    ).fetchone()[0]

    total_chats = db.execute(
        "SELECT COUNT(*) FROM morning_chats"
    ).fetchone()[0]

    text = (
        "╔══════════════════════╗\n"
        "       👑 TEJAS FILE BOT\n"
        "       PREMIUM PANEL\n"
        "╚══════════════════════╝\n\n"
        "📊 DASHBOARD OVERVIEW\n\n"
        f"📁 Total Files: {total_files}\n"
        f"👥 Total Users: {total_users}\n"
        f"🌞 Morning Chats: {total_chats}\n\n"
        "🟢 Bot Status: ONLINE\n"
        "👑 OWNER: TEJAS\n\n"
        "Select An Option:"
    )

    await update.message.reply_text(
        text,
        reply_markup=dashboard_keyboard()
    )


# =====================================
# START
# =====================================

async def start(update, context):

    user_id = update.effective_user.id

    db.execute(
        "INSERT OR IGNORE INTO users VALUES (?)",
        (user_id,)
    )

    db.commit()

    if context.args:

        code = context.args[0]

        row = db.execute(
            "SELECT file_id, file_type, caption FROM files WHERE code=?",
            (code,)
        ).fetchone()

        if not row:

            await update.message.reply_text(
                "❌ File Nahi Mili."
            )
            return

        file_id, file_type, caption = row

        if file_type == "video":

            await context.bot.send_video(
                chat_id=update.effective_chat.id,
                video=file_id,
                caption=caption or "❤️ TEJAS FILE BOT"
            )

        elif file_type == "audio":

            await context.bot.send_audio(
                chat_id=update.effective_chat.id,
                audio=file_id,
                caption=caption or "❤️ TEJAS FILE BOT"
            )

        else:

            await context.bot.send_document(
                chat_id=update.effective_chat.id,
                document=file_id,
                caption=caption or "❤️ TEJAS FILE BOT"
            )

        return

    await update.message.reply_text(
        "╔══════════════════════╗\n"
        "       💎 WELCOME 💎\n"
        "          TEJAS\n"
        "        FILE BOT\n"
        "╚══════════════════════╝\n\n"
        "❤️ Aapka Swagat Hai!\n\n"
        "📁 Apni File Paane Ke Liye\n"
        "File Link Open Karein.\n\n"
        "⚡ Fast • Secure • Easy\n\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "👑 ADMIN : TEJAS\n"
        "💠 POWERED BY TEJAS\n"
        "━━━━━━━━━━━━━━━━━━━━"
    )


# =====================================
# MY ID
# =====================================

async def myid(update, context):

    await update.message.reply_text(
        f"Your Telegram ID: {update.effective_user.id}"
    )


# =====================================
# CALLBACK BUTTONS
# =====================================

async def buttons(update, context):

    query = update.callback_query

    if query.from_user.id != ADMIN_ID:

        await query.answer(
            "⛔ Access Denied!",
            show_alert=True
        )
        return

    await query.answer()

    data = query.data

    if data == "home":

        total_files = db.execute(
            "SELECT COUNT(*) FROM files"
        ).fetchone()[0]

        total_users = db.execute(
            "SELECT COUNT(*) FROM users"
        ).fetchone()[0]

        await query.edit_message_text(
            "👑 TEJAS FILE BOT\n\n"
            f"📁 Total Files: {total_files}\n"
            f"👥 Total Users: {total_users}\n"
            "🟢 STATUS: ONLINE",
            reply_markup=dashboard_keyboard()
        )

    elif data == "morning":

        rows = db.execute(
            "SELECT chat_id FROM morning_chats"
        ).fetchall()

        await query.edit_message_text(
            "🌞 MORNING SYSTEM\n\n"
            f"📢 Total Groups/Channels: {len(rows)}\n"
            "⏰ Daily Time: 07:00 AM\n\n"
            "Commands:\n\n"
            "/addmorning\n"
            "/addchannel @username\n"
            "/morninglist\n"
            "/removemorning CHAT_ID",
            reply_markup=InlineKeyboardMarkup([
                [
                    InlineKeyboardButton(
                        "⬅️ Back",
                        callback_data="home"
                    )
                ]
            ])
        )

    elif data == "stats":

        total_files = db.execute(
            "SELECT COUNT(*) FROM files"
        ).fetchone()[0]

        total_users = db.execute(
            "SELECT COUNT(*) FROM users"
        ).fetchone()[0]

        await query.edit_message_text(
            "📊 BOT STATISTICS\n\n"
            f"📁 Files: {total_files}\n"
            f"👥 Users: {total_users}\n\n"
            "👑 OWNER: TEJAS",
            reply_markup=InlineKeyboardMarkup([
                [
                    InlineKeyboardButton(
                        "⬅️ Back",
                        callback_data="home"
                    )
                ]
            ])
        )

    elif data == "files":

        rows = db.execute(
            "SELECT code, caption FROM files "
            "ORDER BY rowid DESC LIMIT 20"
        ).fetchall()

        keyboard = []

        for code, caption in rows:

            name = (caption or "Unnamed File")[:25]

            keyboard.append([
                InlineKeyboardButton(
                    f"🗑️ {name}",
                    callback_data=f"delete_{code}"
                )
            ])

        keyboard.append([
            InlineKeyboardButton(
                "⬅️ Back",
                callback_data="home"
            )
        ])

        await query.edit_message_text(
            f"📂 FILE MANAGEMENT\n\n"
            f"Total Showing: {len(rows)}\n"
            "Select File To Delete:",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )

    elif data.startswith("delete_"):

        code = data.replace("delete_", "", 1)

        db.execute(
            "DELETE FROM files WHERE code=?",
            (code,)
        )

        db.commit()

        await query.edit_message_text(
            "✅ File Deleted Successfully!",
            reply_markup=InlineKeyboardMarkup([
                [
                    InlineKeyboardButton(
                        "⬅️ Back",
                        callback_data="files"
                    )
                ],
                [
                    InlineKeyboardButton(
                        "🏠 Dashboard",
                        callback_data="home"
                    )
                ]
            ])
        )

    elif data == "search":

        context.user_data["search_mode"] = True

        await query.message.reply_text(
            "🔍 FILE SEARCH\n\n"
            "Ab File Ka Code Ya Caption Bhejo."
        )


# =====================================
# FILE SEARCH
# =====================================

async def search_text(update, context):

    if not context.user_data.get("search_mode"):
        return

    if not is_admin(update):
        return

    context.user_data["search_mode"] = False

    keyword = update.message.text.strip()

    rows = db.execute(
        """
        SELECT code, caption FROM files
        WHERE code LIKE ? OR caption LIKE ?
        LIMIT 10
        """,
        (f"%{keyword}%", f"%{keyword}%")
    ).fetchall()

    if not rows:

        await update.message.reply_text(
            "❌ Koi File Nahi Mili."
        )
        return

    keyboard = []

    for code, caption in rows:

        keyboard.append([
            InlineKeyboardButton(
                f"🗑️ {(caption or 'File')[:20]}",
                callback_data=f"delete_{code}"
            )
        ])

    await update.message.reply_text(
        "🔍 SEARCH RESULTS:",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


# =====================================
# RECEIVE FILES
# =====================================

async def receive_file(update, context):

    if not is_admin(update):

        await update.message.reply_text(
            "⛔ Only Admin Can Upload Files."
        )
        return

    msg = update.message

    if msg.document:

        file_id = msg.document.file_id
        file_type = "document"

    elif msg.video:

        file_id = msg.video.file_id
        file_type = "video"

    elif msg.audio:

        file_id = msg.audio.file_id
        file_type = "audio"

    else:
        return

    code = uuid.uuid4().hex[:10]

    db.execute(
        "INSERT INTO files VALUES (?, ?, ?, ?)",
        (code, file_id, file_type, msg.caption or "")
    )

    db.commit()

    bot_username = (
        await context.bot.get_me()
    ).username

    link = f"https://t.me/{bot_username}?start={code}"

    await msg.reply_text(
        "╔══════════════════════╗\n"
        "      ✅ FILE SAVED\n"
        "╚══════════════════════╝\n\n"
        f"🔗 FILE LINK:\n{link}\n\n"
        f"🆔 FILE CODE: {code}\n\n"
        "💎 BY TEJAS BOT"
    )


# =====================================
# MAIN FUNCTION
# =====================================

async def main():

    if not TOKEN:
        raise RuntimeError(
            "BOT_TOKEN missing!"
        )

    app = (
        ApplicationBuilder()
        .token(TOKEN)
        .build()
    )

    if app.job_queue is None:
        raise RuntimeError(
            "JobQueue missing! Install python-telegram-bot[job-queue]"
        )

    # Daily 7 AM IST
    app.job_queue.run_daily(
        morning_message,
        time=time(
            hour=7,
            minute=0,
            tzinfo=IST
        ),
        name="daily_good_morning"
    )

    # Commands
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("id", myid))
    app.add_handler(CommandHandler("admin", admin_panel))

    app.add_handler(CommandHandler("addmorning", addmorning))
    app.add_handler(CommandHandler("addchannel", addchannel))
    app.add_handler(CommandHandler("morninglist", morninglist))
    app.add_handler(CommandHandler("removemorning", removemorning))

    # Buttons
    app.add_handler(
        CallbackQueryHandler(buttons)
    )

    # Files
    app.add_handler(
        MessageHandler(
            filters.Document.ALL |
            filters.VIDEO |
            filters.AUDIO,
            receive_file
        )
    )

    # Search
    app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            search_text
        )
    )

    print("TEJAS FILE BOT STARTED!")
    print("ADMIN ID:", ADMIN_ID)
    print("GOOD MORNING: 07:00 AM IST")

    await app.initialize()
    await app.start()
    await app.updater.start_polling()

    await asyncio.Event().wait()


if __name__ == "__main__":

    asyncio.run(main())
