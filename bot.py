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

def get_message_context(update: Update):
    """Obtener información contextual del mensaje"""
    message_info = {
        'is_reply': False,
        'reply_to_user': None,
        'reply_to_text': None,
        'reply_to_message_id': None,
        'message_type': 'normal'
    }
    
    if update.message and update.message.reply_to_message:
        message_info['is_reply'] = True
        message_info['reply_to_message_id'] = update.message.reply_to_message.message_id
        message_info['message_type'] = 'reply'
        
        # Información del mensaje al que responde
        reply_msg = update.message.reply_to_message
        if reply_msg.from_user:
            reply_user_info = get_user_info(reply_msg.from_user)
            message_info['reply_to_user'] = reply_user_info['full_name']
        
        # Texto del mensaje al que responde (limitado para contexto)
        if reply_msg.text:
            message_info['reply_to_text'] = reply_msg.text[:100] + "..." if len(reply_msg.text) > 100 else reply_msg.text
        elif reply_msg.photo:
            message_info['reply_to_text'] = "[Imagen]"
        elif reply_msg.document:
            message_info['reply_to_text'] = "[Documento]"
        elif reply_msg.voice:
            message_info['reply_to_text'] = "[Mensaje de voz]"
        else:
            message_info['reply_to_text'] = "[Mensaje multimedia]"
    
    return message_info

