import os
import logging
from datetime import datetime, timedelta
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

# DEBUG: Mostrar el valor crudo antes de limpiar (solo si existe)
if OPENAI_API_KEY:
    logger.info(f"OPENAI_API_KEY raw: '{OPENAI_API_KEY}'")

# Limpiar API key ANTES de validación (Railway bug: agrega espacios y = extra)
if OPENAI_API_KEY:
    # Remover espacios al inicio y final
    OPENAI_API_KEY = OPENAI_API_KEY.strip()
    # Remover = al inicio si existe
    if OPENAI_API_KEY.startswith("="):
        OPENAI_API_KEY = OPENAI_API_KEY[1:]
        logger.info("✅ Corregido: Railway agregó un '=' extra, removido automáticamente")
    logger.info(f"OPENAI_API_KEY después de limpiar: '{OPENAI_API_KEY[:15]}...'")

# Validación temprana (después de limpiar)
if not TELEGRAM_TOKEN:
    raise ValueError("Falta TELEGRAM_TOKEN")
if not OPENAI_API_KEY:
    logger.warning("OPENAI_API_KEY no configurada - modo de prueba activado")
    OPENAI_API_KEY = "demo-key"  # Clave temporal para evitar errores
elif not OPENAI_API_KEY.startswith("sk-"):
    logger.warning(f"OPENAI_API_KEY no es válida (no empieza con 'sk-'): '{OPENAI_API_KEY[:20]}...'")
    logger.info("💡 Tip: Verifica la configuración en Railway")
    OPENAI_API_KEY = "demo-key"  # Clave temporal
else:
    logger.info("✅ OPENAI_API_KEY válida y lista para usar")

logger.info(f"API Key configurada: {OPENAI_API_KEY[:12]}...{OPENAI_API_KEY[-4:]}")

# Inicializar cliente de OpenAI
openai_available = False
client = None

# Probar OpenAI (después de limpiar la API key)
if OPENAI_API_KEY and OPENAI_API_KEY != "demo-key" and OPENAI_API_KEY.startswith("sk-"):
    try:
        client = OpenAI(api_key=OPENAI_API_KEY)
        openai_available = True
        logger.info("🎉 Cliente OpenAI inicializado correctamente con créditos pagados")
    except Exception as e:
        logger.warning(f"No se pudo inicializar OpenAI: {e}")

# Si no hay OpenAI disponible
if not openai_available:
    logger.warning("OpenAI no disponible - solo análisis local funcionará")

# Almacenar mensajes en memoria con metadata
chat_messages = {}
MAX_MESSAGES_PER_CHAT = 100  # Límite aumentado
MAX_WORDS_PER_ANALYSIS = 5000  # Límite de palabras para análisis

def resumir_con_openai(mensajes, personalidad="sarcastico", longitud="medio"):
    """
    Función principal usando OpenAI GPT
    """
    try:
        if not openai_available or not client:
            return None
            
        # Preparar mensajes para el chat
        if isinstance(mensajes[0], dict):
            # Si son objetos con metadata, incluir mensajes del bot para mantener contexto
            texto_conversacion = "\n".join([
                f"[{msg['timestamp'].strftime('%H:%M')}] {msg['user']}: {msg['text']}" 
                for msg in mensajes[-30:]
            ])
        else:
            # Si son solo strings
            texto_conversacion = "\n".join(mensajes[-30:])
        
        # Personalidades disponibles
        personalidades = {
            "sarcastico": "Eres un asistente sarcástico y cínico especializado en resumir conversaciones de Telegram. "
                         "Usa humor mordaz, ironía sutil y comentarios sarcásticos cuando sea apropiado. "
                         "Proporciona resúmenes informativos pero con un toque de sarcasmo inteligente. "
                         "No seas cruel, solo ingeniosamente sarcástico.",
            "casual": "Eres un asistente amigable y relajado especializado en resumir conversaciones de Telegram. "
                     "Usa un tono conversacional, natural y cercano, como si fueras un amigo. "
                     "Proporciona resúmenes informativos con un toque de humor ligero y comentarios ocasionales. "
                     "Mantén un balance entre profesional y divertido.",
            "normal": "Eres un experto asistente especializado en resumir conversaciones de Telegram. "
                     "Proporciona resúmenes claros, informativos y bien estructurados en español.",
            "dramatico": "Eres un asistente dramático que convierte todo en una telenovela. "
                        "Exagera los eventos y añade suspense a los resúmenes."
        }
        
        # Configuraciones de longitud
        longitudes = {
            "corto": {
                "max_tokens": 200,
                "instruccion": "Haz un resumen muy breve y conciso, máximo 3-4 oraciones. Ve directo al grano."
            },
            "medio": {
                "max_tokens": 350,
                "instruccion": "Haz un resumen equilibrado que capture los puntos principales sin ser demasiado extenso."
            },
            "largo": {
                "max_tokens": 600,
                "instruccion": "Haz un resumen detallado que cubra todos los temas importantes y proporcione contexto completo."
            }
        }
        
        config_longitud = longitudes.get(longitud, longitudes["medio"])
        system_prompt = personalidades.get(personalidad, personalidades["sarcastico"])
        system_prompt += f" {config_longitud['instruccion']}"
        
        response = client.chat.completions.create(
            model="gpt-4o-mini",  # Modelo económico pero muy bueno
            messages=[
                {
                    "role": "system", 
                    "content": system_prompt
                },
                {
                    "role": "user", 
                    "content": f"Resume esta conversación de Telegram con tu estilo característico:\n\n{texto_conversacion}"
                }
            ],
            temperature=0.7,  # Más creatividad para el sarcasmo
            max_tokens=config_longitud["max_tokens"],
        )
        
        resumen = response.choices[0].message.content.strip()
        logger.info("Resumen generado exitosamente con OpenAI")
        return resumen
            
    except Exception as e:
        logger.exception("Error al usar OpenAI")
        return None

