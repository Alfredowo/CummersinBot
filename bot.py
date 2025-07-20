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
    Función principal usando OpenAI GPT con sistema de ponderación
    """
    try:
        if not openai_available or not client:
            return None
            
        # Preparar mensajes para el chat con ponderación
        if isinstance(mensajes[0], dict):
            # Separar mensajes de usuarios y del bot para aplicar ponderación
            mensajes_usuarios = []
            mensajes_bot = []
            
            for msg in mensajes[-30:]:
                timestamp_str = msg['timestamp'].strftime('%H:%M')
                mensaje_formateado = f"[{timestamp_str}] {msg['user']}: {msg['text']}"
                
                if msg.get('is_bot', False):
                    mensajes_bot.append(mensaje_formateado)
                else:
                    mensajes_usuarios.append(mensaje_formateado)
            
            # Construir texto con ponderación: más énfasis en usuarios
            texto_conversacion_partes = []
            
            # Agregar mensajes de usuarios (peso completo)
            if mensajes_usuarios:
                texto_conversacion_partes.append("=== MENSAJES PRINCIPALES ===")
                texto_conversacion_partes.extend(mensajes_usuarios)
            
            # Agregar mensajes del bot (peso reducido, solo para contexto)
            if mensajes_bot:
                texto_conversacion_partes.append("\n=== CONTEXTO ADICIONAL (RESPUESTAS DEL BOT) ===")
                # Tomar solo los más relevantes del bot para no saturar
                mensajes_bot_reducidos = mensajes_bot[-10:] if len(mensajes_bot) > 10 else mensajes_bot
                texto_conversacion_partes.extend(mensajes_bot_reducidos)
            
            texto_conversacion = "\n".join(texto_conversacion_partes)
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
        
        # Agregar instrucciones sobre ponderación
        system_prompt += ("\n\nIMPORTANTE: Los mensajes están organizados por prioridad. "
                         "Los 'MENSAJES PRINCIPALES' son de usuarios normales y deben ser el foco principal del resumen. "
                         "El 'CONTEXTO ADICIONAL' son respuestas del bot para mantener coherencia, "
                         "pero NO deben dominar el resumen. Enfócate en lo que dijeron los usuarios, "
                         "no en las respuestas del bot.")
        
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

def analizar_con_prompt_personalizado(mensajes, prompt_usuario):
    """
    Función para análisis personalizado usando prompts del usuario
    """
    try:
        if not openai_available or not client:
            return None
            
        # Preparar mensajes para el chat
        if isinstance(mensajes[0], dict):
            mensajes_formateados = []
            for msg in mensajes[-30:]:  # Últimos 30 mensajes
                timestamp_str = msg['timestamp'].strftime('%H:%M')
                mensaje_formateado = f"[{timestamp_str}] {msg['user']}: {msg['text']}"
                mensajes_formateados.append(mensaje_formateado)
            
            texto_conversacion = "\n".join(mensajes_formateados)
        else:
            texto_conversacion = "\n".join(mensajes[-30:])
        
        # System prompt base para análisis personalizado
        system_prompt = (
            "Eres un asistente de IA especializado en analizar conversaciones de Telegram. "
            "Tu trabajo es responder a las solicitudes específicas del usuario basándote "
            "únicamente en el contenido de la conversación proporcionada. "
            "Sé preciso, útil y responde en español. "
            "Si no puedes encontrar información relevante en la conversación, dilo claramente."
        )
        
        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {
                    "role": "system", 
                    "content": system_prompt
                },
                {
                    "role": "user", 
                    "content": f"Conversación de Telegram:\n\n{texto_conversacion}\n\n---\n\nSolicitud del usuario: {prompt_usuario}"
                }
            ],
            temperature=0.3,  # Menos creatividad, más precisión
            max_tokens=600,
        )
        
        respuesta = response.choices[0].message.content.strip()
        logger.info("Análisis personalizado generado exitosamente")
        return respuesta
            
    except Exception as e:
        logger.exception("Error en análisis personalizado")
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
    Filtra mensajes que contengan palabras clave del tema usando búsqueda inteligente
    """
    if not tema_palabras:
        return mensajes
    
    # Diccionario de sinónimos y palabras relacionadas
    sinonimos = {
        # Saludos
        "saludo": ["hola", "hey", "hi", "buenas", "buenos", "que tal", "qué tal", "saludos", "holaa", "holaaa"],
        "despedida": ["adiós", "adios", "bye", "chao", "nos vemos", "hasta luego", "hasta", "me voy"],
        
        # Emociones
        "feliz": ["feliz", "contento", "alegre", "bien", "genial", "excelente", "perfecto", "😊", "😄", "🎉"],
        "triste": ["triste", "mal", "deprimido", "llorar", "😢", "😭", "pena", "lástima"],
        "enojado": ["enojado", "molesto", "furioso", "rabioso", "😡", "🤬", "ira", "odio"],
        
        # Trabajo/Estudio
        "trabajo": ["trabajo", "oficina", "jefe", "empresa", "laboral", "empleado", "sueldo", "reunión"],
        "estudio": ["estudio", "universidad", "colegio", "examen", "tarea", "profesor", "clase", "estudiante"],
        
        # Tecnología
        "programación": ["programación", "código", "python", "javascript", "html", "css", "desarrollo", "bug", "error"],
        "computadora": ["computadora", "pc", "laptop", "ordenador", "windows", "mac", "linux"],
        
        # Comida
        "comida": ["comida", "comer", "almuerzo", "desayuno", "cena", "hambre", "restaurante", "cocinar"],
        "bebida": ["bebida", "agua", "café", "té", "jugo", "cerveza", "vino", "sed"],
        
        # Tiempo
        "mañana": ["mañana", "am", "madrugada", "temprano", "amanecer"],
        "tarde": ["tarde", "pm", "atardecer"],
        "noche": ["noche", "nocturno", "madrugada", "dormir"],
        
        # Familia
        "familia": ["familia", "papá", "mamá", "hermano", "hermana", "hijo", "hija", "abuelo", "abuela"],
        "amigos": ["amigo", "amiga", "amigos", "amistad", "compañero", "buddy"],
        
        # Problemas
        "problema": ["problema", "error", "fallo", "issue", "bug", "dificultad", "complicación"],
        "ayuda": ["ayuda", "help", "socorro", "auxilio", "favor", "apoyo"],
        
        # Dinero
        "dinero": ["dinero", "plata", "efectivo", "peso", "dólar", "euro", "banco", "tarjeta"],
        "compra": ["comprar", "compra", "shopping", "tienda", "precio", "costo", "venta"],
        
        # Transporte
        "transporte": ["auto", "carro", "bus", "metro", "taxi", "uber", "bicicleta", "caminar"],
        "viaje": ["viaje", "viajar", "vacaciones", "turismo", "hotel", "avión", "aeropuerto"],
    }
    
    # Expandir tema_palabras con sinónimos
    palabras_expandidas = set()
    for palabra in tema_palabras:
        palabra_lower = palabra.lower()
        palabras_expandidas.add(palabra_lower)
        
        # Buscar en sinónimos
        for categoria, lista_sinonimos in sinonimos.items():
            if palabra_lower in lista_sinonimos or palabra_lower == categoria:
                palabras_expandidas.update(lista_sinonimos)
    
    mensajes_filtrados = []
    
    for msg in mensajes:
        texto = msg['text'].lower() if isinstance(msg, dict) else msg.lower()
        
        # Búsqueda exacta mejorada
        if any(palabra in texto for palabra in palabras_expandidas):
            mensajes_filtrados.append(msg)
            continue
        
        # Búsqueda por similitud de palabras (coincidencias parciales)
        palabras_texto = texto.split()
        for palabra_busqueda in palabras_expandidas:
            for palabra_texto in palabras_texto:
                # Coincidencia parcial (útil para variaciones como "holaaaa")
                if len(palabra_busqueda) >= 3 and palabra_busqueda in palabra_texto:
                    mensajes_filtrados.append(msg)
                    break
                # Coincidencia inversa para palabras cortas
                elif len(palabra_texto) >= 3 and palabra_texto in palabra_busqueda:
                    mensajes_filtrados.append(msg)
                    break
            else:
                continue
            break
    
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

