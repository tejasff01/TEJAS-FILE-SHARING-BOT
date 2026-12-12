import os
import sqlite3
import uuid
from telegram import Update
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters
)

TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))

db = sqlite3.connect("files.db", check_same_thread=False)
db.execute("""
CREATE TABLE IF NOT EXISTS files (
    code TEXT PRIMARY KEY,
    file_id TEXT,
    file_type TEXT,
    caption TEXT
)
""")
db.commit()


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if context.args:
        code = context.args[0]

        row = db.execute(
            "SELECT file_id, file_type, caption FROM files WHERE code=?",
            (code,)
        ).fetchone()

        if row:
            file_id, file_type, caption = row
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


async def myid(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        f"Your Telegram ID: {update.effective_user.id}"
    )


async def receive_file(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        await update.message.reply_text("⛔ Only Admin can upload files.")
        return

    msg = update.message

    if msg.document:
        file_id = msg.document.file_id
    elif msg.video:
        file_id = msg.video.file_id
    elif msg.audio:
        file_id = msg.audio.file_id
    else:
        await msg.reply_text("Document, Video ya Audio bhejo.")
        return

    code = uuid.uuid4().hex[:10]

    db.execute(
        "INSERT INTO files VALUES (?, ?, ?, ?)",
        (code, file_id, "document", msg.caption or "")
    )
    db.commit()

    bot_username = (await context.bot.get_me()).username
    link = f"https://t.me/{bot_username}?start={code}"

    await msg.reply_text(
        f"✅ File Saved Successfully!\n\n"
        f"🔗 Your File Link:\n{link}"
    )


async def main():
    app = ApplicationBuilder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("id", myid))
    app.add_handler(
        MessageHandler(
            filters.Document.ALL | filters.VIDEO | filters.AUDIO,
            receive_file
        )
    )

    print("TEJAS FILE BOT STARTED!")
    await app.initialize()
    await app.start()
    await app.updater.start_polling()
    await asyncio.Event().wait()


if __name__ == "__main__":
    import asyncio
    import logging
    logging.basicConfig(level=logging.INFO)
    asyncio.run(main())
