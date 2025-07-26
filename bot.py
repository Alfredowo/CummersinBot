import os
import logging
import base64
from io import BytesIO
from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, ContextTypes, filters
from openai import OpenAI

# Configurar logging
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO
)
logger = logging.getLogger(__name__)

# Cargar claves
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")

# Limpiar API key (Railway bug: agrega espacios y = extra)
if OPENAI_API_KEY:
    OPENAI_API_KEY = OPENAI_API_KEY.strip()
    if OPENAI_API_KEY.startswith("="):
        OPENAI_API_KEY = OPENAI_API_KEY[1:]

# Validación
if not TELEGRAM_TOKEN:
    raise ValueError("Falta TELEGRAM_TOKEN")
if not OPENAI_API_KEY or not OPENAI_API_KEY.startswith("sk-"):
    raise ValueError("OPENAI_API_KEY no configurada correctamente")

# Inicializar cliente de OpenAI
client = OpenAI(api_key=OPENAI_API_KEY)
logger.info("✅ Cliente OpenAI inicializado correctamente")

# Almacenar conversaciones por usuario
user_conversations = {}

def get_user_info(user):
    """Obtener información completa del usuario"""
    user_info = {
        'id': user.id,
        'first_name': user.first_name or '',
        'last_name': user.last_name or '',
        'username': user.username or '',
        'full_name': ''
    }
    
    # Crear nombre completo
    name_parts = []
    if user_info['first_name']:
        name_parts.append(user_info['first_name'])
    if user_info['last_name']:
        name_parts.append(user_info['last_name'])
    
    user_info['full_name'] = ' '.join(name_parts) if name_parts else f"Usuario {user.id}"
    
    return user_info

async def get_user_conversation(user_id):
    """Obtener la conversación del usuario, máximo 20 mensajes"""
    if user_id not in user_conversations:
        user_conversations[user_id] = []
        # Agregar mensaje de sistema para establecer la identidad
        system_message = {
            "role": "system", 
            "content": "Eres Cummersin, un asistente de IA amigable y útil. Siempre te presentas como Cummersin cuando sea apropiado. Eres servicial, inteligente y mantienes conversaciones naturales con los usuarios."
        }
        user_conversations[user_id].append(system_message)
    
    # Mantener solo los últimos 200 mensajes para no exceder límites (incluye el mensaje de sistema)
    if len(user_conversations[user_id]) > 200:
        # Siempre mantener el primer mensaje (sistema) y los últimos 199
        system_msg = user_conversations[user_id][0]
        recent_msgs = user_conversations[user_id][-199:]
        user_conversations[user_id] = [system_msg] + recent_msgs
    
    return user_conversations[user_id]

async def add_message_to_conversation(user_id, role, content):
    """Agregar mensaje a la conversación del usuario"""
    conversation = await get_user_conversation(user_id)
    conversation.append({"role": role, "content": content})

async def process_image(photo_file):
    """Procesar imagen y convertirla para OpenAI"""
    try:
        # Descargar la imagen
        file_bytes = BytesIO()
        await photo_file.download_to_memory(file_bytes)
        file_bytes.seek(0)
        
        # Convertir a base64
        image_data = base64.b64encode(file_bytes.read()).decode('utf-8')
        return f"data:image/jpeg;base64,{image_data}"
    except Exception as e:
        logger.error(f"Error procesando imagen: {e}")
        return None

async def chat_with_openai(conversation):
    """Enviar conversación a OpenAI"""
    try:
        response = client.chat.completions.create(
            model="gpt-4o",
            messages=conversation,
            max_tokens=1000,
            temperature=0.7
        )
        return response.choices[0].message.content
    except Exception as e:
        logger.error(f"Error con OpenAI: {e}")
        return None

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Comando de inicio"""
    user_info = get_user_info(update.effective_user)
    
    welcome_message = (
        f"¡Hola {user_info['full_name']}! 👋 Soy **Cummersin**, tu asistente de IA personal\n\n"
        "💬 Usa `/ask tu pregunta` para chatear conmigo\n"
        "🖼️ Usa `/ask` + imagen para análisis de fotos\n"
        "🧠 Powered by OpenAI GPT-4\n\n"
        "Comandos disponibles:\n"
        "• `/ask` - Hacer una pregunta o analizar imagen\n"
        "• `/nueva` - Empezar nueva conversación\n"
        "• `/perfil` - Ver tu información\n"
        "• `/help` - Ver esta ayuda\n\n"
        "**Ejemplos:**\n"
        "`/ask ¿Cuál es la capital de Francia?`\n"
        "`/ask` + enviar imagen"
    )
    
    # Log de información del usuario
    logger.info(f"Usuario {user_info['full_name']} (ID: {user_info['id']}, @{user_info['username']}) inició el bot")
    
    await update.message.reply_text(welcome_message)

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Comando de ayuda"""
    user_info = get_user_info(update.effective_user)
    
    help_message = (
        f"🤖 **Cummersin - Ayuda para {user_info['full_name']}**\n\n"
        "**¿Qué puedo hacer?**\n"
        "• Responder preguntas sobre cualquier tema\n"
        "• Analizar y describir imágenes que me envíes\n"
        "• Ayudarte con programación, escritura, matemáticas\n"
        "• Mantener una conversación natural\n"
        "• Recordar tu nombre en nuestras conversaciones\n\n"
        "**Comandos:**\n"
        "• `/start` - Mensaje de bienvenida\n"
        "• `/ask` - Hacer una pregunta o analizar imagen\n"
        "• `/nueva` - Empezar conversación nueva\n"
        "• `/perfil` - Ver tu información de usuario\n"
        "• `/help` - Esta ayuda\n\n"
        "**Cómo usar:**\n"
        "• `/ask tu pregunta aquí` - Para chatear\n"
        "• `/ask` + enviar imagen - Para analizar fotos\n"
        "• **Ejemplos:**\n"
        "  - `/ask ¿Qué es la inteligencia artificial?`\n"
        "  - `/ask` + imagen para descripción\n\n"
        "🧠 **Soy Cummersin, powered by:** OpenAI GPT-4 con visión"
    )
    await update.message.reply_text(help_message)