async def get_user_conversation(user_id):
    """Obtener la conversación del usuario, máximo 20 mensajes"""
    if user_id not in user_conversations:
        user_conversations[user_id] = []
        # Agregar mensaje de sistema para establecer la identidad
        system_message = {
            "role": "system", 
            "content": "Eres Cummersin, un asistente de IA amigable y útil con capacidades avanzadas de visión por computadora. PUEDES VER Y ANALIZAR IMÁGENES detalladamente. Cuando recibas una imagen, siempre proporciona un análisis completo y útil de lo que observas. Nunca digas que no puedes ver imágenes. Eres servicial, inteligente y mantienes conversaciones naturales con los usuarios. Siempre te presentas como Cummersin cuando sea apropiado."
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
        logger.info(f"Procesando imagen - File ID: {photo_file.file_id}")
        
        # Descargar la imagen
        file_bytes = BytesIO()
        await photo_file.download_to_memory(file_bytes)
        file_bytes.seek(0)
        
        # Verificar que se descargó contenido
        image_size = len(file_bytes.getvalue())
        logger.info(f"Imagen descargada: {image_size} bytes")
        
        if image_size == 0:
            logger.error("La imagen descargada está vacía")
            return None
        
        # Convertir a base64
        image_data = base64.b64encode(file_bytes.read()).decode('utf-8')
        
        # Verificar que la conversión fue exitosa
        if len(image_data) < 100:
            logger.error("Error en la conversión a base64: datos muy cortos")
            return None
            
        logger.info(f"Imagen convertida a base64: {len(image_data)} caracteres")
        return f"data:image/jpeg;base64,{image_data}"
    except Exception as e:
        logger.error(f"Error procesando imagen: {e}")
        return None

async def chat_with_openai(conversation):
    """Enviar conversación a OpenAI"""
    try:
        # Log para debugging
        logger.info(f"Enviando conversación a OpenAI con {len(conversation)} mensajes")
        
        # Log del último mensaje para verificar formato
        if conversation:
            last_msg = conversation[-1]
            if isinstance(last_msg.get("content"), list):
                logger.info(f"Último mensaje contiene contenido multimodal (texto + imagen)")
            else:
                logger.info(f"Último mensaje es solo texto: {str(last_msg.get('content', ''))[:100]}...")
        
        # Configurar la llamada a OpenAI
        response = client.chat.completions.create(
            model="gpt-4o",
            messages=conversation,
            max_tokens=1500,  # Aumentado para análisis de imágenes más detallado
            temperature=0.7
        )
        
        logger.info("Respuesta recibida exitosamente de OpenAI")
        response_content = response.choices[0].message.content
        
        return response_content
    except Exception as e:
        logger.error(f"Error detallado con OpenAI: {str(e)}")
        logger.error(f"Tipo de error: {type(e).__name__}")
        return None

async def generate_image(prompt, user_info):
    """Generar imagen usando DALL-E"""
    try:
        logger.info(f"Generando imagen para {user_info['full_name']} con prompt: '{prompt[:100]}...'")
        
        response = client.images.generate(
            model="dall-e-3",
            prompt=prompt,
            size="1024x1024",
            quality="standard",
            n=1
        )
        
        image_url = response.data[0].url
        logger.info(f"Imagen generada exitosamente para {user_info['full_name']}")
        return image_url
        
    except Exception as e:
        logger.error(f"Error generando imagen: {e}")
        return None

async def edit_image(image_data, prompt, user_info):
    """Editar imagen usando DALL-E - Crear nueva imagen basada en la original + prompt"""
    try:
        logger.info(f"Editando imagen para {user_info['full_name']} con prompt: '{prompt[:100]}...'")
        
        # Usar GPT-4 Vision para describir la imagen y crear un prompt combinado
        # Primero enviamos la imagen a GPT-4 para que la describa
        logger.info("Analizando imagen original con GPT-4 Vision...")
        
        # Crear mensaje para análisis
        analysis_messages = [
            {
                "role": "system",
                "content": "Describe brevemente y con precisión lo que ves en esta imagen. Sé conciso pero detallado sobre los elementos principales, colores, estilo y composición."
            },
            {
                "role": "user", 
                "content": [
                    {
                        "type": "text",
                        "text": "Describe esta imagen detalladamente:"
                    },
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": image_data
                        }
                    }
                ]
            }
        ]
        
        # Obtener descripción de la imagen
        description_response = client.chat.completions.create(
            model="gpt-4o",
            messages=analysis_messages,
            max_tokens=200
        )
        
        image_description = description_response.choices[0].message.content
        logger.info(f"Descripción obtenida: {image_description[:100]}...")
        
        # Combinar la descripción con el prompt de edición
        combined_prompt = f"{image_description}, but {prompt}"
        logger.info(f"Prompt combinado: {combined_prompt[:100]}...")
        
        # Generar nueva imagen con DALL-E 3 basada en la descripción + modificaciones
        logger.info("Generando imagen editada con DALL-E 3...")
        
        response = client.images.generate(
            model="dall-e-3",
            prompt=combined_prompt,
            size="1024x1024",
            quality="standard",
            n=1
        )
        
        edited_image_url = response.data[0].url
        logger.info(f"Imagen editada exitosamente para {user_info['full_name']}")
        return edited_image_url
        
    except Exception as e:
        logger.error(f"Error editando imagen: {e}")
        logger.error(f"Tipo de error: {type(e).__name__}")
        
        # Como fallback, intentar generar solo con el prompt de edición
        try:
            logger.info("Intentando generación directa como fallback...")
            
            fallback_prompt = f"Create an image with these characteristics: {prompt}"
            
            fallback_response = client.images.generate(
                model="dall-e-3",
                prompt=fallback_prompt,
                size="1024x1024",
                quality="standard",
                n=1
            )
            
            logger.info("Imagen generada con fallback exitosamente")
            return fallback_response.data[0].url
            
        except Exception as e2:
            logger.error(f"Error también con fallback: {e2}")
            return None

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Comando de inicio"""
    if not update.message:
        return
        
    user_info = get_user_info(update.effective_user)
    
    welcome_message = (
        f"¡Hola {user_info['full_name']}! 👋 Soy **Cummersin**, tu asistente de IA personal\n\n"
        "💬 Usa `/ask tu pregunta` para chatear conmigo\n"
        "🖼️ Envía cualquier imagen y la analizaré automáticamente\n"
        "🎨 Usa `/imagen descripción` para generar imágenes\n"
        "✏️ Usa `/edit cambios` con una imagen para editarla\n"
        "🔗 Usa `/ask` respondiendo a mensajes para darles contexto\n"
        "🧠 Powered by OpenAI GPT-4 + DALL-E 3\n\n"
        "Comandos disponibles:\n"
        "• `/ask` - Hacer una pregunta o analizar imagen\n"
        "• `/imagen` - Generar imágenes con IA\n"
        "• `/edit` - Editar imágenes con IA\n"
        "• `/nueva` - Empezar nueva conversación\n"
        "• `/perfil` - Ver tu información\n"
        "• `/help` - Ver esta ayuda\n\n"
        "**Ejemplos:**\n"
        "`/ask ¿Cuál es la capital de Francia?`\n"
        "Enviar cualquier imagen (análisis automático)\n"
        "`/imagen un gato astronauta en el espacio`\n"
        "`/edit estilo ghibli` (con imagen adjunta)\n"
        "Responder a un mensaje con `/ask explica esto`"
    )
    
    # Log de información del usuario
    logger.info(f"Usuario {user_info['full_name']} (ID: {user_info['id']}, @{user_info['username']}) inició el bot")
    
    await update.message.reply_text(welcome_message)

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Comando de ayuda"""
    if not update.message:
        return
        
    user_info = get_user_info(update.effective_user)
    
    help_message = (
        f"🤖 **Cummersin - Ayuda para {user_info['full_name']}**\n\n"
        "**¿Qué puedo hacer?**\n"
        "• Responder preguntas sobre cualquier tema\n"
        "• Analizar y describir imágenes automáticamente\n"
        "• Generar imágenes artísticas con IA\n"
        "• Editar y transformar imágenes con IA\n"
        "• Ayudarte con programación, escritura, matemáticas\n"
        "• Mantener una conversación natural\n"
        "• Recordar tu nombre en nuestras conversaciones\n\n"
        "**Comandos:**\n"
        "• `/start` - Mensaje de bienvenida\n"
        "• `/ask` - Hacer una pregunta\n"
        "• `/imagen` - Generar imágenes con DALL-E 3\n"
        "• `/edit` - Editar imágenes con DALL-E\n"
        "• `/nueva` - Empezar conversación nueva\n"
        "• `/perfil` - Ver tu información de usuario\n"
        "• `/help` - Esta ayuda\n\n"
        "**Cómo usar:**\n"
        "• `/ask tu pregunta aquí` - Para chatear\n"
        "• **Envía cualquier imagen** - Análisis automático\n"
        "• `/imagen tu descripción` - Para generar imágenes\n"
        "• `/edit cambios` + imagen - Para editar imágenes\n"
        "• **Responder a mensajes:** Usa `/ask` respondiendo a cualquier mensaje para darle contexto\n"
        "• **Ejemplos:**\n"
        "  - `/ask ¿Qué es la inteligencia artificial?`\n"
        "  - Enviar una foto (la analizaré automáticamente)\n"
        "  - `/imagen un paisaje de montañas nevadas`\n"
        "  - `/imagen robot futurista en ciudad cyberpunk`\n"
        "  - Enviar foto + `/edit estilo anime`\n"
        "  - Enviar foto + `/edit convertir a pintura al óleo`\n"
        "  - Responder a un mensaje con `/ask explica esto mejor`\n\n"
        "🧠 **Soy Cummersin, powered by:** OpenAI GPT-4 con visión + DALL-E 3\n"
        "💡 **Tips:**\n"
        "• Puedo entender el contexto cuando respondes a mensajes anteriores\n"
        "• Para mejores imágenes, sé específico en tus descripciones\n"
        "• Solo envía cualquier imagen y la analizaré automáticamente\n"
        "• Para editar imágenes, envía la foto con `/edit` y describe los cambios\n"
        "• Puedes agregar una descripción a las imágenes para preguntas específicas"
    )
    await update.message.reply_text(help_message)

