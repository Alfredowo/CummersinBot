from telegram import Update
from telegram.ext import ApplicationBuilder, MessageHandler, filters, ContextTypes, CommandHandler
import openai, os

TELEGRAM_TOKEN = os.getenv('TELEGRAM_TOKEN')
OPENAI_API_KEY = os.getenv('OPENAI_API_KEY')

openai.api_key = OPENAI_API_KEY
chat_messages = {}

async def store_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    msg = update.message.text
    chat_messages.setdefault(chat_id, []).append(msg)

async def summarize(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msgs = chat_messages.get(update.effective_chat.id, [])
    if not msgs:
        return await update.message.reply_text("No hay mensajes para resumir.")
    recent = "\n".join(msgs[-50:])
    prompt = f"Resumen de la conversación:\n{recent}"
    resp = openai.ChatCompletion.create(
        model="gpt-4", messages=[{"role":"user","content":prompt}], max_tokens=200
    )
    await update.message.reply_text(resp.choices[0].message.content.strip())

def main():
    app = ApplicationBuilder().token(TELEGRAM_TOKEN).build()
    app.add_handler(MessageHandler(filters.TEXT & (~filters.COMMAND), store_message))
    app.add_handler(CommandHandler("resumen", summarize))
    app.run_polling()

if __name__ == "__main__":
    main()
