import os
import sqlite3
import uuid
import asyncio
import logging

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

db.commit()


def is_admin(update):
    return update.effective_user.id == ADMIN_ID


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
            InlineKeyboardButton("🔄 Refresh", callback_data="home")
        ]
    ])


async def admin_panel(update, context):
    if not is_admin(update):
        await update.message.reply_text("⛔ Access Denied!")
        return

    total_files = db.execute(
        "SELECT COUNT(*) FROM files"
    ).fetchone()[0]

    total_users = db.execute(
        "SELECT COUNT(*) FROM users"
    ).fetchone()[0]

    text = (
        "╔════════════════════╗\n"
        "       👑 TEJAS FILE BOT\n"
        "       PREMIUM CONTROL PANEL\n"
        "╚════════════════════╝\n\n"
        "📊 DASHBOARD OVERVIEW\n\n"
        f"📁 Total Files: {total_files}\n"
        f"👥 Total Users: {total_users}\n"
        "🟢 Bot Status: ONLINE\n\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "🔐 ACCESS: ADMIN ONLY\n"
        "👑 OWNER: TEJAS\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        "Select an option below:"
    )

    await update.message.reply_text(
        text,
        reply_markup=dashboard_keyboard()
    )


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):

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
            await update.message.reply_text("❌ File nahi mili.")

        return

    await update.message.reply_text(
        "❤️ Welcome to TEJAS FILE BOT!\n\n"
        "📁 Apni file lene ke liye file link open karein.\n"
        "👑 Admin: TEJAS"
    )


async def myid(update, context):
    await update.message.reply_text(
        f"Your Telegram ID: {update.effective_user.id}"
    )


async def buttons(update, context):

    query = update.callback_query
    await query.answer()

    if query.from_user.id != ADMIN_ID:
        await query.answer("⛔ Access Denied!", show_alert=True)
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
            "👑 TEJAS FILE BOT\n"
            "PREMIUM CONTROL PANEL\n\n"
            f"📁 Total Files: {total_files}\n"
            f"👥 Total Users: {total_users}\n"
            "🟢 Status: ONLINE\n\n"
            "Select an option:",
            reply_markup=dashboard_keyboard()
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
            "✅ File deleted successfully!",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("⬅️ Back", callback_data="files")],
                [InlineKeyboardButton("🏠 Dashboard", callback_data="home")]
            ])
        )

    elif data == "search":

        context.user_data["search_mode"] = True

        await query.message.reply_text(
            "🔍 FILE SEARCH\n\n"
            "Ab file ka code ya caption bhejo."
        )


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
        await update.message.reply_text("❌ Koi file nahi mili.")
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


async def receive_file(update, context):

    if not is_admin(update):
        await update.message.reply_text(
            "⛔ Only Admin can upload files."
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
        "✅ FILE SAVED SUCCESSFULLY!\n\n"
        f"🔗 FILE LINK:\n{link}\n\n"
        f"🆔 FILE CODE: {code}"
    )


async def main():

    if not TOKEN or not ADMIN_ID:
        raise RuntimeError("BOT_TOKEN or ADMIN_ID missing!")

    app = ApplicationBuilder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("id", myid))
    app.add_handler(CommandHandler("admin", admin_panel))

    app.add_handler(CallbackQueryHandler(buttons))

    app.add_handler(
        MessageHandler(
            filters.Document.ALL | filters.VIDEO | filters.AUDIO,
            receive_file
        )
    )

    app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            search_text
        )
    )

    print("TEJAS FILE BOT STARTED!")

    await app.initialize()
    await app.start()
    await app.updater.start_polling()
    await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(main())