async def analizar_personalizado(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Comando para análisis personalizado con prompts del usuario"""
    chat_id = update.effective_chat.id
    mensajes = chat_messages.get(chat_id, [])
    
    # Obtener el prompt del usuario
    args = context.args if context.args else []
    
    if not args:
        await enviar_y_almacenar(update, context,
            "🧠 **Análisis Personalizado con IA**\n\n"
            "Usa este comando para hacer preguntas específicas sobre la conversación.\n\n"
            
            "📝 **Formato:**\n"
            "`/analizar tu pregunta aquí`\n\n"
            
            "🎯 **Ejemplos útiles:**\n"
            "• `/analizar ¿Qué decisiones se tomaron?`\n"
            "• `/analizar ¿Hay alguna pregunta sin responder?`\n"
            "• `/analizar ¿Cuáles fueron los temas principales?`\n"
            "• `/analizar ¿Quién fue el más activo en el chat?`\n"
            "• `/analizar ¿Hubo algún conflicto o desacuerdo?`\n"
            "• `/analizar Extrae todas las tareas mencionadas`\n"
            "• `/analizar ¿Qué información importante se compartió?`\n"
            "• `/analizar Resume solo los mensajes de [nombre]`\n\n"
            
            "✨ **Puedes combinar con filtros:**\n"
            "• `/analizar --horas 2 ¿Qué pasó recientemente?`\n"
            "• `/analizar --tema trabajo ¿Hay problemas laborales?`\n\n"
            
            "💡 **Tip:** Sé específico en tu pregunta para obtener mejores resultados."
        )
        return
    
    if not mensajes:
        await enviar_y_almacenar(update, context,
            "❌ **No hay mensajes para analizar**\n\n"
            "💡 El bot necesita tener mensajes almacenados para poder analizarlos.\n"
            "Envía algunos mensajes y luego usa `/analizar` con tu pregunta."
        )
        return
    
    # Parsear argumentos (similar a resumir pero más simple)
    horas = None
    dias = None
    tema_palabras = []
    prompt_palabras = []
    
    i = 0
    while i < len(args):
        arg = args[i].lower()
        if arg in ['--horas', '-h'] and i + 1 < len(args):
            try:
                horas = int(args[i + 1])
                i += 2
            except ValueError:
                await enviar_y_almacenar(update, context, "❌ El número de horas debe ser un entero. Ejemplo: `/analizar --horas 2 tu pregunta`")
                return
        elif arg in ['--dias', '-d'] and i + 1 < len(args):
            try:
                dias = int(args[i + 1])
                i += 2
            except ValueError:
                await enviar_y_almacenar(update, context, "❌ El número de días debe ser un entero. Ejemplo: `/analizar --dias 1 tu pregunta`")
                return
        elif arg in ['--tema', '-t'] and i + 1 < len(args):
            i += 1
            while i < len(args) and not args[i].startswith('-'):
                tema_palabras.append(args[i])
                i += 1
        else:
            # Todo lo demás es parte del prompt
            prompt_palabras.append(args[i])
            i += 1
    
    if not prompt_palabras:
        await enviar_y_almacenar(update, context,
            "❓ **Falta tu pregunta**\n\n"
            "Necesitas incluir una pregunta o solicitud después de los filtros.\n\n"
            "📝 **Ejemplo:** `/analizar --horas 2 ¿Qué temas se discutieron?`"
        )
        return
    
    # Aplicar filtros si los hay
    mensajes_filtrados = mensajes.copy()
    
    if horas or dias:
        mensajes_filtrados = filtrar_mensajes_por_periodo(mensajes_filtrados, horas, dias)
        if not mensajes_filtrados:
            periodo = f"{horas} horas" if horas else f"{dias} días"
            await enviar_y_almacenar(update, context, f"❌ No hay mensajes en las últimas {periodo}.")
            return
    
    if tema_palabras:
        mensajes_filtrados = filtrar_mensajes_por_tema(mensajes_filtrados, tema_palabras)
        if not mensajes_filtrados:
            tema_str = ', '.join(tema_palabras)
            await enviar_y_almacenar(update, context, f"❌ No encontré mensajes sobre '{tema_str}'.")
            return
    
    # Construir el prompt del usuario
    prompt_usuario = ' '.join(prompt_palabras)
    
    # Mostrar estadísticas si se aplicaron filtros
    if len(mensajes_filtrados) != len(mensajes):
        stats_msg = f"📊 **Analizando:** {len(mensajes_filtrados)}/{len(mensajes)} mensajes"
        if horas:
            stats_msg += f", últimas {horas}h"
        if dias:
            stats_msg += f", últimos {dias}d"
        if tema_palabras:
            stats_msg += f", tema: {', '.join(tema_palabras)}"
        await enviar_y_almacenar(update, context, stats_msg)
    
    # Analizar con OpenAI
    if openai_available:
        try:
            await enviar_y_almacenar(update, context, f"🔄 Analizando con IA: '{prompt_usuario}'...")
            
            respuesta = analizar_con_prompt_personalizado(mensajes_filtrados, prompt_usuario)
            
            if respuesta:
                await enviar_y_almacenar(update, context, f"🧠 **Análisis IA:**\n\n{respuesta}")
                logger.info(f"Análisis personalizado completado: {prompt_usuario}")
                return
            else:
                await enviar_y_almacenar(update, context, "❌ Error al procesar el análisis. Inténtalo de nuevo.")
                
        except Exception as e:
            logger.warning(f"Error en análisis personalizado: {e}")
            await enviar_y_almacenar(update, context, "❌ Error temporal. Inténtalo en unos momentos.")
    else:
        await enviar_y_almacenar(update, context,
            "❌ **OpenAI no configurado**\n\n"
            "Esta funcionalidad requiere configurar OPENAI_API_KEY.\n"
            "💡 Los análisis personalizados necesitan IA para funcionar correctamente."
        )

async def show_filter_guide(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Mostrar guía detallada de filtros con ejemplos prácticos"""
    guia_msg = (
        "🔍 **Guía Completa de Filtros** (para usuarios curiosos)\n\n"
        
        "⏰ **FILTROS DE TIEMPO** (dinámicos)\n"
        "Usa cualquier número de horas o días:\n\n"
        
        "• `/resumen --horas 1` → Última hora\n"
        "• `/resumen --horas 6` → Últimas 6 horas\n"
        "• `/resumen --dias 2` → Últimos 2 días\n"
        "• `/resumen --dias 30` → Último mes\n\n"
        
        "🎯 **FILTROS DE TEMA** (dinámicos)\n"
        "Usa cualquier palabra o frase que busques:\n\n"
        
        "• `/resumen --tema python` → Solo sobre Python\n"
        "• `/resumen --tema mi proyecto favorito` → Esas palabras\n"
        "• `/resumen --tema error 404 bug` → Cualquiera de esas\n"
        "• `/resumen --tema \"frase exacta\"` → Frase específica\n\n"
        
        "🎭 **FILTROS DE PERSONALIDAD** (predefinidos)\n"
        "Elige entre estilos disponibles:\n\n"
        
        "• `--personalidad casual` → Amigable (defecto)\n"
        "• `--personalidad sarcastico` → Divertido con ironía\n"
        "• `--personalidad normal` → Serio y profesional\n"
        "• `--personalidad dramatico` → Estilo telenovela\n\n"
        
        "📏 **FILTROS DE LONGITUD** (predefinidos)\n"
        "Controla la extensión del resumen:\n\n"
        
        "• `--longitud corto` → 3-4 oraciones\n"
        "• `--longitud medio` → Equilibrado (defecto)\n"
        "• `--longitud largo` → Análisis detallado\n\n"
    )
    
    await enviar_y_almacenar(update, context, guia_msg)
    
    ejemplos_msg = (
        "🚀 **COMBINACIONES PRÁCTICAS**\n\n"
        
        "📌 **Ejemplos reales:**\n"
        "• `/resumen --horas 8 --tema reunión jefe` → Trabajo reciente\n"
        "• `/resumen --dias 3 --longitud corto` → Resumen rápido\n"
        "• `/resumen --tema javascript react --personalidad casual` → Temas técnicos\n"
        "• `/resumen --horas 24 --personalidad dramatico` → Drama del día\n\n"
        
        "💡 **PUNTOS CLAVE:**\n"
        "• **Tiempo:** Cualquier número (1 hora, 15 días, 100 horas...)\n"
        "• **Tema:** Cualquier palabra que quieras buscar\n"
        "• **Personalidad:** Solo las 4 opciones disponibles\n"
        "• **Longitud:** Solo las 3 opciones disponibles\n"
        "• **Orden:** No importa cómo los combines\n"
        "• **Búsqueda:** No distingue mayúsculas/minúsculas\n\n"
        
        "🔥 **ATAJOS:**\n"
        "`-h` `-d` `-t` `-p` `-l` para escribir menos\n\n"
        
        "**Ejemplo:** `/resumen -h 12 -t \"mi proyecto\" -l corto`\n\n"
        
        "💬 ¡Experimenta con tus propias palabras y tiempos!"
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
            "💡 **Protip:** El bot solo resume mensajes enviados después de estar activo.\n"
            "Escribe algo interesante (si es posible) y luego usa `/resumen` nuevamente.\n\n"
            "🔧 **Filtros disponibles:**\n"
            "• `--horas 3` `--dias 7` - Cualquier período\n"
            "• `--tema mi proyecto` - Cualquier palabra\n"
            "• `--personalidad casual` - 4 estilos fijos\n"
            "• `--longitud medio` - 3 tamaños fijos\n\n"
            "❓ **¿No sabes usar los filtros?** → `/filtros`"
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
                "💡 **Recuerda:** Puedes buscar cualquier palabra o frase. Usa `/filtros` para ver ejemplos."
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
            await enviar_y_almacenar(update, context, "🔄 Generando resumen con OpenAI GPT-4o-mini...")
            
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
        await enviar_y_almacenar(update, context,
            "❌ **API de OpenAI no configurada**\n\n"
            "🔧 **Para usar el bot necesitas:**\n"
            "• Configurar OPENAI_API_KEY en las variables de entorno\n"
            "• Tener créditos disponibles en tu cuenta de OpenAI\n\n"
            "💡 **Mientras tanto, aquí tienes un análisis básico:**"
        )
    else:
        await enviar_y_almacenar(update, context,
            "⚠️ **La API de OpenAI falló temporalmente**\n\n"
            "🔄 **Posibles causas:**\n"
            "• Problema temporal de conectividad\n"
            "• Límites de uso alcanzados\n"
            "• Créditos agotados\n\n"
            "💡 **Reinténtalo en unos minutos**"
        )

    # Error final - OpenAI no disponible
    logger.warning("OpenAI no disponible - no hay fallback local")
    await enviar_y_almacenar(update, context,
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
        await enviar_y_almacenar(update, context,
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
    
    await enviar_y_almacenar(update, context, stats_msg)

async def show_help(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Mostrar ayuda detallada"""
    help_msg = (
        "🤖 **Manual del Bot de Resúmenes**\n\n"
        
        "📝 **Comandos básicos:**\n"
        "• `/start` - Mensaje de bienvenida\n"
        "• `/resumen` - Resumen básico (casual medio por defecto)\n"
        "• `/analizar tu pregunta` - Análisis personalizado con IA 🆕\n"
        "• `/help` - Esta ayuda que estás leyendo\n"
        "• `/filtros` - Guía completa de filtros con ejemplos\n\n"
        
        "🔧 **Filtros principales:**\n"
        "• `--horas X` / `--dias X` - Cualquier período (dinámico)\n"
        "• `--tema palabra1 palabra2` - Cualquier palabra (dinámico, búsqueda inteligente) 🆕\n"
        "• `--personalidad casual/sarcastico/normal/dramatico` (fijo)\n"
        "• `--longitud corto/medio/largo` (fijo)\n\n"
        
        "🧠 **Análisis personalizado:**\n"
        "• `/analizar ¿Qué decisiones se tomaron?`\n"
        "• `/analizar ¿Hay preguntas sin responder?`\n"
        "• `/analizar Extrae todas las tareas mencionadas`\n"
        "• `/analizar --horas 2 ¿Qué pasó recientemente?`\n\n"
        
        "📊 **Gestión:**\n"
        "• `/stats` - Estadísticas del chat\n"
        "• `/status` - Estado actual\n"
        "• `/clear` - Limpiar memoria\n"
        "• `/test` - Probar OpenAI\n\n"
        
        "🎯 **Ejemplos rápidos:**\n"
        "• `/resumen --horas 3` - Últimas 3 horas\n"
        "• `/resumen --tema saludo` - Detecta 'hola', 'buenas', etc. 🆕\n"
        "• `/resumen --personalidad sarcastico --longitud corto` - Breve y divertido\n\n"
        
        "💡 **Recuerda:**\n"
        "• **Tiempo y tema:** Usa cualquier número/palabra\n"
        "• **Búsqueda inteligente:** 'saludo' encuentra 'hola', 'buenas', etc.\n"
        "• **Personalidad y longitud:** Solo opciones predefinidas\n"
        "• Combina filtros como quieras\n"
        "• Usa `/filtros` para guía completa\n\n"
        
        f"⚙️ **Límites:** {MAX_MESSAGES_PER_CHAT} mensajes, {MAX_WORDS_PER_ANALYSIS:,} palabras\n"
        "🧠 **Motor:** OpenAI GPT-4o-mini\n\n"
        
        "✨ ¡Experimenta con tus propias palabras, tiempos y preguntas!"
    )
    
    await enviar_y_almacenar(update, context, help_msg)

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
    
    await enviar_y_almacenar(update, context,
        f"¡Hola! Soy tu bot de resúmenes con IA avanzada 🤖✨\n\n"
        f"📊 *Estado actual:* {estado_ia}{stats_texto}\n\n"
        "📝 **Comandos principales:**\n"
        "• `/resumen` - Resumen inteligente (casual medio por defecto)\n"
        "• `/analizar tu pregunta` - Análisis personalizado con IA 🆕\n"
        "• `/help` - Manual completo\n"
        "• `/filtros` - Guía de filtros\n\n"
        
        "🎯 **Filtros inteligentes (usa cualquier valor):**\n"
        "• `--horas 5` `--dias 10` - Cualquier período\n"
        "• `--tema saludo` - Búsqueda inteligente (encuentra 'hola', 'buenas', etc.) 🆕\n\n"
        
        "🧠 **Análisis personalizado (ejemplos):**\n"
        "• `/analizar ¿Qué decisiones se tomaron?`\n"
        "• `/analizar ¿Hay preguntas sin responder?`\n"
        "• `/analizar Extrae todas las tareas mencionadas`\n\n"
        
        "🎛️ **Filtros fijos (opciones predefinidas):**\n"
        "• `--personalidad casual/sarcastico/normal/dramatico`\n"
        "• `--longitud corto/medio/largo`\n\n"
        
        "🧠 **Powered by:** OpenAI GPT-4o-mini\n"
        "💡 *Nota:* Solo recuerdo mensajes enviados después de estar activo."
    )

async def test_models(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Comando para probar el modelo disponible"""
    chat_id = update.effective_chat.id
    mensajes = chat_messages.get(chat_id, [])
    
    if not mensajes:
        await enviar_y_almacenar(update, context,
            "❌ No hay mensajes para probar. Envía algunos mensajes primero."
        )
        return
    
    await enviar_y_almacenar(update, context, "🧪 **Probando modelos disponibles...**")
    
    # Probar OpenAI si está disponible
    if openai_available:
        await enviar_y_almacenar(update, context, "🔄 Probando OpenAI GPT-4o-mini...")
        resumen_openai = resumir_con_openai(mensajes, "sarcastico", "medio")
        
        if resumen_openai:
            await enviar_y_almacenar(update, context, f"🤖 **OpenAI GPT-4o-mini:**\n{resumen_openai}")
        else:
            await enviar_y_almacenar(update, context, "❌ OpenAI falló temporalmente")
    else:
        await enviar_y_almacenar(update, context, "❌ OpenAI no configurado")
    
    # Mostrar estado simplificado
    await enviar_y_almacenar(update, context,
        "🎯 **Sistema simplificado:**\n"
        "• Solo OpenAI GPT-4o-mini\n"
        "• Sin análisis local\n"
        "• Máxima calidad garantizada"
    )
    
    await enviar_y_almacenar(update, context,
        "✅ **Prueba completada**\n\n"
        "💡 **Tip:** El comando `/resumen` usa automáticamente el mejor modelo disponible."
    )

async def status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    mensajes = chat_messages.get(chat_id, [])
    count = len(mensajes)
    
    if count == 0:
        await enviar_y_almacenar(update, context,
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
        
        await enviar_y_almacenar(update, context,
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
    app.add_handler(CommandHandler("analizar", analizar_personalizado))  # Análisis personalizado 🆕
    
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
    logger.info("🎭 Personalidad por defecto: Casual")
    logger.info("🧠 Sistema de ponderación activado: mensajes de usuarios tienen prioridad")
    logger.info("🆕 Nueva funcionalidad: Búsqueda inteligente de temas + Análisis personalizado")
    print("Bot corriendo con búsqueda inteligente y análisis personalizado...")
    app.run_polling()

if __name__ == "__main__":
    main()
