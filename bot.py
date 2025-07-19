import os
import logging
import requests
import json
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
HUGGINGFACE_API_KEY = os.getenv("HUGGINGFACE_API_KEY")  # Opcional, para más límites

# Limpiar API key (remover = al inicio si existe)
if OPENAI_API_KEY and OPENAI_API_KEY.startswith("="):
    OPENAI_API_KEY = OPENAI_API_KEY[1:]
    logger.warning("Se removió un '=' extra al inicio de OPENAI_API_KEY")

# Validación temprana
if not TELEGRAM_TOKEN:
    raise ValueError("Falta TELEGRAM_TOKEN")
if not OPENAI_API_KEY:
    logger.warning("OPENAI_API_KEY no configurada - modo de prueba activado")
    OPENAI_API_KEY = "demo-key"  # Clave temporal para evitar errores
else:
    if not OPENAI_API_KEY.startswith("sk-"):
        logger.warning(f"OPENAI_API_KEY no es válida (no empieza con 'sk-'): {OPENAI_API_KEY[:20]}...")
        OPENAI_API_KEY = "demo-key"  # Clave temporal

logger.info(f"API Key configurada: {OPENAI_API_KEY[:12]}...{OPENAI_API_KEY[-4:]}")

# Inicializar cliente de OpenAI
try:
    if OPENAI_API_KEY and OPENAI_API_KEY != "demo-key":
        client = OpenAI(api_key=OPENAI_API_KEY)
        openai_available = True
        logger.info("Cliente OpenAI inicializado correctamente")
    else:
        client = None
        openai_available = False
        logger.info("OpenAI no disponible, usando modelo gratuito")
except Exception as e:
    logger.warning(f"No se pudo inicializar cliente OpenAI: {e}")
    client = None
    openai_available = False

# Almacenar mensajes en memoria
chat_messages = {}

def resumir_con_huggingface(mensajes):
    """
    Función de respaldo usando Hugging Face Inference API (gratuita)
    """
    try:
        # Usar modelo gratuito de Hugging Face
        api_url = "https://api-inference.huggingface.co/models/microsoft/DialoGPT-medium"
        
        headers = {}
        if HUGGINGFACE_API_KEY:
            headers["Authorization"] = f"Bearer {HUGGINGFACE_API_KEY}"
            logger.info("Usando Hugging Face con API key (límites altos)")
        else:
            logger.info("Usando Hugging Face sin API key (límites básicos)")
        
        # Preparar el prompt
        texto_completo = "\n".join(mensajes[-20:])  # Últimos 20 mensajes
        prompt = f"Resumen del chat:\n{texto_completo}\n\nResumen:"
        
        payload = {
            "inputs": prompt,
            "parameters": {
                "max_length": 200,
                "temperature": 0.7,
                "do_sample": True
            }
        }
        
        response = requests.post(api_url, headers=headers, json=payload, timeout=30)
        
        if response.status_code == 200:
            result = response.json()
            if isinstance(result, list) and len(result) > 0:
                return result[0].get("generated_text", "").replace(prompt, "").strip()
            else:
                return "Resumen generado con modelo gratuito (formato no reconocido)"
        else:
            logger.warning(f"Error en Hugging Face API: {response.status_code}")
            return None
            
    except Exception as e:
        logger.exception("Error al usar Hugging Face")
        return None

