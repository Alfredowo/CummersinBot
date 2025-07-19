from telegram import Update
from telegram.ext import ApplicationBuilder, MessageHandler, filters, ContextTypes, CommandHandler
from openai import OpenAI
import os

# Variables de entorno
TELEGRAM_TOKEN = os.getenv('TELEGRAM_TOKEN')
OPENAI_API_KEY = os.getenv('OPENAI_API_KEY')

# Cliente OpenAI actualizado
client = OpenAI(api_key=OPENAI_API_KEY)

# Diccionario para almacenar mensajes por chat
chat_messages = {}

# Almacena mensajes del grupo
async def store_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    text = update.message.text

    if chat_id not in chat_messages:
        chat_messages[chat_id] = []

    chat_messages[chat_id].append(text)

# Comando /resumen para generar resumen con OpenAI
async def summarize(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    messages = chat_messages.get(chat_id, [])
    
    if not messages:
        await update.message.reply_text("No hay mensajes que resumir.")
        return

    text = "\n".join(messages[-50:])
    prompt = f"Resume esta conversación grupal:\n{text}"

    try:
        response = client.chat.completions.create(
            model="gpt-4",
            messages=[{"role": "user", "content": prompt}],
            max_tokens=200
        )
        resumen = response.choices[0].message.content.strip()
        await update.message.reply_text(resumen)
    except Exception as e:
        print("Error al generar resumen:", e)
        await update.message.reply_text("Ocurrió un error al generar el resumen.")

# Función principal del bot
def main():
    app = ApplicationBuilder().token(TELEGRAM_TOKEN).build()
    app.add_handler(MessageHandler(filters.TEXT & (~filters.COMMAND), store_message))
    app.add_handler(CommandHandler("resumen", summarize))
    print("Bot corriendo...")
    app.run_polling()

if __name__ == "__main__":
    main()