async def profile_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Mostrar información del perfil del usuario"""
    user_info = get_user_info(update.effective_user)
    
    profile_message = (
        f"👤 **Tu información de perfil:**\n\n"
        f"**Nombre:** {user_info['full_name']}\n"
        f"**ID de usuario:** `{user_info['id']}`\n"
    )
    
    if user_info['username']:
        profile_message += f"**Username:** @{user_info['username']}\n"
    
    # Contar mensajes en la conversación actual
    conversation_count = len(await get_user_conversation(user_info['id']))
    profile_message += f"**Mensajes en conversación actual:** {conversation_count}\n\n"
    profile_message += "ℹ️ Soy Cummersin y puedo usar tu nombre para personalizar las respuestas."
    
    await update.message.reply_text(profile_message)

async def new_conversation(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Empezar nueva conversación"""
    user_id = update.effective_user.id
    user_info = get_user_info(update.effective_user)
    
    # Reinicializar conversación con mensaje de sistema
    user_conversations[user_id] = []
    system_message = {
        "role": "system", 
        "content": "Eres Cummersin, un asistente de IA amigable y útil. Siempre te presentas como Cummersin cuando sea apropiado. Eres servicial, inteligente y mantienes conversaciones naturales con los usuarios."
    }
    user_conversations[user_id].append(system_message)
    
    logger.info(f"Usuario {user_info['full_name']} (ID: {user_info['id']}) inició nueva conversación")
    
    await update.message.reply_text(
        f"🔄 **Nueva conversación iniciada, {user_info['full_name']}**\n\n"
        "Soy **Cummersin** y he borrado nuestro historial anterior.\n"
        "Usa `/ask tu pregunta` para empezar a chatear."
    )

