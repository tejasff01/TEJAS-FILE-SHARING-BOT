import os
import sqlite3
import uuid
import asyncio
import logging
import random

from datetime import time, date
from zoneinfo import ZoneInfo

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    filters
)

TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))

IST = ZoneInfo("Asia/Kolkata")

logging.basicConfig(level=logging.INFO)

db = sqlite3.connect("files.db", check_same_thread=False)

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


def is_admin(update):
    return (
        update.effective_user is not None
        and update.effective_user.id == ADMIN_ID
    )


def dashboard_keyboard():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("📁 Manage Files", callback_data="files"),
            InlineKeyboardButton("📊 Statistics", callback_data="stats")
        ],
        [
            InlineKeyboardButton("🔍 Search Files", callback_data="search"),
            InlineKeyboardButton("🗑️ Delete Files", callback_data="files")
        ],
        [
            InlineKeyboardButton("🌞 Morning System", callback_data="morning"),
        ],
        [
            InlineKeyboardButton("🔄 Refresh", callback_data="home")
        ]
    ])


# =====================================
# GOOD MORNING SHAYARI
# =====================================

MORNING_MESSAGES = [

    """
╔══════════════════════╗
   🌞 𝐆𝐎𝐎𝐃 𝐌𝐎𝐑𝐍𝐈𝐍𝐆 🌞
╚══════════════════════╝

🌹 Har Subah Ek Nayi Umeed
Lekar Aati Hai,

❤️ Muskurate Raho Kyunki
Zindagi Bahut Khoobsurat Hai.

✨ Aapka Aaj Ka Din
Khushiyon Se Bhara Rahe!

💖 𝐒𝐇𝐔𝐁𝐇 𝐏𝐑𝐀𝐁𝐇𝐀𝐓 💖

━━━━━━━━━━━━━━━━━━━━
       💎 𝐁𝐘 𝐓𝐄𝐉𝐀𝐒 𝐁𝐎𝐓
━━━━━━━━━━━━━━━━━━━━
""",

    """
╔══════════════════════╗
   ☀️ 𝐆𝐎𝐎𝐃 𝐌𝐎𝐑𝐍𝐈𝐍𝐆 ☀️
╚══════════════════════╝

🌸 Phoolon Ki Tarah
Mehakti Rahe Aapki Zindagi,

❤️ Har Din Aapke Chehre Par
Muskaan Rahe.

✨ Khush Raho, Muskurate Raho!

💖 𝐇𝐀𝐕𝐄 𝐀 𝐍𝐈𝐂𝐄 𝐃𝐀𝐘 💖

━━━━━━━━━━━━━━━━━━━━
       💎 𝐁𝐘 𝐓𝐄𝐉𝐀𝐒 𝐁𝐎𝐓
━━━━━━━━━━━━━━━━━━━━
""",

    """
╔══════════════════════╗
   🌻 𝐆𝐎𝐎𝐃 𝐌𝐎𝐑𝐍𝐈𝐍𝐆 🌻
╚══════════════════════╝

✨ Sapne Dekhna Kabhi Mat Chhodo,
Kyunki Sapne Hi Zindagi Ko
Khoobsurat Banate Hain.

❤️ Har Nayi Subah
Ek Nayi Shuruaat Hai.

🌹 Keep Smiling & Stay Happy!

━━━━━━━━━━━━━━━━━━━━
       💎 𝐁𝐘 𝐓𝐄𝐉𝐀𝐒 𝐁𝐎𝐓
━━━━━━━━━━━━━━━━━━━━
""",

    """
╔══════════════════════╗
   🌺 𝐆𝐎𝐎𝐃 𝐌𝐎𝐑𝐍𝐈𝐍𝐆 🌺
╚══════════════════════╝

❤️ Na Kisi Se Jalan,
Na Kisi Se Koi Shikayat.

😊 Bas Apni Zindagi Mein
Khush Raho Aur Sabko
Khush Rakho.

🌞 Aapka Din Shubh Ho!

━━━━━━━━━━━━━━━━━━━━
       💎 𝐁𝐘 𝐓𝐄𝐉𝐀𝐒 𝐁𝐎𝐓
━━━━━━━━━━━━━━━━━━━━
""",

    """
╔══════════════════════╗
   🌷 𝐆𝐎𝐎𝐃 𝐌𝐎𝐑𝐍𝐈𝐍𝐆 🌷
╚══════════════════════╝

🌹 Waqt Aur Kismat Par
Kabhi Ghamand Mat Karna,

✨ Subah Unki Bhi Hoti Hai
Jinhe Koi Yaad Nahi Karta.

❤️ Hamesha Khush Raho!

━━━━━━━━━━━━━━━━━━━━
       💎 𝐁𝐘 𝐓𝐄𝐉𝐀𝐒 𝐁𝐎𝐓
━━━━━━━━━━━━━━━━━━━━
"""

]