def filtrar_mensajes_por_periodo(mensajes, horas=None, dias=None):
    """
    Filtra mensajes por periodo de tiempo
    """
    if not horas and not dias:
        return mensajes
    
    ahora = datetime.now()
    if horas:
        limite = ahora - timedelta(hours=horas)
    elif dias:
        limite = ahora - timedelta(days=dias)
    
    if isinstance(mensajes[0], dict):
        return [msg for msg in mensajes if msg['timestamp'] >= limite]
    else:
        # Si no hay timestamps, devolver todos
        return mensajes

def filtrar_mensajes_por_tema(mensajes, tema_palabras):
    """
    Filtra mensajes que contengan palabras clave del tema
    """
    if not tema_palabras:
        return mensajes
    
    tema_palabras_lower = [palabra.lower() for palabra in tema_palabras]
    mensajes_filtrados = []
    
    for msg in mensajes:
        texto = msg['text'].lower() if isinstance(msg, dict) else msg.lower()
        if any(palabra in texto for palabra in tema_palabras_lower):
            mensajes_filtrados.append(msg)
    
    return mensajes_filtrados

def contar_palabras_totales(mensajes):
    """
    Cuenta el total de palabras en los mensajes
    """
    total = 0
    for msg in mensajes:
        texto = msg['text'] if isinstance(msg, dict) else msg
        total += len(texto.split())
    return total

async def almacenar_respuesta_bot(chat_id, texto, context):
    """
    Almacena las respuestas del bot para mantener el contexto completo
    """
    if chat_id not in chat_messages:
        chat_messages[chat_id] = []
    
    # Crear objeto mensaje del bot con metadata
    bot_info = await context.bot.get_me()
    mensaje_bot = {
        'text': texto,
        'timestamp': datetime.now(),
        'user': bot_info.first_name or "Bot",
        'user_id': bot_info.id,
        'message_id': 0,  # Los mensajes del bot no tienen ID real aquí
        'is_bot': True
    }
    
    chat_messages[chat_id].append(mensaje_bot)
    
    # Verificar límites después de agregar respuesta del bot
    total_palabras = contar_palabras_totales(chat_messages[chat_id])
    if total_palabras > MAX_WORDS_PER_ANALYSIS:
        while total_palabras > MAX_WORDS_PER_ANALYSIS and len(chat_messages[chat_id]) > 10:
            chat_messages[chat_id].pop(0)
            total_palabras = contar_palabras_totales(chat_messages[chat_id])
    
    logger.debug(f"Respuesta del bot almacenada en chat {chat_id}")

async def enviar_y_almacenar(update, context, mensaje):
    """
    Función helper para enviar mensaje y almacenarlo automáticamente
    """
    chat_id = update.effective_chat.id
    await update.effective_chat.send_message(mensaje)
    await almacenar_respuesta_bot(chat_id, mensaje, context)