async def profile_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Mostrar información del perfil del usuario"""
    if not update.message:
        return
        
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
    if not update.message:
        return
        
    user_id = update.effective_user.id
    user_info = get_user_info(update.effective_user)
    
    # Reinicializar conversación con mensaje de sistema
    user_conversations[user_id] = []
    system_message = {
        "role": "system", 
        "content": "Eres Cummersin, un asistente de IA amigable y útil con capacidades avanzadas de visión por computadora. PUEDES VER Y ANALIZAR IMÁGENES detalladamente. Cuando recibas una imagen, siempre proporciona un análisis completo y útil de lo que observas. Nunca digas que no puedes ver imágenes. Eres servicial, inteligente y mantienes conversaciones naturales con los usuarios. Siempre te presentas como Cummersin cuando sea apropiado."
    }
    user_conversations[user_id].append(system_message)
    
    logger.info(f"Usuario {user_info['full_name']} (ID: {user_info['id']}) inició nueva conversación")
    
    await update.message.reply_text(
        f"🔄 **Nueva conversación iniciada, {user_info['full_name']}**\n\n"
        "Soy **Cummersin** y he borrado nuestro historial anterior.\n"
        "Usa `/ask tu pregunta` para empezar a chatear."
    )

async def imagen_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Comando para generar imágenes con DALL-E"""
    if not update.message:
        return
        
    user_info = get_user_info(update.effective_user)
    
    # Obtener el prompt después del comando /imagen
    message_text = update.message.text or ""
    
    # Si el mensaje es SOLO "/imagen" sin texto adicional
    if message_text.strip() == "/imagen":
        await update.message.reply_text(
            f"🎨 **Genera imágenes con IA, {user_info['full_name']}:**\n\n"
            "`/imagen tu descripción aquí`\n\n"
            "**Ejemplos:**\n"
            "`/imagen un gato astronauta en el espacio`\n"
            "`/imagen paisaje de montañas al atardecer`\n"
            "`/imagen robot futurista en una ciudad cyberpunk`\n\n"
            "💡 **Tip:** Sé específico en tu descripción para mejores resultados"
        )
        return
    
    # Si tiene texto después de /imagen
    if message_text.startswith("/imagen "):
        prompt = message_text[8:].strip()  # Remover "/imagen " del inicio
        
        if not prompt:
            await update.message.reply_text(
                f"🎨 **Escribe tu descripción después del comando, {user_info['full_name']}:**\n\n"
                "`/imagen tu descripción aquí`\n\n"
                "**Ejemplo:** `/imagen un paisaje de montañas nevadas`"
            )
            return
        
        # Validar longitud del prompt
        if len(prompt) < 10:
            await update.message.reply_text(
                f"📝 **Descripción muy corta, {user_info['full_name']}**\n\n"
                "Por favor, proporciona una descripción más detallada de la imagen que quieres generar.\n\n"
                "**Ejemplo:** `/imagen un bosque mágico con luces brillantes`"
            )
            return
        
        # Log de la solicitud del usuario
        logger.info(f"Usuario {user_info['full_name']} (ID: {user_info['id']}) solicita imagen: {prompt}")
        
        try:
            # Mostrar que está generando
            await update.message.chat.send_action("upload_photo")
            status_message = await update.message.reply_text(
                f"🎨 **Generando imagen, {user_info['full_name']}...**\n\n"
                f"📝 **Descripción:** {prompt}\n\n"
                "⏳ Esto puede tomar unos segundos..."
            )
            
            # Generar imagen
            image_url = await generate_image(prompt, user_info)
            
            if image_url:
                # Enviar la imagen generada
                await update.message.reply_photo(
                    photo=image_url,
                    caption=f"🖼️ **Imagen generada por Cummersin**\n\n"
                           f"👤 **Solicitada por:** {user_info['full_name']}\n"
                           f"📝 **Descripción:** {prompt}\n"
                           f"🤖 **Generada con:** DALL-E 3"
                )
                
                # Eliminar mensaje de estado
                try:
                    await status_message.delete()
                except:
                    pass
                    
                # Agregar a la conversación
                await add_message_to_conversation(
                    user_info['id'], 
                    "user", 
                    f"[Usuario: {user_info['full_name']}] Solicitó generar imagen: {prompt}"
                )
                await add_message_to_conversation(
                    user_info['id'], 
                    "assistant", 
                    f"He generado una imagen basada en tu descripción: '{prompt}'. La imagen ha sido creada usando DALL-E 3."
                )
                
            else:
                await status_message.edit_text(
                    "❌ **Error al generar la imagen**\n\n"
                    "Hubo un problema con el servicio de generación de imágenes. "
                    "Por favor, inténtalo de nuevo en unos momentos.\n\n"
                    "💡 **Sugerencia:** Asegúrate de que tu descripción no contenga contenido inapropiado."
                )
                
        except Exception as e:
            logger.error(f"Error manejando comando imagen: {e}")
            await update.message.reply_text(
                "❌ **Error temporal al generar la imagen**\n\n"
                "Por favor, inténtalo de nuevo."
            )
    else:
        # Comando /imagen malformado
        await update.message.reply_text(
            f"🎨 **Uso correcto del comando, {user_info['full_name']}:**\n\n"
            "`/imagen tu descripción aquí`\n\n"
            "**Ejemplos:**\n"
            "`/imagen un gato astronauta en el espacio`\n"
            "`/imagen paisaje de montañas al atardecer`"
        )