async def ask_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Manejar comando /ask para chatear con el bot"""
    user_id = update.effective_user.id
    user_info = get_user_info(update.effective_user)
    
    # Log para debug
    has_photo = bool(update.message.photo)
    has_caption = bool(update.message.caption)
    message_text = update.message.text or update.message.caption or ""
    
    logger.info(f"Comando /ask de {user_info['full_name']} - Foto: {has_photo}, Caption: {has_caption}, Texto: '{message_text}'")
    
    # Verificar si hay imagen adjunta (independientemente del texto)
    if update.message.photo:
        logger.info(f"Procesando imagen de {user_info['full_name']}")
        # Procesar imagen con comando /ask
        await process_ask_with_image(update, context, user_info)
        return
    
    # Obtener el mensaje después del comando /ask
    message_text = update.message.text or ""
    
    # Si el mensaje es SOLO "/ask" sin texto adicional
    if message_text.strip() == "/ask":
        await update.message.reply_text(
            f"💬 **Uso correcto del comando, {user_info['full_name']}:**\n\n"
            "`/ask tu pregunta aquí`\n"
            "O envía `/ask` con una imagen\n\n"
            "**Ejemplos:**\n"
            "`/ask ¿Cuál es la capital de Francia?`\n"
            "`/ask` + imagen para analizarla"
        )
        return
    
    # Si tiene texto después de /ask
    if message_text.startswith("/ask "):
        user_message = message_text[5:].strip()  # Remover "/ask " del inicio
        
        if not user_message:
            await update.message.reply_text(
                f"💬 **Escribe tu pregunta después del comando, {user_info['full_name']}:**\n\n"
                "`/ask tu pregunta aquí`\n"
                "O envía `/ask` con una imagen"
            )
            return
        
        # Log de la pregunta del usuario
        logger.info(f"Usuario {user_info['full_name']} (ID: {user_info['id']}) preguntó: {user_message}")
        
        # Agregar mensaje del usuario a la conversación con contexto del nombre
        user_message_with_context = f"[Usuario: {user_info['full_name']}] {user_message}"
        await add_message_to_conversation(user_id, "user", user_message_with_context)
        
        # Obtener conversación completa
        conversation = await get_user_conversation(user_id)
        
        # Enviar a OpenAI
        try:
            # Mostrar que está escribiendo
            await update.message.chat.send_action("typing")
            
            response = await chat_with_openai(conversation)
            
            if response:
                # Agregar respuesta a la conversación
                await add_message_to_conversation(user_id, "assistant", response)
                await update.message.reply_text(response)
            else:
                await update.message.reply_text(
                    "❌ Lo siento, hubo un error al procesar tu mensaje. "
                    "Inténtalo de nuevo en unos momentos."
                )
        except Exception as e:
            logger.error(f"Error manejando comando ask: {e}")
            await update.message.reply_text(
                "❌ Error temporal. Por favor, inténtalo de nuevo."
            )
    else:
        # Comando /ask malformado
        await update.message.reply_text(
            f"💬 **Uso correcto del comando, {user_info['full_name']}:**\n\n"
            "`/ask tu pregunta aquí`\n"
            "O envía `/ask` con una imagen\n\n"
            "**Ejemplos:**\n"
            "`/ask ¿Cuál es la capital de Francia?`\n"
            "`/ask` + imagen para analizarla"
        )

async def process_ask_with_image(update: Update, context: ContextTypes.DEFAULT_TYPE, user_info):
    """Procesar comando /ask con imagen"""
    user_id = update.effective_user.id
    
    logger.info(f"Usuario {user_info['full_name']} (ID: {user_info['id']}) envió una imagen con /ask")
    
    try:
        # Mostrar que está procesando
        await update.message.chat.send_action("typing")
        await update.message.reply_text(f"🔍 Analizando la imagen, {user_info['full_name']}...")
        
        # Obtener la imagen en mejor calidad
        photo = update.message.photo[-1]  # La última es la de mejor calidad
        photo_file = await context.bot.get_file(photo.file_id)
        
        # Procesar imagen
        image_data = await process_image(photo_file)
        
        if not image_data:
            await update.message.reply_text("❌ Error al procesar la imagen. Inténtalo de nuevo.")
            return
        
        # Obtener caption si existe y procesarlo
        caption = update.message.caption or "¿Qué ves en esta imagen?"
        
        # Si el caption es solo "/ask", usar pregunta por defecto
        if caption.strip() == "/ask":
            caption = "¿Qué ves en esta imagen?"
        # Si el caption empieza con "/ask ", usar solo la parte después del comando
        elif caption.startswith("/ask "):
            caption = caption[5:].strip()
            if not caption:
                caption = "¿Qué ves en esta imagen?"
        
        # Crear mensaje para OpenAI con imagen
        message_content = [
            {
                "type": "text",
                "text": f"[Usuario: {user_info['full_name']}] {caption}"
            },
            {
                "type": "image_url",
                "image_url": {
                    "url": image_data
                }
            }
        ]
        
        # Agregar a conversación
        await add_message_to_conversation(user_id, "user", f"[Usuario: {user_info['full_name']}] [Imagen enviada] {caption}")
        
        # Obtener conversación y agregar imagen al último mensaje
        conversation = await get_user_conversation(user_id)
        conversation[-1]["content"] = message_content
        
        # Enviar a OpenAI
        response = await chat_with_openai(conversation)
        
        if response:
            # Agregar respuesta a la conversación
            await add_message_to_conversation(user_id, "assistant", response)
            await update.message.reply_text(f"🖼️ **Análisis de imagen:**\n\n{response}")
        else:
            await update.message.reply_text(
                "❌ No pude analizar la imagen. Inténtalo de nuevo."
            )
            
    except Exception as e:
        logger.error(f"Error procesando imagen del usuario {user_info['full_name']}: {e}")
        await update.message.reply_text(
            "❌ Error al procesar la imagen. Asegúrate de enviar una imagen válida."
        )

async def handle_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Manejar imágenes - requiere comando /ask"""
    user_info = get_user_info(update.effective_user)
    
    # Informar al usuario que debe usar el comando /ask
    await update.message.reply_text(
        f"�️ **Hola {user_info['full_name']}**, para analizar imágenes usa:\n\n"
        "`/ask` + envía la imagen\n\n"
        "O puedes escribir:\n"
        "`/ask describe esta imagen` y luego enviar la foto\n\n"
        "� **Tip:** Puedes agregar una descripción a la imagen antes de enviarla para hacer preguntas específicas."
    )

def main():
    """Función principal"""
    app = ApplicationBuilder().token(TELEGRAM_TOKEN).build()
    
    # Comandos (incluye comandos con imágenes)
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("nueva", new_conversation))
    app.add_handler(CommandHandler("ask", ask_command))
    app.add_handler(CommandHandler("perfil", profile_command))
    
    # Manejador específico para fotos con comando /ask en el caption
    app.add_handler(MessageHandler(filters.PHOTO & filters.CAPTION & filters.Regex(r'^/ask'), ask_command))
    
    # NO hay manejador para imágenes sin comandos - se ignoran completamente
    
    logger.info("🚀 Bot Cummersin iniciado")
    print("Bot Cummersin ejecutandose...")
    
    app.run_polling()

if __name__ == "__main__":
    main()