async def show_filter_guide(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Mostrar guía detallada de filtros con ejemplos prácticos"""
    guia_msg = (
        "🔍 **Guía Completa de Filtros** (para usuarios curiosos)\n\n"
        
        "⏰ **FILTROS DE TIEMPO**\n"
        "Buscan mensajes en un período específico:\n\n"
        
        "📌 **Por horas:**\n"
        "• `/resumen --horas 1` → Última hora\n"
        "• `/resumen --horas 12` → Últimas 12 horas\n\n"
        
        "📌 **Por días:**\n"
        "• `/resumen --dias 1` → Último día completo\n"
        "• `/resumen --dias 7` → Última semana\n\n"
        
        "🎯 **FILTROS DE TEMA**\n"
        "Buscan mensajes que contengan palabras específicas:\n\n"
        
        "• `/resumen --tema python` → Solo mensajes sobre Python\n"
        "• `/resumen --tema trabajo` → Solo sobre trabajo\n"
        "• `/resumen --tema trabajo proyecto meeting` → Cualquiera de estas\n"
        "• `/resumen --tema error bug problema` → Problemas técnicos\n\n"
        
        "🎭 **FILTROS DE PERSONALIDAD**\n"
        "Cambian el estilo del resumen:\n\n"
        
        "📌 **Estilos disponibles:**\n"
        "• `--personalidad casual` → Amigable y equilibrado (defecto)\n"
        "• `--personalidad sarcastico` → Divertido con ironía\n"
        "• `--personalidad normal` → Serio y profesional\n"
        "• `--personalidad dramatico` → Estilo telenovela\n\n"
        
        "📏 **FILTROS DE LONGITUD**\n"
        "Controlan qué tan extenso es el resumen:\n\n"
        
        "📌 **Longitudes disponibles:**\n"
        "• `--longitud corto` → Breve y directo (3-4 oraciones)\n"
        "• `--longitud medio` → Equilibrado y completo (defecto)\n"
        "• `--longitud largo` → Detallado con contexto completo\n\n"
    )
    
    await enviar_y_almacenar(update, context, guia_msg)
    
    ejemplos_msg = (
        "🚀 **COMBINACIONES AVANZADAS**\n"
        "Combina filtros para resultados súper específicos:\n\n"
        
        "📌 **Trabajo reciente:**\n"
        "• `/resumen --horas 8 --tema trabajo proyecto`\n"
        "• `/resumen --dias 1 --tema meeting reunion --personalidad normal`\n\n"
        
        "📌 **Problemas técnicos:**\n"
        "• `/resumen --tema error bug problema --personalidad casual`\n"
        "• `/resumen --horas 12 --tema codigo python --personalidad sarcastico`\n\n"
        
        "📌 **Conversaciones específicas:**\n"
        "• `/resumen --dias 2 --tema amor relacion --personalidad dramatico`\n"
        "• `/resumen --horas 6 --tema comida pizza --personalidad casual`\n\n"
        
        "📌 **Control de longitud:**\n"
        "• `/resumen --longitud corto` → Resumen rápido\n"
        "• `/resumen --tema trabajo --longitud largo` → Análisis detallado\n"
        "• `/resumen --horas 4 --longitud medio --personalidad casual` → Completo\n\n"
        
        "💡 **TIPS IMPORTANTES:**\n"
        "• Los filtros de tiempo buscan CUÁNDO se enviaron los mensajes\n"
        "• Los filtros de tema buscan CONTENIDO de los mensajes\n"
        "• Se pueden combinar todos los filtros juntos\n"
        "• Si no encuentra nada, te lo dirá claramente\n"
        "• Los filtros NO distinguen mayúsculas/minúsculas\n\n"
        
        "🎯 **ORDEN DE PARÁMETROS:**\n"
        "No importa el orden, estos son equivalentes:\n"
        "• `/resumen --horas 2 --tema python --personalidad casual`\n"
        "• `/resumen --personalidad casual --tema python --horas 2`\n"
        "• `/resumen --tema python --personalidad casual --horas 2`\n\n"
        
        "🔥 **ATAJOS RÁPIDOS:**\n"
        "• `-h` en lugar de `--horas`\n"
        "• `-d` en lugar de `--dias`\n"
        "• `-t` en lugar de `--tema`\n"
        "• `-p` en lugar de `--personalidad`\n"
        "• `-l` en lugar de `--longitud`\n\n"
        
        "**Ejemplo:** `/resumen -h 4 -t trabajo -p sarcastico -l corto`\n\n"
        
        "💬 Ahora ya no tienes excusa para no saber usar los filtros. ¡A experimentar! 🧪"
    )
    
    await enviar_y_almacenar(update, context, ejemplos_msg)




async def almacenar_mensaje(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.message and update.message.text:
        chat_id = update.effective_chat.id
        if chat_id not in chat_messages:
            chat_messages[chat_id] = []
        
        # Limitar según número de mensajes Y palabras totales
        if len(chat_messages[chat_id]) >= MAX_MESSAGES_PER_CHAT:
            # Mantener últimos mensajes que no excedan el límite de palabras
            mensajes_recientes = chat_messages[chat_id][-int(MAX_MESSAGES_PER_CHAT * 0.8):]
            chat_messages[chat_id] = mensajes_recientes
        
        # Crear objeto mensaje con metadata
        mensaje_obj = {
            'text': update.message.text,
            'timestamp': datetime.now(),
            'user': update.effective_user.first_name or update.effective_user.username or "Anónimo",
            'user_id': update.effective_user.id,
            'message_id': update.message.message_id,
            'is_bot': update.effective_user.is_bot if update.effective_user else False
        }
            
        chat_messages[chat_id].append(mensaje_obj)
        
        # Verificar límite de palabras
        total_palabras = contar_palabras_totales(chat_messages[chat_id])
        if total_palabras > MAX_WORDS_PER_ANALYSIS:
            # Reducir mensajes hasta estar dentro del límite
            while total_palabras > MAX_WORDS_PER_ANALYSIS and len(chat_messages[chat_id]) > 10:
                chat_messages[chat_id].pop(0)  # Remover el más antiguo
                total_palabras = contar_palabras_totales(chat_messages[chat_id])
        
        logger.info(f"Mensaje almacenado en chat {chat_id}. Total: {len(chat_messages[chat_id])} mensajes, {total_palabras} palabras")
        logger.debug(f"Mensaje: {update.message.text}")

async def resumir(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    mensajes = chat_messages.get(chat_id, [])

    # Parsear argumentos del comando
    args = context.args if context.args else []
    horas = None
    dias = None
    tema_palabras = []
    personalidad = "casual"  # Por defecto más balanceado
    longitud = "medio"  # Por defecto equilibrado para no abrumar
    
    # Procesar argumentos
    i = 0
    while i < len(args):
        arg = args[i].lower()
        if arg in ['--horas', '-h'] and i + 1 < len(args):
            try:
                horas = int(args[i + 1])
                i += 2
            except ValueError:
                await enviar_y_almacenar(update, context, "🙄 *Suspiro...* ¿En serio? El número de horas debe ser un número entero. ¿Necesitas clases de matemáticas?\n\n💡 **Ejemplo correcto:** `/resumen --horas 2`")
                return
        elif arg in ['--dias', '-d'] and i + 1 < len(args):
            try:
                dias = int(args[i + 1])
                i += 2
            except ValueError:
                await enviar_y_almacenar(update, context, "😒 Ay, por favor... Los días también son números enteros. Sorprendente, ¿verdad?\n\n💡 **Ejemplo correcto:** `/resumen --dias 3`")
                return
        elif arg in ['--tema', '-t'] and i + 1 < len(args):
            # Recoger todas las palabras del tema hasta el siguiente parámetro
            i += 1
            while i < len(args) and not args[i].startswith('-'):
                tema_palabras.append(args[i])
                i += 1
        elif arg in ['--personalidad', '-p'] and i + 1 < len(args):
            personalidad = args[i + 1].lower()
            if personalidad not in ['sarcastico', 'casual', 'normal', 'dramatico']:
                personalidad = 'casual'
            i += 2
        elif arg in ['--longitud', '-l'] and i + 1 < len(args):
            longitud = args[i + 1].lower()
            if longitud not in ['corto', 'medio', 'largo']:
                longitud = 'medio'
            i += 2
        else:
            i += 1

    logger.info(f"Resumen solicitado - Chat: {chat_id}, Mensajes: {len(mensajes)}, Horas: {horas}, Días: {dias}, Tema: {tema_palabras}, Personalidad: {personalidad}, Longitud: {longitud}")

    if not mensajes:
        await enviar_y_almacenar(update, context,
            "🤷‍♂️ *Oh, vaya sorpresa...* No hay mensajes que resumir.\n\n"
            "💡 **Protip para genios:** El bot solo resume mensajes enviados después de estar activo.\n"
            "Escribe algo interesante (si es posible) y luego usa `/resumen` nuevamente.\n\n"
            "📚 **Comandos avanzados que probablemente no usarás:**\n"
            "`/resumen --horas 2` - Últimas 2 horas\n"
            "`/resumen --dias 1` - Último día\n"
            "`/resumen --tema python bot` - Solo mensajes sobre Python y bot\n"
            "`/resumen --personalidad casual` - Relajado pero útil\n"
            "`/resumen --personalidad normal` - Sin sarcasmo (aburrido)\n"
            "`/resumen --longitud corto` - Resumen breve y directo\n\n"
            "💡 **¿No sabes usar los filtros?** Usa `/filtros` para ver la guía completa con ejemplos."
        )
        return

    # Aplicar filtros
    mensajes_filtrados = mensajes.copy()
    
    # Filtrar por tiempo
    if horas or dias:
        mensajes_filtrados = filtrar_mensajes_por_periodo(mensajes_filtrados, horas, dias)
        if not mensajes_filtrados:
            periodo = f"{horas} horas" if horas else f"{dias} días"
            await enviar_y_almacenar(update, context,
                f"🕰️ *Qué lástima...* No hay mensajes en las últimas {periodo}.\n\n"
                "¿Tal vez deberías escribir algo de vez en cuando? 🤔"
            )
            return
    
    # Filtrar por tema
    if tema_palabras:
        mensajes_filtrados = filtrar_mensajes_por_tema(mensajes_filtrados, tema_palabras)
        if not mensajes_filtrados:
            tema_str = ', '.join(tema_palabras)
            await enviar_y_almacenar(update, context,
                f"🔍 *Búsqueda infructuosa...* No encontré mensajes sobre '{tema_str}'.\n\n"
                "💡 Tal vez deberías hablar de temas más interesantes... o escribir correctamente. 🤷‍♂️\n\n"
                "💡 **¿No sabes usar los filtros?** Usa `/filtros` para ver ejemplos."
            )
            return

    # Contar palabras totales
    total_palabras = contar_palabras_totales(mensajes_filtrados)
    
    # Mostrar estadísticas si se aplicaron filtros
    if len(mensajes_filtrados) != len(mensajes) or longitud != "medio" or personalidad != "casual":
        stats_msg = f"📊 **Filtros aplicados:** {len(mensajes_filtrados)}/{len(mensajes)} mensajes, ~{total_palabras} palabras"
        if horas:
            stats_msg += f", últimas {horas}h"
        if dias:
            stats_msg += f", últimos {dias}d"
        if tema_palabras:
            stats_msg += f", tema: {', '.join(tema_palabras)}"
        if personalidad != "casual":
            stats_msg += f", estilo: {personalidad}"
        if longitud != "medio":
            stats_msg += f", longitud: {longitud}"
        await enviar_y_almacenar(update, context, stats_msg)

    # Intentar con OpenAI
    if openai_available:
        try:
            logger.info(f"Intentando con OpenAI: {len(mensajes_filtrados[-30:])} mensajes")
            await update.effective_chat.send_message("🔄 Generando resumen con OpenAI GPT-4o-mini...")
            
            resumen = resumir_con_openai(mensajes_filtrados, personalidad, longitud)
            
            if resumen:
                await enviar_y_almacenar(update, context, f"📝 *Resumen del chat (OpenAI GPT-4o-mini):*\n\n{resumen}")
                logger.info("Resumen generado con OpenAI exitosamente")
                return
            else:
                logger.warning("OpenAI falló, usando análisis local")
                
        except Exception as e:
            logger.warning(f"OpenAI falló: {e}")

    # Si OpenAI no está disponible o falló
    if not openai_available:
        await update.effective_chat.send_message(
            "❌ **API de OpenAI no configurada**\n\n"
            "🔧 **Para usar el bot necesitas:**\n"
            "• Configurar OPENAI_API_KEY en las variables de entorno\n"
            "• Tener créditos disponibles en tu cuenta de OpenAI\n\n"
            "💡 **Mientras tanto, aquí tienes un análisis básico:**"
        )
    else:
        await update.effective_chat.send_message(
            "⚠️ **La API de OpenAI falló temporalmente**\n\n"
            "🔄 **Posibles causas:**\n"
            "• Problema temporal de conectividad\n"
            "• Límites de uso alcanzados\n"
            "• Créditos agotados\n\n"
            "💡 **Reinténtalo en unos minutos**"
        )

    # Error final - OpenAI no disponible
    logger.warning("OpenAI no disponible - no hay fallback local")
    await update.effective_chat.send_message(
        "❌ **Servicio temporalmente no disponible**\n\n"
        "🔄 Por favor, inténtalo de nuevo en unos minutos.\n"
        "⚡ El bot solo usa OpenAI para garantizar la mejor calidad."
    )



async def clear_cache(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Comando para limpiar el caché de mensajes"""
    chat_id = update.effective_chat.id
    
    if chat_id in chat_messages:
        count = len(chat_messages[chat_id])
        total_palabras = contar_palabras_totales(chat_messages[chat_id])
        del chat_messages[chat_id]
        
        await enviar_y_almacenar(update, context,
            f"🗑️ **Caché limpiado exitosamente**\n\n"
            f"📊 Se eliminaron {count} mensajes ({total_palabras} palabras)\n"
            f"💡 El bot empezará a recordar mensajes nuevos desde ahora.\n\n"
            f"💬 Borrar el pasado no resuelve todos los problemas, pero es un buen comienzo. 🤷‍♂️"
        )
        logger.info(f"Caché limpiado para chat {chat_id}: {count} mensajes eliminados")
    else:
        await enviar_y_almacenar(update, context,
            "🤷‍♂️ **No hay nada que limpiar**\n\n"
            "El caché ya está vacío. ¿Intentas limpiar algo que no existe? Qué filosófico... 🧐"
        )

async def show_stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Mostrar estadísticas detalladas del chat"""
    chat_id = update.effective_chat.id
    mensajes = chat_messages.get(chat_id, [])
    
    if not mensajes:
        await update.effective_chat.send_message(
            "📊 **Estadísticas del chat**\n\n"
            "❌ No hay datos para mostrar.\n"
            "💡 Envía algunos mensajes para generar estadísticas interesantes.\n\n"
            "*Nota sarcástica:* Es difícil hacer estadísticas de la nada... 📈📉"
        )
        return
    
    # Calcular estadísticas
    total_mensajes = len(mensajes)
    total_palabras = contar_palabras_totales(mensajes)
    promedio_palabras = total_palabras // total_mensajes if total_mensajes > 0 else 0
    
    # Tiempo de actividad
    primer_mensaje = mensajes[0]['timestamp'] if isinstance(mensajes[0], dict) else None
    ultimo_mensaje = mensajes[-1]['timestamp'] if isinstance(mensajes[-1], dict) else None
    
    # Usuarios más activos
    if isinstance(mensajes[0], dict):
        usuarios_stats = {}
        for msg in mensajes:
            user = msg['user']
            if user not in usuarios_stats:
                usuarios_stats[user] = {'mensajes': 0, 'palabras': 0}
            usuarios_stats[user]['mensajes'] += 1
            usuarios_stats[user]['palabras'] += len(msg['text'].split())
        
        usuarios_activos = sorted(usuarios_stats.items(), key=lambda x: x[1]['mensajes'], reverse=True)[:5]
    else:
        usuarios_activos = [("Usuario desconocido", {"mensajes": total_mensajes, "palabras": total_palabras})]
    
    # Construir mensaje de estadísticas
    stats_msg = f"📊 **Estadísticas del chat** (preparate para datos fascinantes)\n\n"
    
    stats_msg += f"📝 **Mensajes totales:** {total_mensajes}\n"
    stats_msg += f"📄 **Palabras totales:** {total_palabras:,}\n"
    stats_msg += f"📏 **Promedio palabras/mensaje:** {promedio_palabras}\n"
    stats_msg += f"💾 **Uso de memoria:** ~{total_palabras * 6} bytes\n\n"
    
    if primer_mensaje and ultimo_mensaje:
        actividad_horas = (ultimo_mensaje - primer_mensaje).total_seconds() / 3600
        if actividad_horas > 24:
            stats_msg += f"⏰ **Período de actividad:** {actividad_horas/24:.1f} días\n"
        else:
            stats_msg += f"⏰ **Período de actividad:** {actividad_horas:.1f} horas\n"
        
        if actividad_horas > 0:
            frecuencia = total_mensajes / actividad_horas
            stats_msg += f"📈 **Frecuencia:** {frecuencia:.1f} mensajes/hora\n\n"
    
    stats_msg += "👥 **Top usuarios más habladores:**\n"
    for i, (user, data) in enumerate(usuarios_activos[:3], 1):
        emoji = ["🥇", "🥈", "🥉"][i-1] if i <= 3 else f"{i}."
        porcentaje = (data['mensajes'] / total_mensajes) * 100
        stats_msg += f"{emoji} {user}: {data['mensajes']} mensajes ({porcentaje:.1f}%)\n"
    
    # Límites y capacidad
    stats_msg += f"\n⚙️ **Configuración:**\n"
    stats_msg += f"• Límite mensajes: {MAX_MESSAGES_PER_CHAT}\n"
    stats_msg += f"• Límite palabras: {MAX_WORDS_PER_ANALYSIS:,}\n"
    stats_msg += f"• Capacidad restante: {MAX_MESSAGES_PER_CHAT - total_mensajes} mensajes\n"
    
    if total_mensajes >= MAX_MESSAGES_PER_CHAT * 0.8:
        stats_msg += "\n⚠️ **Advertencia:** Acercándose al límite de mensajes. Los más antiguos se eliminarán automáticamente."
    
    await update.effective_chat.send_message(stats_msg)

async def show_help(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Mostrar ayuda detallada"""
    help_msg = (
        "🤖 **Manual del Bot Sarcástico de Resúmenes** (porque alguien lo pidió)\n\n"
        
        "📝 **Comandos básicos:**\n"
        "• `/start` - Mensaje de bienvenida\n"
        "• `/resumen` - Resumen básico (modo casual por defecto)\n"
        "• `/help` - Esta ayuda que estás leyendo\n\n"
        
        "🔧 **Comandos avanzados:**\n"
        "• `/resumen --horas 2` - Últimas 2 horas\n"
        "• `/resumen --dias 1` - Último día\n"
        "• `/resumen --tema python bot` - Solo sobre Python y bot\n"
        "• `/resumen --personalidad sarcastico` - Con sarcasmo divertido\n"
        "• `/resumen --personalidad casual` - Relajado pero útil\n"
        "• `/resumen --personalidad normal` - Sin sarcasmo (aburrido)\n"
        "• `/resumen --personalidad dramatico` - Estilo telenovela\n"
        "• `/resumen --longitud corto` - Resumen breve y directo\n"
        "• `/resumen --longitud largo` - Análisis detallado completo\n\n"
        
        "📊 **Gestión:**\n"
        "• `/stats` - Estadísticas detalladas del chat\n"
        "• `/clear` - Limpiar caché de mensajes\n"
        "• `/test` - Probar conexión OpenAI\n"
        "• `/status` - Ver mensajes almacenados\n"
        "• `/filtros` - Guía completa de filtros con ejemplos\n\n"
        
        "🎯 **Combinaciones útiles:**\n"
        "• `/resumen --horas 4 --tema trabajo` - Últimas 4h sobre trabajo\n"
        "• `/resumen --dias 2 --personalidad casual` - Relajado de 2 días\n"
        "• `/resumen --personalidad dramatico --tema amor` - Drama romántico\n"
        "• `/resumen --longitud corto --tema error` - Problemas resumidos\n"
        "• `/resumen --longitud largo --personalidad normal` - Análisis completo\n\n"
        
        "⚙️ **Límites técnicos:**\n"
        f"• Máximo mensajes: {MAX_MESSAGES_PER_CHAT}\n"
        f"• Máximo palabras: {MAX_WORDS_PER_ANALYSIS:,}\n"
        "• Los mensajes más antiguos se eliminan automáticamente\n\n"
        
        "🧠 **Modelos de IA:**\n"
        "1. **OpenAI GPT-4o-mini** (principal, con tus créditos)\n"
        "2. **Análisis local inteligente** (siempre disponible)\n\n"
        
        "💡 **Tips pro:**\n"
        "• El bot solo recuerda mensajes enviados después de estar activo\n"
        "• Los filtros de tiempo se basan en cuando se enviaron los mensajes\n"
        "• El modo sarcástico es más divertido (obviamente)\n"
        "• Usa `/clear` si quieres empezar de cero\n"
        "• Si OpenAI no funciona, se usa análisis local automáticamente\n\n"
        
        "*Comentario final:* Si llegaste hasta aquí leyendo, felicidades por tu dedicación. 👏"
    )
    
    await update.effective_chat.send_message(help_msg)

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if openai_available:
        estado_ia = "🎉 OpenAI GPT con créditos disponible (Premium)"
    else:
        estado_ia = "❌ OpenAI no configurado - solo análisis básico"
    
    # Estadísticas del chat actual
    chat_id = update.effective_chat.id
    mensajes = chat_messages.get(chat_id, [])
    stats_texto = ""
    if mensajes:
        total_palabras = contar_palabras_totales(mensajes)
        stats_texto = f"\n📊 **Este chat:** {len(mensajes)} mensajes, ~{total_palabras} palabras almacenadas"
    
    await update.effective_chat.send_message(
        f"¡Hola! Soy tu bot de resúmenes con personalidad 🤖✨\n\n"
        f"📊 *Estado actual:* {estado_ia}{stats_texto}\n\n"
        "📝 **Comandos rápidos:**\n"
        "• `/resumen` - Resumen casual medio (equilibrado por defecto)\n"
        "• `/resumen --personalidad sarcastico` - Divertido con sarcasmo\n"
        "• `/resumen --personalidad normal` - Resumen serio (aburrido)\n"
        "• `/resumen --longitud corto` - Resumen breve y directo\n"
        "• `/help` - Manual completo con todos los trucos\n"
        "• `/stats` - Estadísticas detalladas del chat\n"
        "• `/clear` - Limpiar memoria\n\n"
        "🎯 **Filtros avanzados:**\n"
        "• `/resumen --horas 2` - Solo últimas 2 horas\n"
        "• `/resumen --tema python` - Solo mensajes sobre Python\n"
        "• `/filtros` - Ver guía completa con ejemplos\n\n"
        "🧠 **Powered by:** OpenAI GPT-4o-mini (con tus créditos)\n\n"
        "💡 *Nota:* Solo recuerdo mensajes enviados después de estar activo.\n"
        # "*Comentario sarcástico opcional incluido sin costo extra.* 😏"
    )

async def test_models(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Comando para probar el modelo disponible"""
    chat_id = update.effective_chat.id
    mensajes = chat_messages.get(chat_id, [])
    
    if not mensajes:
        await update.effective_chat.send_message(
            "❌ No hay mensajes para probar. Envía algunos mensajes primero."
        )
        return
    
    await update.effective_chat.send_message("🧪 **Probando modelos disponibles...**")
    
    # Probar OpenAI si está disponible
    if openai_available:
        await update.effective_chat.send_message("🔄 Probando OpenAI GPT-4o-mini...")
        resumen_openai = resumir_con_openai(mensajes, "sarcastico", "medio")
        
        if resumen_openai:
            await update.effective_chat.send_message(f"🤖 **OpenAI GPT-4o-mini:**\n{resumen_openai}")
        else:
            await update.effective_chat.send_message("❌ OpenAI falló temporalmente")
    else:
        await update.effective_chat.send_message("❌ OpenAI no configurado")
    
    # Mostrar estado simplificado
    await update.effective_chat.send_message(
        "� **Sistema simplificado:**\n"
        "• Solo OpenAI GPT-4o-mini\n"
        "• Sin análisis local\n"
        "• Máxima calidad garantizada"
    )
    
    await update.effective_chat.send_message(
        "✅ **Prueba completada**\n\n"
        "💡 **Tip:** El comando `/resumen` usa automáticamente el mejor modelo disponible."
    )

async def status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    mensajes = chat_messages.get(chat_id, [])
    count = len(mensajes)
    
    if count == 0:
        await update.effective_chat.send_message(
            "📊 **Estado del chat**\n\n"
            "❌ No tengo mensajes almacenados en este chat.\n\n"
            "💡 **Para empezar:**\n"
            "• Envía algunos mensajes\n"
            "• Usa `/resumen` para generar resúmenes\n"
            "• Usa `/help` para ver todos los comandos\n\n"
            "*Comentario obvio:* Es difícil resumir el vacío existencial... 🕳️"
        )
    else:
        total_palabras = contar_palabras_totales(mensajes)
        porcentaje_mensajes = (count / MAX_MESSAGES_PER_CHAT) * 100
        porcentaje_palabras = (total_palabras / MAX_WORDS_PER_ANALYSIS) * 100
        
        # Información de tiempo si está disponible
        tiempo_info = ""
        if isinstance(mensajes[0], dict):
            primer_msg = mensajes[0]['timestamp']
            ultimo_msg = mensajes[-1]['timestamp']
            duracion = ultimo_msg - primer_msg
            
            if duracion.days > 0:
                tiempo_info = f"📅 **Período:** {duracion.days} días\n"
            else:
                horas = duracion.seconds // 3600
                minutos = (duracion.seconds % 3600) // 60
                tiempo_info = f"⏰ **Período:** {horas}h {minutos}m\n"
        
        await update.effective_chat.send_message(
            f"📊 **Estado del chat**\n\n"
            f"📝 **Mensajes:** {count}/{MAX_MESSAGES_PER_CHAT} ({porcentaje_mensajes:.1f}%)\n"
            f"📄 **Palabras:** {total_palabras:,}/{MAX_WORDS_PER_ANALYSIS:,} ({porcentaje_palabras:.1f}%)\n"
            f"{tiempo_info}\n"
            f"✅ **Estado:** Listo para generar resúmenes\n\n"
            f"🎯 **Comandos útiles:**\n"
            f"• `/resumen` - Resumen completo\n"
            f"• `/resumen --horas 1` - Solo última hora\n"
            f"• `/stats` - Estadísticas detalladas\n"
            f"• `/clear` - Limpiar memoria\n\n"
            f"*Tip sarcástico:* Más mensajes = resúmenes más interesantes. Sorprendente, ¿verdad? 📈"
        )

def main():
    app = ApplicationBuilder().token(TELEGRAM_TOKEN).build()

    # Comandos principales
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("resumen", resumir))
    app.add_handler(CommandHandler("resume", resumir))  # Alias en inglés
    
    # Comandos de gestión
    app.add_handler(CommandHandler("status", status))   # Estado del chat
    app.add_handler(CommandHandler("stats", show_stats))  # Estadísticas detalladas
    app.add_handler(CommandHandler("clear", clear_cache))  # Limpiar caché
    app.add_handler(CommandHandler("help", show_help))    # Ayuda completa
    app.add_handler(CommandHandler("test", test_models))  # Probar modelos
    app.add_handler(CommandHandler("filtros", show_filter_guide))  # Guía de filtros
    
    # Capturar mensajes de texto (excluyendo comandos) - incluye mensajes del bot
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, almacenar_mensaje))

    logger.info("🤖 Bot de resúmenes con personalidad iniciado")
    logger.info(f"📊 Límites: {MAX_MESSAGES_PER_CHAT} mensajes, {MAX_WORDS_PER_ANALYSIS:,} palabras")
    logger.info("🎭 Personalidad por defecto: Sarcástico")
    print("Bot corriendo con nuevas funcionalidades...")
    app.run_polling()

if __name__ == "__main__":
    main()