async def edit_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Comando para editar imágenes con DALL-E"""
    if not update.message:
        return
        
    user_info = get_user_info(update.effective_user)
    
    # Log de debug
    logger.info(f"edit_command llamado por {user_info['full_name']}")
    logger.info(f"Mensaje tiene foto: {bool(update.message.photo)}")
    logger.info(f"Caption: '{update.message.caption}'")
    
    # Verificar si hay imagen adjunta
    if not update.message.photo:
        logger.info("No hay imagen adjunta, enviando instrucciones")
        await update.message.reply_text(
            f"🎨 **Para editar una imagen, {user_info['full_name']}:**\n\n"
            "Envía una imagen con el comando `/edit tu descripción`\n\n"
            "**Ejemplos:**\n"
            "• Envía una foto con caption: `/edit estilo anime`\n"
            "• Envía una foto con caption: `/edit convertir a pintura al óleo`\n"
            "• Envía una foto con caption: `/edit estilo ghibli`\n"
            "• Envía una foto con caption: `/edit hacer que se vea futurista`\n\n"
            "💡 **Tip:** Sé específico sobre qué cambios quieres hacer"
        )
        return
    
    # Obtener el prompt de edición del caption
    caption = update.message.caption or ""
    
    # Si no hay caption o es solo "/edit"
    if not caption or caption.strip() == "/edit":
        await update.message.reply_text(
            f"📝 **Agrega una descripción, {user_info['full_name']}:**\n\n"
            "Envía la imagen con caption: `/edit tu descripción`\n\n"
            "**Ejemplos:**\n"
            "`/edit estilo anime`\n"
            "`/edit convertir a pintura`\n"
            "`/edit agregar elementos futuristas`"
        )
        return
    
    # Extraer el prompt después de /edit
    if caption.startswith("/edit "):
        edit_prompt = caption[6:].strip()
        if not edit_prompt:
            await update.message.reply_text(
                f"📝 **Escribe qué cambios quieres hacer, {user_info['full_name']}:**\n\n"
                "`/edit tu descripción aquí`\n\n"
                "**Ejemplo:** `/edit estilo ghibli`"
            )
            return
    elif caption.strip() == "/edit":
        await update.message.reply_text(
            f"📝 **Agrega una descripción después de /edit, {user_info['full_name']}:**\n\n"
            "`/edit tu descripción aquí`\n\n"
            "**Ejemplo:** `/edit estilo anime`"
        )
        return
    else:
        await update.message.reply_text(
            f"🎨 **Uso correcto del comando, {user_info['full_name']}:**\n\n"
            "Envía la imagen con: `/edit tu descripción`\n\n"
            "**Ejemplos:**\n"
            "`/edit estilo anime`\n"
            "`/edit convertir a acuarela`"
        )
        return
    
    # Validar longitud del prompt
    if len(edit_prompt) < 3:
        await update.message.reply_text(
            f"📝 **Descripción muy corta, {user_info['full_name']}**\n\n"
            "Por favor, sé más específico sobre qué cambios quieres hacer.\n\n"
            "**Ejemplo:** `/edit convertir a estilo de anime con colores vibrantes`"
        )
        return
    
    # Log de la solicitud
    logger.info(f"Usuario {user_info['full_name']} (ID: {user_info['id']}) solicita editar imagen: {edit_prompt}")
    
    try:
        # Mostrar que está procesando
        await update.message.chat.send_action("upload_photo")
        status_message = await update.message.reply_text(
            f"🎨 **Editando imagen, {user_info['full_name']}...**\n\n"
            f"📝 **Cambios:** {edit_prompt}\n\n"
            "⏳ Esto puede tomar unos segundos..."
        )
        
        # Procesar la imagen original
        photo = update.message.photo[-1]  # La de mejor calidad
        photo_file = await context.bot.get_file(photo.file_id)
        image_data = await process_image(photo_file)
        
        if not image_data:
            await status_message.edit_text(
                "❌ **Error al procesar la imagen original**\n\n"
                "Por favor, envía una imagen válida."
            )
            return
        
        # Editar la imagen
        edited_image_url = await edit_image(image_data, edit_prompt, user_info)
        
        if edited_image_url:
            # Enviar la imagen editada
            await update.message.reply_photo(
                photo=edited_image_url,
                caption=f"🎨 **Imagen editada por Cummersin**\n\n"
                       f"👤 **Editada por:** {user_info['full_name']}\n"
                       f"📝 **Cambios aplicados:** {edit_prompt}\n"
                       f"🤖 **Editada con:** GPT-4 Vision + DALL-E 3"
            )
            
            # Eliminar mensaje de estado
            try:
                await status_message.delete()
            except:
                pass
                
            # Agregar a la conversación
            await add_message_to_conversation(
                user_info['id'], 
                "user", 
                f"[Usuario: {user_info['full_name']}] Solicitó editar imagen: {edit_prompt}"
            )
            await add_message_to_conversation(
                user_info['id'], 
                "assistant", 
                f"He editado tu imagen aplicando los siguientes cambios: '{edit_prompt}'. La edición fue realizada usando DALL-E."
            )
            
        else:
            await status_message.edit_text(
                "❌ **Error al editar la imagen**\n\n"
                "Hubo un problema con el servicio de edición de imágenes. "
                "Esto puede ocurrir si:\n"
                "• La imagen tiene un formato no compatible\n"
                "• La descripción contiene contenido inapropiado\n"
                "• El servicio está temporalmente no disponible\n\n"
                "💡 **Sugerencia:** Intenta con una imagen diferente o una descripción más simple."
            )
            
    except Exception as e:
        logger.error(f"Error manejando comando edit: {e}")
        await update.message.reply_text(
            "❌ **Error temporal al editar la imagen**\n\n"
            "Por favor, inténtalo de nuevo."
        )

async def ask_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Manejar comando /ask para chatear con el bot"""
    user_id = update.effective_user.id
    user_info = get_user_info(update.effective_user)
    
    # Verificar que el mensaje existe (no es None)
    if not update.message:
        logger.warning(f"Mensaje None recibido de {user_info['full_name']} - posiblemente mensaje editado")
        return
    
    # Obtener contexto del mensaje (si es respuesta o normal)
    message_context = get_message_context(update)
    
    # Log para debug con información de contexto
    has_photo = bool(update.message.photo)
    has_caption = bool(update.message.caption)
    message_text = update.message.text or update.message.caption or ""
    
    context_info = f"Tipo: {message_context['message_type']}"
    if message_context['is_reply']:
        context_info += f", Responde a: {message_context['reply_to_user']} - '{message_context['reply_to_text']}'"
    
    logger.info(f"Comando /ask de {user_info['full_name']} - Foto: {has_photo}, Caption: {has_caption}, {context_info}, Texto: '{message_text}'")
    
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
        
        # Crear mensaje del usuario con contexto completo
        user_message_with_context = f"[Usuario: {user_info['full_name']}]"
        
        # Agregar contexto de respuesta si existe
        if message_context['is_reply']:
            user_message_with_context += f" [Respondiendo a {message_context['reply_to_user']}: '{message_context['reply_to_text']}']"
        
        user_message_with_context += f" {user_message}"
        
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
    
    # Obtener contexto del mensaje
    message_context = get_message_context(update)
    
    context_log = f"imagen con /ask"
    if message_context['is_reply']:
        context_log += f" (respondiendo a {message_context['reply_to_user']})"
    
    logger.info(f"Usuario {user_info['full_name']} (ID: {user_info['id']}) envió una {context_log}")
    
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
        
        logger.info(f"Imagen procesada exitosamente para {user_info['full_name']}")
        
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
        
        logger.info(f"Caption procesado: '{caption}'")
        
        # Crear contexto completo para el mensaje
        text_with_context = f"[Usuario: {user_info['full_name']}]"
        
        # Agregar contexto de respuesta si existe
        if message_context['is_reply']:
            text_with_context += f" [Respondiendo a {message_context['reply_to_user']}: '{message_context['reply_to_text']}']"
        
        text_with_context += f" {caption}"
        
        logger.info(f"Texto con contexto: '{text_with_context}'")
        
        # Crear mensaje para OpenAI con imagen (volvemos al método simple que funcionaba)
        message_content = [
            {
                "type": "text",
                "text": text_with_context
            },
            {
                "type": "image_url",
                "image_url": {
                    "url": image_data
                }
            }
        ]
        
        logger.info("Mensaje multimodal creado para OpenAI")
        
        # Agregar a conversación con contexto (método original)
        conversation_text = f"[Usuario: {user_info['full_name']}] [Imagen enviada]"
        if message_context['is_reply']:
            conversation_text += f" [Respondiendo a {message_context['reply_to_user']}: '{message_context['reply_to_text']}']"
        conversation_text += f" {caption}"
        
        await add_message_to_conversation(user_id, "user", conversation_text)
        
        # Obtener conversación y agregar imagen al último mensaje (método original que funcionaba)
        conversation = await get_user_conversation(user_id)
        conversation[-1]["content"] = message_content
        
        logger.info(f"Conversación preparada con {len(conversation)} mensajes")
        logger.info(f"Último mensaje tiene contenido tipo: {type(conversation[-1]['content'])}")
        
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
    """Manejar imágenes automáticamente - análisis directo"""
    if not update.message:
        return
        
    user_id = update.effective_user.id
    user_info = get_user_info(update.effective_user)
    message_context = get_message_context(update)
    
    # Log de debug para imágenes
    logger.info(f"handle_photo: Usuario {user_info['full_name']} envió una imagen")
    logger.info(f"handle_photo: Caption: '{update.message.caption}'")
    
    # Si la imagen tiene un comando /edit, no procesar aquí
    if update.message.caption and update.message.caption.startswith('/edit'):
        logger.info("handle_photo: Imagen con comando /edit detectada, omitiendo procesamiento automático")
        return
    
    logger.info(f"Usuario {user_info['full_name']} (ID: {user_info['id']}) envió una imagen")
    
    try:
        # Mostrar que está procesando
        await update.message.chat.send_action("typing")
        
        # Obtener la imagen en mejor calidad
        photo = update.message.photo[-1]  # La última es la de mejor calidad
        photo_file = await context.bot.get_file(photo.file_id)
        
        # Procesar imagen
        image_data = await process_image(photo_file)
        
        if not image_data:
            await update.message.reply_text("❌ Error al procesar la imagen. Inténtalo de nuevo.")
            return
        
        logger.info(f"Imagen procesada exitosamente para {user_info['full_name']}")
        
        # Obtener caption si existe
        caption = update.message.caption or "¿Qué ves en esta imagen?"
        
        logger.info(f"Caption: '{caption}'")
        
        # Crear contexto completo para el mensaje
        text_with_context = f"[Usuario: {user_info['full_name']}]"
        
        # Agregar contexto de respuesta si existe
        if message_context['is_reply']:
            text_with_context += f" [Respondiendo a {message_context['reply_to_user']}: '{message_context['reply_to_text']}']"
        
        text_with_context += f" {caption}"
        
        # Crear mensaje para OpenAI con imagen
        message_content = [
            {
                "type": "text",
                "text": text_with_context
            },
            {
                "type": "image_url",
                "image_url": {
                    "url": image_data
                }
            }
        ]
        
        logger.info("Mensaje multimodal creado para OpenAI")
        
        # Agregar a conversación con contexto
        conversation_text = f"[Usuario: {user_info['full_name']}] [Imagen enviada]"
        if message_context['is_reply']:
            conversation_text += f" [Respondiendo a {message_context['reply_to_user']}: '{message_context['reply_to_text']}']"
        conversation_text += f" {caption}"
        
        await add_message_to_conversation(user_id, "user", conversation_text)
        
        # Obtener conversación y agregar imagen al último mensaje
        conversation = await get_user_conversation(user_id)
        conversation[-1]["content"] = message_content
        
        logger.info(f"Conversación preparada con {len(conversation)} mensajes")
        
        # Enviar a OpenAI
        response = await chat_with_openai(conversation)
        
        if response:
            # Agregar respuesta a la conversación
            await add_message_to_conversation(user_id, "assistant", response)
            await update.message.reply_text(f"🖼️ **{response}**")
        else:
            await update.message.reply_text(
                "❌ No pude analizar la imagen. Inténtalo de nuevo."
            )
            
    except Exception as e:
        logger.error(f"Error procesando imagen del usuario {user_info['full_name']}: {e}")
        await update.message.reply_text(
            "❌ Error al procesar la imagen. Asegúrate de enviar una imagen válida."
        )