async def morning_message(context: ContextTypes.DEFAULT_TYPE):

    chats = db.execute(
        "SELECT chat_id FROM morning_chats"
    ).fetchall()

    if not chats:
        return

    today = date.today().isoformat()

    # Har din ek alag message
    index = date.today().toordinal() % len(MORNING_MESSAGES)

    message = MORNING_MESSAGES[index]

    for (chat_id,) in chats:

        try:

            await context.bot.send_message(
                chat_id=chat_id,
                text=message
            )

            logging.info(
                f"Good Morning sent to {chat_id}"
            )

        except Exception as e:

            logging.error(
                f"Morning message failed for {chat_id}: {e}"
            )


# =====================================
# MORNING ADMIN COMMANDS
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

    db.execute(
        "INSERT OR REPLACE INTO morning_chats VALUES (?, ?)",
        (chat.id, chat.type)
    )

    db.commit()

    await update.message.reply_text(
        "╔══════════════════════╗\n"
        "   🌞 𝐌𝐎𝐑𝐍𝐈𝐍𝐆 𝐒𝐘𝐒𝐓𝐄𝐌\n"
        "╚══════════════════════╝\n\n"
        "✅ Group Successfully Added!\n\n"
        "⏰ Daily Time: 07:00 AM\n"
        "🌹 Daily New Shayari\n"
        "✨ Premium Design\n\n"
        "💎 BY TEJAS BOT"
    )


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

    channel = context.args[0]

    try:

        chat = await context.bot.get_chat(channel)

        await context.bot.send_message(
            chat_id=chat.id,
            text="🌞 𝐓𝐄𝐉𝐀𝐒 𝐁𝐎𝐓 𝐌𝐎𝐑𝐍𝐈𝐍𝐆 𝐒𝐘𝐒𝐓𝐄𝐌\n\n"
                 "✅ Channel Successfully Connected!"
        )

        db.execute(
            "INSERT OR REPLACE INTO morning_chats VALUES (?, ?)",
            (chat.id, "channel")
        )

        db.commit()

        await update.message.reply_text(
            "✅ Channel Successfully Added!\n\n"
            "⏰ Daily Good Morning: 07:00 AM\n"
            "🌹 Daily New Shayari\n"
            "💎 BY TEJAS BOT"
        )

    except Exception as e:

        await update.message.reply_text(
            f"❌ Channel Add Failed!\n\nError: {e}\n\n"
            "Bot Ko Channel Mein Admin Banayein."
        )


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

    text = "🌞 𝐌𝐎𝐑𝐍𝐈𝐍𝐆 𝐂𝐇𝐀𝐓 𝐋𝐈𝐒𝐓\n\n"

    for chat_id, chat_type in rows:

        text += (
            f"📌 ID: {chat_id}\n"
            f"📂 Type: {chat_type}\n\n"
        )

    await update.message.reply_text(text)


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

        db.execute(
            "DELETE FROM morning_chats WHERE chat_id=?",
            (chat_id,)
        )

        db.commit()

        await update.message.reply_text(
            "✅ Morning System Removed Successfully!"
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
        "╔════════════════════╗\n"
        "       👑 𝐓𝐄𝐉𝐀𝐒 𝐅𝐈𝐋𝐄 𝐁𝐎𝐓\n"
        "       𝐏𝐑𝐄𝐌𝐈𝐔𝐌 𝐏𝐀𝐍𝐄𝐋\n"
        "╚════════════════════╝\n\n"
        "📊 DASHBOARD OVERVIEW\n\n"
        f"📁 Total Files: {total_files}\n"
        f"👥 Total Users: {total_users}\n"
        f"🌞 Morning Chats: {total_chats}\n"
        "🟢 Bot Status: ONLINE\n\n"
        "👑 OWNER: TEJAS\n\n"
        "Select An Option:"
    )

    await update.message.reply_text(
        text,
        reply_markup=dashboard_keyboard()
    )


