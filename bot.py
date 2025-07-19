import os
import logging
from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, ContextTypes, filters
from openai import OpenAI

# Configurar logging para debug
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO
)

# Cargar claves
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")

# Validación temprana
if not TELEGRAM_TOKEN:
    raise ValueError("Falta TELEGRAM_TOKEN")
if not OPENAI_API_KEY:
    raise ValueError("Falta OPENAI_API_KEY")

# Inicializar cliente de OpenAI
client = OpenAI(api_key=OPENAI_API_KEY)

# Almacenar mensajes en memoria
chat_messages = {}

async def almacenar_mensaje(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.message and update.message.text:
        chat_id = update.effective_chat.id
        if chat_id not in chat_messages:
            chat_messages[chat_id] = []
        chat_messages[chat_id].append(update.message.text)
        logging.info(f"Mensaje almacenado en {chat_id}: {update.message.text}")

async def resumir(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    mensajes = chat_messages.get(chat_id, [])

    if not mensajes:
        await update.effective_chat.send_message("No hay mensajes que resumir.")
        return

    try:
        prompt = (
            "Resume los siguientes mensajes del grupo de Telegram de forma clara:\n\n"
            + "\n".join(mensajes[-30:])  # Últimos 30 mensajes
        )

        response = client.chat.completions.create(
            model="gpt-3.5-turbo",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.5,
            max_tokens=300,
        )

        resumen = response.choices[0].message.content.strip()
        await update.effective_chat.send_message(f"📝 Resumen:\n\n{resumen}")

    except Exception as e:
        logging.exception("Error al generar resumen")
        await update.effective_chat.send_message("Ocurrió un error al generar el resumen.")

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_chat.send_message("Hola! Soy tu bot de resúmenes 🤖. Usa /resumen para generar un resumen del chat.")

def main():
    app = ApplicationBuilder().token(TELEGRAM_TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("resumen", resumir))
    app.add_handler(CommandHandler("resume", resumir))  # Alias en inglés opcional
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, almacenar_mensaje))  # Captura solo texto, no comandos

    print("Bot corriendo...")
    app.run_polling()

if __name__ == "__main__":
    main()