def resumir_con_modelo_local(mensajes):
    """
    Función de respaldo simple cuando no hay APIs disponibles
    """
    try:
        # Resumen básico contando palabras más frecuentes
        texto_completo = " ".join(mensajes[-30:]).lower()
        palabras = texto_completo.split()
        
        # Contar palabras (excluyendo palabras comunes)
        palabras_comunes = {"el", "la", "de", "que", "y", "en", "un", "es", "se", "no", "te", "lo", "le", "da", "su", "por", "son", "con", "para", "al", "del", "los", "las", "pero", "sus", "una", "como", "está", "han", "si", "me", "ya", "muy", "este", "esta", "más", "todo", "hay", "van", "fue", "ser", "o", "a", "ha", "puede", "son"}
        
        conteo = {}
        for palabra in palabras:
            if len(palabra) > 3 and palabra not in palabras_comunes:
                conteo[palabra] = conteo.get(palabra, 0) + 1
        
        # Obtener palabras más frecuentes
        palabras_frecuentes = sorted(conteo.items(), key=lambda x: x[1], reverse=True)[:5]
        
        if palabras_frecuentes:
            temas = ", ".join([palabra for palabra, _ in palabras_frecuentes])
            return f"📊 Resumen básico del chat:\n\nSe han discutido principalmente temas relacionados con: {temas}.\n\nTotal de mensajes analizados: {len(mensajes)}"
        else:
            return f"📊 Se analizaron {len(mensajes)} mensajes del chat. Para un resumen más detallado, se requiere un servicio de IA externo."
            
    except Exception as e:
        logger.exception("Error en resumen local")
        return "Error al generar resumen básico."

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
    global openai_available  # Declarar al inicio de la función
    
    chat_id = update.effective_chat.id
    mensajes = chat_messages.get(chat_id, [])

    logger.info(f"Solicitado resumen para chat {chat_id}. Mensajes disponibles: {len(mensajes)}")

    if not mensajes:
        await update.effective_chat.send_message(
            "No hay mensajes que resumir. 💡 *Tip:* El bot solo resume mensajes enviados después de que esté activo.\n\n"
            "Escribe algunos mensajes y luego usa /resumen nuevamente."
        )
        return

    # Intentar con OpenAI primero
    if openai_available and client:
        try:
            prompt = (
                "Resume los siguientes mensajes del grupo de Telegram de forma clara y concisa:\n\n"
                + "\n".join(mensajes[-30:])  # Últimos 30 mensajes
            )

            logger.info(f"Intentando con OpenAI: {len(mensajes[-30:])} mensajes")

            response = client.chat.completions.create(
                model="gpt-3.5-turbo",
                messages=[{"role": "user", "content": prompt}],
                temperature=0.5,
                max_tokens=300,
            )

            resumen = response.choices[0].message.content.strip()
            await update.effective_chat.send_message(f"📝 *Resumen del chat (OpenAI):*\n\n{resumen}")
            logger.info("Resumen generado con OpenAI exitosamente")
            return

        except Exception as e:
            logger.warning(f"OpenAI falló, intentando con modelo gratuito: {e}")
            # Marcar OpenAI como no disponible para próximas requests
            openai_available = False

    # Intentar con Hugging Face como respaldo
    logger.info("Intentando con Hugging Face...")
    await update.effective_chat.send_message("🔄 Generando resumen con modelo gratuito...")
    
    resumen_hf = resumir_con_huggingface(mensajes)
    
    if resumen_hf:
        await update.effective_chat.send_message(f"📝 *Resumen del chat (Modelo gratuito):*\n\n{resumen_hf}")
        logger.info("Resumen generado con Hugging Face exitosamente")
        return

    # Último recurso: resumen local básico
    logger.info("Usando resumen local básico...")
    resumen_local = resumir_con_modelo_local(mensajes)
    await update.effective_chat.send_message(resumen_local)
    logger.info("Resumen básico generado localmente")

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    estado_ia = "🟢 OpenAI disponible" if openai_available else "🟡 Usando modelo gratuito"
    
    await update.effective_chat.send_message(
        f"¡Hola! Soy tu bot de resúmenes 🤖\n\n"
        f"📊 *Estado actual:* {estado_ia}\n\n"
        "📝 *Comandos disponibles:*\n"
        "• `/resumen` - Generar resumen del chat\n"
        "• `/resume` - Alias en inglés\n"
        "• `/status` - Ver cuántos mensajes tengo almacenados\n\n"
        "🔄 *Modelos de IA:*\n"
        "1. OpenAI GPT-3.5 (premium, mejor calidad)\n"
        "2. Hugging Face (gratuito, buena calidad)\n"
        "3. Análisis local básico (siempre disponible)\n\n"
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