# =====================================
# START COMMAND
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

        if row:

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

        else:

            await update.message.reply_text(
                "❌ File Nahi Mili."
            )

        return

    await update.message.reply_text(
        "╔══════════════════════╗\n"
        "      💎 𝐖𝐄𝐋𝐂𝐎𝐌𝐄 💎\n"
        "         𝐓𝐄𝐉𝐀𝐒\n"
        "       𝐅𝐈𝐋𝐄 𝐁𝐎𝐓\n"
        "╚══════════════════════╝\n\n"
        "❤️ Aapka Swagat Hai!\n\n"
        "📁 Apni File Paane Ke Liye\n"
        "Neeche Diye Gaye File Link Ko\n"
        "Open Karein. 📥\n\n"
        "⚡ Fast • Secure • Easy\n\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "👑 𝐀𝐃𝐌𝐈𝐍 : 𝐓𝐄𝐉𝐀𝐒\n"
        "💠 𝐏𝐎𝐖𝐄𝐑𝐄𝐃 𝐁𝐘 𝐓𝐄𝐉𝐀𝐒\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        "❤️ Thanks For Using Our Bot!"
    )


async def myid(update, context):

    await update.message.reply_text(
        f"Your Telegram ID: {update.effective_user.id}"
    )


# =====================================
# CALLBACK BUTTONS
# =====================================

async def buttons(update, context):

    query = update.callback_query

    await query.answer()

    if query.from_user.id != ADMIN_ID:

        await query.answer(
            "⛔ Access Denied!",
            show_alert=True
        )
        return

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
            "🟢 Status: ONLINE",
            reply_markup=dashboard_keyboard()
        )

    elif data == "morning":

        rows = db.execute(
            "SELECT chat_id, chat_type FROM morning_chats"
        ).fetchall()

        await query.edit_message_text(
            "🌞 MORNING SYSTEM\n\n"
            f"📢 Total Groups/Channels: {len(rows)}\n"
            "⏰ Daily Time: 07:00 AM\n\n"
            "Commands:\n"
            "/addmorning\n"
            "/addchannel @username\n"
            "/morninglist\n"
            "/removemorning CHAT_ID",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("⬅️ Back", callback_data="home")]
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
            f"📁 Total Files: {total_files}\n"
            f"👥 Total Users: {total_users}\n"
            "🟢 Bot Status: ONLINE\n\n"
            "👑 OWNER: TEJAS",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("⬅️ Back", callback_data="home")]
            ])
        )

    elif data == "files":

        rows = db.execute(
            "SELECT code, caption FROM files ORDER BY rowid DESC LIMIT 20"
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
            InlineKeyboardButton("⬅️ Back", callback_data="home")
        ])

        await query.edit_message_text(
            "📂 FILE MANAGEMENT\n\n"
            f"Showing {len(rows)} latest files.\n"
            "Select a file to delete:",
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
                [InlineKeyboardButton("⬅️ Back", callback_data="files")],
                [InlineKeyboardButton("🏠 Dashboard", callback_data="home")]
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
        "SELECT code, caption FROM files WHERE code LIKE ? OR caption LIKE ? LIMIT 10",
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

    bot_username = (await context.bot.get_me()).username

    link = f"https://t.me/{bot_username}?start={code}"

    await msg.reply_text(
        "╔══════════════════════╗\n"
        "    ✅ 𝐅𝐈𝐋𝐄 𝐒𝐀𝐕𝐄𝐃\n"
        "╚══════════════════════╝\n\n"
        f"🔗 FILE LINK:\n{link}\n\n"
        f"🆔 FILE CODE: {code}\n\n"
        "💎 BY TEJAS BOT"
    )


# =====================================
# MAIN FUNCTION
# =====================================

async def main():

    if not TOKEN or not ADMIN_ID:
        raise RuntimeError(
            "BOT_TOKEN or ADMIN_ID missing!"
        )

    app = (
        ApplicationBuilder()
        .token(TOKEN)
        .build()
    )

    # Daily 7 AM Scheduler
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

    # File Upload
    app.add_handler(
        MessageHandler(
            filters.Document.ALL | filters.VIDEO | filters.AUDIO,
            receive_file
        )
    )

    # Text Search
    app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            search_text
        )
    )

    print("TEJAS FILE BOT STARTED!")
    print("GOOD MORNING SYSTEM: 07:00 AM IST")

    await app.initialize()
    await app.start()
    await app.updater.start_polling()

    await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(main())