def main():
    """Función principal"""
    app = ApplicationBuilder().token(TELEGRAM_TOKEN).build()
    
    # Función de debug para todas las fotos
    async def log_all_photos(update: Update, context: ContextTypes.DEFAULT_TYPE):
        if update.message and update.message.photo:
            user_name = update.effective_user.first_name or "Usuario"
            logger.info(f"🔍 DEBUG: Foto recibida de {user_name}")
            logger.info(f"🔍 DEBUG: Caption: '{update.message.caption}'")
            logger.info(f"🔍 DEBUG: Tiene caption con /edit: {bool(update.message.caption and '/edit' in update.message.caption)}")
    
    # Handler de debug con máxima prioridad
    app.add_handler(MessageHandler(filters.PHOTO, log_all_photos), group=0)
    
    # Comandos básicos
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("nueva", new_conversation))
    app.add_handler(CommandHandler("ask", ask_command))
    app.add_handler(CommandHandler("imagen", imagen_command))
    app.add_handler(CommandHandler("edit", edit_command))
    app.add_handler(CommandHandler("perfil", profile_command))
    
    # Manejadores específicos para fotos con comandos en caption (grupo 1)
    app.add_handler(MessageHandler(filters.PHOTO & filters.CAPTION & filters.Regex(r'^/edit'), edit_command), group=1)
    app.add_handler(MessageHandler(filters.PHOTO & filters.CAPTION & filters.Regex(r'^/ask'), ask_command), group=1)
    
    # Manejador para todas las imágenes sin comandos específicos (grupo 2, menor prioridad)
    app.add_handler(MessageHandler(filters.PHOTO, handle_photo), group=2)
    
    logger.info("🚀 Bot Cummersin iniciado con handlers de debug")
    print("Bot Cummersin ejecutandose con logging mejorado...")
    
    app.run_polling()

if __name__ == "__main__":
    main()
