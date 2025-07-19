import os
import logging
from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, ContextTypes, filters
from openai import OpenAI

# Configurar logging para debug
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.WARNING
)

# Configurar logging específico para nuestro bot
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

# Cargar claves
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")

# Limpiar API key (remover = al inicio si existe)
if OPENAI_API_KEY and OPENAI_API_KEY.startswith("="):
    OPENAI_API_KEY = OPENAI_API_KEY[1:]
    logger.warning("Se removió un '=' extra al inicio de OPENAI_API_KEY")

# Validación temprana
if not TELEGRAM_TOKEN:
    raise ValueError("Falta TELEGRAM_TOKEN")
if not OPENAI_API_KEY:
    raise ValueError("Falta OPENAI_API_KEY")
if not OPENAI_API_KEY.startswith("sk-"):
    raise ValueError("OPENAI_API_KEY debe comenzar con 'sk-'")

logger.info(f"API Key configurada: {OPENAI_API_KEY[:12]}...{OPENAI_API_KEY[-4:]}")

# Inicializar cliente de OpenAI
client = OpenAI(api_key=OPENAI_API_KEY)

# Almacenar mensajes en memoria
chat_messages = {}

async def almacenar_mensaje(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.message and update.message.text:
        chat_id = update.effective_chat.id
        if chat_id not in chat_messages:
            chat_messages[chat_id] = []
        
        # Limitar a 50 mensajes máximo para evitar uso excesivo de memoria
        if len(chat_messages[chat_id]) >= 50:
            chat_messages[chat_id] = chat_messages[chat_id][-40:]  # Mantener últimos 40
            
        chat_messages[chat_id].append(update.message.text)
        logger.info(f"Mensaje almacenado en chat {chat_id}. Total mensajes: {len(chat_messages[chat_id])}")
        logger.debug(f"Mensaje: {update.message.text}")

async def resumir(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    mensajes = chat_messages.get(chat_id, [])

    logger.info(f"Solicitado resumen para chat {chat_id}. Mensajes disponibles: {len(mensajes)}")

    if not mensajes:
        await update.effective_chat.send_message(
            "No hay mensajes que resumir. 💡 *Tip:* El bot solo resume mensajes enviados después de que esté activo.\n\n"
            "Escribe algunos mensajes y luego usa /resumen nuevamente."
        )
        return

    try:
        prompt = (
            "Resume los siguientes mensajes del grupo de Telegram de forma clara y concisa:\n\n"
            + "\n".join(mensajes[-30:])  # Últimos 30 mensajes
        )

        logger.info(f"Enviando {len(mensajes[-30:])} mensajes a OpenAI para resumir")

        response = client.chat.completions.create(
            model="gpt-3.5-turbo",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.5,
            max_tokens=300,
        )

        resumen = response.choices[0].message.content.strip()
        await update.effective_chat.send_message(f"📝 *Resumen del chat:*\n\n{resumen}")
        logger.info("Resumen generado y enviado exitosamente")

    except Exception as e:
        logger.exception("Error al generar resumen")
        
        # Mensaje específico para errores de API
        if "401" in str(e) or "Unauthorized" in str(e):
            await update.effective_chat.send_message(
                "❌ Error de autenticación con OpenAI. "
                "La API key puede estar incorrecta o expirada."
            )
        elif "quota" in str(e).lower() or "limit" in str(e).lower():
            await update.effective_chat.send_message(
                "❌ Límite de uso de OpenAI alcanzado. "
                "Inténtalo de nuevo más tarde."
            )
        else:
            await update.effective_chat.send_message(
                "❌ Ocurrió un error al generar el resumen. "
                "Inténtalo de nuevo más tarde."
            )

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_chat.send_message(
        "¡Hola! Soy tu bot de resúmenes 🤖\n\n"
        "📝 *Comandos disponibles:*\n"
        "• `/resumen` - Generar resumen del chat\n"
        "• `/resume` - Alias en inglés\n"
        "• `/status` - Ver cuántos mensajes tengo almacenados\n\n"
        "💡 *Nota:* Solo puedo resumir mensajes enviados después de que esté activo."
    )

async def status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    mensajes = chat_messages.get(chat_id, [])
    count = len(mensajes)
    
    if count == 0:
        await update.effective_chat.send_message(
            "📊 *Estado:* No tengo mensajes almacenados.\n\n"
            "Envía algunos mensajes y luego usa `/resumen`."
        )
    else:
        await update.effective_chat.send_message(
            f"📊 *Estado:* Tengo {count} mensaje{'s' if count != 1 else ''} almacenado{'s' if count != 1 else ''}.\n\n"
            f"Ya puedes usar `/resumen` para generar un resumen."
        )

def main():
    app = ApplicationBuilder().token(TELEGRAM_TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("resumen", resumir))
    app.add_handler(CommandHandler("resume", resumir))  # Alias en inglés opcional
    app.add_handler(CommandHandler("status", status))   # Comando para ver estado
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, almacenar_mensaje))  # Captura solo texto, no comandos

    print("Bot corriendo...")
    app.run_polling()

if __name__ == "__main__":
    main()
