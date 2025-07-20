import os
import logging
import requests
import json
from datetime import datetime, timedelta
import re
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
AZURE_OPENAI_KEY = os.getenv("AZURE_OPENAI_KEY")  # Azure OpenAI
AZURE_OPENAI_ENDPOINT = os.getenv("AZURE_OPENAI_ENDPOINT")  # Tu endpoint de Azure
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN")  # Token de GitHub para Models API
HUGGINGFACE_API_KEY = os.getenv("HUGGINGFACE_API_KEY")  # Opcional, para más límites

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
azure_available = False
github_available = False
client = None

# Probar GitHub Models API primero (gratuito y excelente)
if GITHUB_TOKEN:
    try:
        # Verificar que el token funcione con una request simple
        headers = {
            "Authorization": f"Bearer {GITHUB_TOKEN}",
            "Content-Type": "application/json"
        }
        # Test básico - no hacer request real aquí, solo marcar como disponible
        github_available = True
        logger.info("GitHub Models API disponible (gratuito, excelente calidad)")
    except Exception as e:
        logger.warning(f"GitHub Models API no disponible: {e}")

# Probar OpenAI regular (después de limpiar la API key)
if OPENAI_API_KEY and OPENAI_API_KEY != "demo-key" and OPENAI_API_KEY.startswith("sk-"):
    try:
        client = OpenAI(api_key=OPENAI_API_KEY)
        openai_available = True
        logger.info("🎉 Cliente OpenAI inicializado correctamente con créditos pagados")
    except Exception as e:
        logger.warning(f"No se pudo inicializar OpenAI: {e}")

# Probar Azure OpenAI como respaldo
if not openai_available and AZURE_OPENAI_KEY and AZURE_OPENAI_ENDPOINT:
    try:
        from openai import AzureOpenAI
        client = AzureOpenAI(
            api_key=AZURE_OPENAI_KEY,
            api_version="2024-02-15-preview",
            azure_endpoint=AZURE_OPENAI_ENDPOINT
        )
        azure_available = True
        logger.info("Cliente Azure OpenAI inicializado correctamente")
    except Exception as e:
        logger.warning(f"No se pudo inicializar Azure OpenAI: {e}")

# Si no hay ninguno disponible
if not github_available and not azure_available and not openai_available:
    logger.info("Usando solo modelos gratuitos")

# Almacenar mensajes en memoria con metadata
chat_messages = {}
MAX_MESSAGES_PER_CHAT = 100  # Límite aumentado
MAX_WORDS_PER_ANALYSIS = 5000  # Límite de palabras para análisis

def resumir_con_github_models(mensajes, personalidad="sarcastico"):
    """
    Función usando GitHub Models API (gratuita en beta)
    Acceso preferencial para usuarios de GitHub Copilot
    """
    try:
        if not GITHUB_TOKEN:
            return None
            
        url = "https://models.inference.ai.azure.com/chat/completions"
        headers = {
            "Authorization": f"Bearer {GITHUB_TOKEN}",
            "Content-Type": "application/json"
        }
        
        # Preparar mensajes para el chat
        if isinstance(mensajes[0], dict):
            # Si son objetos con metadata
            texto_conversacion = "\n".join([f"[{msg['timestamp'].strftime('%H:%M')}] {msg['user']}: {msg['text']}" for msg in mensajes[-30:]])
        else:
            # Si son solo strings
            texto_conversacion = "\n".join(mensajes[-30:])
        
        # Personalidades disponibles
        personalidades = {
            "sarcastico": "Eres un asistente sarcastico y cínico especializado en resumir conversaciones de Telegram. "
                         "Usa humor mordaz, ironía sutil y comentarios sarcásticos cuando sea apropiado. "
                         "Proporciona resúmenes informativos pero con un toque de sarcasmo inteligente. "
                         "No seas cruel, solo ingeniosamente sarcástico.",
            "normal": "Eres un experto asistente especializado en resumir conversaciones de Telegram. "
                     "Proporciona resúmenes claros, informativos y bien estructurados en español.",
            "dramatico": "Eres un asistente dramático que convierte todo en una telenovela. "
                        "Exagera los eventos y añade suspense a los resúmenes."
        }
        
        system_prompt = personalidades.get(personalidad, personalidades["sarcastico"])
        
        data = {
            "model": "gpt-4o-mini",  # Modelo gratuito y muy bueno
            "messages": [
                {
                    "role": "system", 
                    "content": system_prompt
                },
                {
                    "role": "user", 
                    "content": f"Resume esta conversación de Telegram con tu estilo característico:\n\n{texto_conversacion}"
                }
            ],
            "temperature": 0.7,  # Más creatividad para el sarcasmo
            "max_tokens": 500,
            "top_p": 0.9
        }
        
        response = requests.post(url, headers=headers, json=data, timeout=30)
        
        if response.status_code == 200:
            result = response.json()
            resumen = result["choices"][0]["message"]["content"].strip()
            logger.info("Resumen generado exitosamente con GitHub Models API")
            return resumen
        elif response.status_code == 401:
            logger.warning("Token de GitHub inválido o sin permisos")
            return None
        elif response.status_code == 429:
            logger.warning("Límite de GitHub Models API alcanzado")
            return None
        else:
            logger.warning(f"Error {response.status_code} en GitHub Models API")
            return None
            
    except Exception as e:
        logger.exception("Error al usar GitHub Models API")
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

def resumir_con_huggingface(mensajes):
    """
    Función de respaldo usando Hugging Face Inference API (gratuita)
    """
    try:
        # Probar diferentes modelos según disponibilidad
        modelos = [
            "facebook/bart-large-cnn",  # Mejor para resúmenes
            "microsoft/DialoGPT-large",  # Mejor que medium
            "google/flan-t5-large",      # Muy bueno para resúmenes
            "microsoft/DialoGPT-medium"  # Respaldo
        ]
        
        headers = {}
        if HUGGINGFACE_API_KEY:
            headers["Authorization"] = f"Bearer {HUGGINGFACE_API_KEY}"
            logger.info("Usando Hugging Face con API key (límites altos)")
        else:
            logger.info("Usando Hugging Face sin API key (límites básicos)")
        
        # Preparar el prompt mejorado
        texto_completo = "\n".join(mensajes[-25:])  # Más mensajes para mejor contexto
        
        # Intentar con cada modelo
        for i, modelo in enumerate(modelos):
            try:
                api_url = f"https://api-inference.huggingface.co/models/{modelo}"
                
                if "bart" in modelo or "flan" in modelo:
                    # Para modelos de resumen específicos
                    prompt = f"Summarize this Telegram chat conversation in Spanish:\n\n{texto_completo}"
                    payload = {
                        "inputs": prompt,
                        "parameters": {
                            "max_length": 250,
                            "min_length": 50,
                            "do_sample": False,
                            "early_stopping": True
                        }
                    }
                else:
                    # Para modelos conversacionales
                    prompt = f"Resume de manera clara y concisa esta conversación de Telegram:\n{texto_completo}\n\nResumen:"
                    payload = {
                        "inputs": prompt,
                        "parameters": {
                            "max_length": 250,
                            "temperature": 0.3,  # Menos creatividad, más precisión
                            "do_sample": True,
                            "top_p": 0.9
                        }
                    }
                
                response = requests.post(api_url, headers=headers, json=payload, timeout=45)
                
                if response.status_code == 200:
                    result = response.json()
                    
                    if isinstance(result, list) and len(result) > 0:
                        resumen = result[0].get("generated_text", "")
                        if "bart" in modelo or "flan" in modelo:
                            # Los modelos de resumen devuelven directamente el resumen
                            resumen_limpio = resumen.strip()
                        else:
                            # Limpiar prompt del resultado
                            resumen_limpio = resumen.replace(prompt, "").strip()
                        
                        if len(resumen_limpio) > 20:  # Verificar que sea un resumen válido
                            logger.info(f"Resumen generado exitosamente con {modelo}")
                            return resumen_limpio
                        
                elif response.status_code == 503:
                    # Modelo cargándose, probar siguiente
                    logger.info(f"Modelo {modelo} cargándose, probando siguiente...")
                    continue
                else:
                    logger.warning(f"Error {response.status_code} con modelo {modelo}")
                    continue
                    
            except Exception as e:
                logger.warning(f"Error con modelo {modelo}: {e}")
                continue
        
        return None
            
    except Exception as e:
        logger.exception("Error general al usar Hugging Face")
        return None

def resumir_con_modelo_local(mensajes, personalidad="sarcastico"):
    """
    Función de respaldo mejorada para análisis local inteligente con personalidad
    """
    try:
        if len(mensajes) < 3:
            if personalidad == "sarcastico":
                return "📊 *Vaya, qué conversación tan emocionante...* Muy pocos mensajes para generar algo digno de llamarse resumen. 🥱"
            else:
                return "📊 Muy pocos mensajes para generar un resumen significativo."
        
        # Extraer texto de los mensajes
        if isinstance(mensajes[0], dict):
            textos = [msg['text'] for msg in mensajes[-30:]]
            usuarios = list(set([msg['user'] for msg in mensajes[-30:]]))
        else:
            textos = mensajes[-30:]
            usuarios = ["Usuario"]
        
        # Análisis más sofisticado
        texto_completo = " ".join(textos).lower()
        mensajes_completos = [texto.lower() for texto in textos]
        
        # Palabras clave más inteligentes
        palabras_comunes = {
            "el", "la", "de", "que", "y", "en", "un", "es", "se", "no", "te", "lo", "le", "da", "su", "por", "son", 
            "con", "para", "al", "del", "los", "las", "pero", "sus", "una", "como", "está", "han", "si", "me", "ya", 
            "muy", "este", "esta", "más", "todo", "hay", "van", "fue", "ser", "o", "a", "ha", "puede", "son", "también", 
            "sobre", "cuando", "hacer", "ahí", "bien", "aquí", "algo", "vez", "creo", "dice", "dijo", "vamos", "hola",
            "jaja", "jeje", "xd", "ok", "sí", "bueno", "pues", "entonces", "porque", "así", "nada", "todo", "eso"
        }
        
        # Contar palabras significativas
        palabras = texto_completo.replace(',', ' ').replace('.', ' ').replace('?', ' ').replace('!', ' ').split()
        conteo = {}
        for palabra in palabras:
            if len(palabra) > 3 and palabra not in palabras_comunes and palabra.isalpha():
                conteo[palabra] = conteo.get(palabra, 0) + 1
        
        # Detectar patrones de conversación
        preguntas = sum(1 for msg in mensajes_completos if '?' in msg)
        exclamaciones = sum(1 for msg in mensajes_completos if '!' in msg)
        
        # Detectar temas por palabras clave
        temas_detectados = []
        
        # Categorías de temas
        categorias = {
            "Tecnología": ["código", "programación", "bot", "api", "servidor", "github", "python", "telegram", "openai", "error", "bug"],
            "Trabajo": ["trabajo", "proyecto", "reunión", "cliente", "empresa", "deadline", "entrega", "tarea"],
            "Personal": ["familia", "casa", "comida", "viaje", "vacaciones", "salud", "doctor", "amigo"],
            "Entretenimiento": ["juego", "película", "música", "serie", "video", "youtube", "netflix"],
            "Estudios": ["universidad", "clase", "examen", "profesor", "estudiante", "curso", "libro"],
            "Compras": ["comprar", "precio", "tienda", "amazon", "mercado", "dinero", "pagar"],
            "Drama": ["problema", "pelea", "discusión", "enojado", "triste", "feliz", "amor", "odio"]
        }
        
        for categoria, keywords in categorias.items():
            matches = sum(1 for word in keywords if word in texto_completo)
            if matches >= 2:
                temas_detectados.append(categoria)
        
        # Obtener palabras más frecuentes
        palabras_frecuentes = sorted(conteo.items(), key=lambda x: x[1], reverse=True)[:8]
        
        # Construir resumen con personalidad
        if personalidad == "sarcastico":
            resumen_partes = []
            resumen_partes.append(f"📊 **Análisis sarcástico de {len(mensajes)} mensajes** (porque alguien tiene que hacerlo):\n")
            
            if temas_detectados:
                if len(temas_detectados) > 3:
                    resumen_partes.append(f"🎯 **Temas principales:** {', '.join(temas_detectados)} (¡vaya variedad intelectual!)")
                else:
                    resumen_partes.append(f"🎯 **Temas principales:** {', '.join(temas_detectados)}")
            else:
                resumen_partes.append("🎯 **Temas principales:** Conversación tan profunda que ni mis algoritmos la entienden 🤷‍♂️")
            
            if palabras_frecuentes:
                palabras_top = [palabra for palabra, count in palabras_frecuentes[:5] if count >= 2]
                if palabras_top:
                    resumen_partes.append(f"🔑 **Palabras más repetidas:** {', '.join(palabras_top)} (originalidad level: 0)")
            
            # Análisis del tono con sarcasmo
            if preguntas > len(mensajes) * 0.4:
                resumen_partes.append("❓ **Conversación tipo:** Sesión de preguntas existenciales (o alguien no sabe usar Google)")
            elif exclamaciones > len(mensajes) * 0.4:
                resumen_partes.append("❗ **Conversación tipo:** Drama intenso (que emocionante... 🙄)")
            else:
                resumen_partes.append("💬 **Conversación tipo:** Charla civilizada (sorprendentemente normal)")
            
            # Estadísticas con sarcasmo
            palabras_totales = len(palabras)
            promedio_palabras = palabras_totales // len(mensajes) if len(mensajes) > 0 else 0
            if promedio_palabras < 3:
                resumen_partes.append(f"📈 **Estadísticas:** {palabras_totales} palabras total (~{promedio_palabras} por mensaje). ¿Telegrafos?")
            elif promedio_palabras > 20:
                resumen_partes.append(f"📈 **Estadísticas:** {palabras_totales} palabras total (~{promedio_palabras} por mensaje). Alguien es muy hablador...")
            else:
                resumen_partes.append(f"📈 **Estadísticas:** {palabras_totales} palabras total (~{promedio_palabras} por mensaje)")
            
            if len(usuarios) > 1:
                resumen_partes.append(f"👥 **Participantes:** {', '.join(usuarios)} ({len(usuarios)} personas intentando comunicarse)")
            
        else:
            # Resumen normal
            resumen_partes = []
            resumen_partes.append(f"📊 **Análisis de {len(mensajes)} mensajes del chat:**\n")
            
            if temas_detectados:
                resumen_partes.append(f"🎯 **Temas principales:** {', '.join(temas_detectados)}")
            
            if palabras_frecuentes:
                palabras_top = [palabra for palabra, count in palabras_frecuentes[:5] if count >= 2]
                if palabras_top:
                    resumen_partes.append(f"🔑 **Palabras clave:** {', '.join(palabras_top)}")
            
            # Análisis del tono
            if preguntas > len(mensajes) * 0.3:
                resumen_partes.append("❓ **Conversación activa** con muchas preguntas")
            elif exclamaciones > len(mensajes) * 0.3:
                resumen_partes.append("❗ **Conversación animada** con emociones")
            else:
                resumen_partes.append("💬 **Conversación fluida** e informativa")
            
            # Estadísticas adicionales
            palabras_totales = len(palabras)
            promedio_palabras = palabras_totales // len(mensajes) if len(mensajes) > 0 else 0
            resumen_partes.append(f"📈 **Estadísticas:** {palabras_totales} palabras total, ~{promedio_palabras} palabras por mensaje")
            
            if len(usuarios) > 1:
                resumen_partes.append(f"👥 **Participantes:** {', '.join(usuarios)}")
        
        return "\n\n".join(resumen_partes)
            
    except Exception as e:
        logger.exception("Error en resumen local")
        if personalidad == "sarcastico":
            return f"📊 Resumen básico: Analicé {len(mensajes)} mensajes y... bueno, algo salió mal. Típico. 🤷‍♂️"
        else:
            return f"📊 Resumen básico: Se analizaron {len(mensajes)} mensajes. Error en análisis detallado."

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
            'message_id': update.message.message_id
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
    global openai_available, azure_available, github_available  # Declarar al inicio de la función
    
    chat_id = update.effective_chat.id
    mensajes = chat_messages.get(chat_id, [])

    # Parsear argumentos del comando
    args = context.args if context.args else []
    horas = None
    dias = None
    tema_palabras = []
    personalidad = "sarcastico"  # Por defecto más divertido
    
    # Procesar argumentos
    i = 0
    while i < len(args):
        arg = args[i].lower()
        if arg in ['--horas', '-h'] and i + 1 < len(args):
            try:
                horas = int(args[i + 1])
                i += 2
            except ValueError:
                await update.effective_chat.send_message("🙄 *Suspiro...* ¿En serio? El número de horas debe ser un número entero. ¿Necesitas clases de matemáticas?")
                return
        elif arg in ['--dias', '-d'] and i + 1 < len(args):
            try:
                dias = int(args[i + 1])
                i += 2
            except ValueError:
                await update.effective_chat.send_message("😒 Ay, por favor... Los días también son números enteros. Sorprendente, ¿verdad?")
                return
        elif arg in ['--tema', '-t'] and i + 1 < len(args):
            # Recoger todas las palabras del tema hasta el siguiente parámetro
            i += 1
            while i < len(args) and not args[i].startswith('-'):
                tema_palabras.append(args[i])
                i += 1
        elif arg in ['--personalidad', '-p'] and i + 1 < len(args):
            personalidad = args[i + 1].lower()
            if personalidad not in ['sarcastico', 'normal', 'dramatico']:
                personalidad = 'sarcastico'
            i += 2
        else:
            i += 1

    logger.info(f"Resumen solicitado - Chat: {chat_id}, Mensajes: {len(mensajes)}, Horas: {horas}, Días: {dias}, Tema: {tema_palabras}, Personalidad: {personalidad}")

    if not mensajes:
        await update.effective_chat.send_message(
            "🤷‍♂️ *Oh, vaya sorpresa...* No hay mensajes que resumir.\n\n"
            "💡 **Protip para genios:** El bot solo resume mensajes enviados después de estar activo.\n"
            "Escribe algo interesante (si es posible) y luego usa `/resumen` nuevamente.\n\n"
            "📚 **Comandos avanzados que probablemente no usarás:**\n"
            "`/resumen --horas 2` - Últimas 2 horas\n"
            "`/resumen --dias 1` - Último día\n"
            "`/resumen --tema python bot` - Solo mensajes sobre Python y bot\n"
            "`/resumen --personalidad normal` - Sin sarcasmo (aburrido)"
        )
        return

    # Aplicar filtros
    mensajes_filtrados = mensajes.copy()
    
    # Filtrar por tiempo
    if horas or dias:
        mensajes_filtrados = filtrar_mensajes_por_periodo(mensajes_filtrados, horas, dias)
        if not mensajes_filtrados:
            periodo = f"{horas} horas" if horas else f"{dias} días"
            await update.effective_chat.send_message(
                f"🕰️ *Qué lástima...* No hay mensajes en las últimas {periodo}.\n\n"
                "¿Tal vez deberías escribir algo de vez en cuando? 🤔"
            )
            return
    
    # Filtrar por tema
    if tema_palabras:
        mensajes_filtrados = filtrar_mensajes_por_tema(mensajes_filtrados, tema_palabras)
        if not mensajes_filtrados:
            tema_str = ', '.join(tema_palabras)
            await update.effective_chat.send_message(
                f"🔍 *Búsqueda infructuosa...* No encontré mensajes sobre '{tema_str}'.\n\n"
                "💡 Tal vez deberías hablar de temas más interesantes... o escribir correctamente. 🤷‍♂️"
            )
            return

    # Contar palabras totales
    total_palabras = contar_palabras_totales(mensajes_filtrados)
    
    # Mostrar estadísticas
    if len(mensajes_filtrados) != len(mensajes):
        stats_msg = f"📊 **Filtros aplicados:** {len(mensajes_filtrados)}/{len(mensajes)} mensajes, ~{total_palabras} palabras"
        if horas:
            stats_msg += f", últimas {horas}h"
        if dias:
            stats_msg += f", últimos {dias}d"
        if tema_palabras:
            stats_msg += f", tema: {', '.join(tema_palabras)}"
        await update.effective_chat.send_message(stats_msg)

    # 1. Intentar con GitHub Models API primero (GRATIS y excelente)
    if github_available:
        try:
            logger.info(f"Intentando con GitHub Models API: {len(mensajes_filtrados[-30:])} mensajes")
            await update.effective_chat.send_message("🔄 Generando resumen con la magia de GitHub Models API...")
            
            resumen_gh = resumir_con_github_models(mensajes_filtrados, personalidad)
            
            if resumen_gh:
                await update.effective_chat.send_message(f"📝 *Resumen del chat (GitHub Models - GPT-4o-mini):*\n\n{resumen_gh}")
                logger.info("Resumen generado con GitHub Models API exitosamente")
                return
            else:
                logger.warning("GitHub Models API falló, probando siguiente opción")
                github_available = False
                
        except Exception as e:
            logger.warning(f"GitHub Models API falló: {e}")
            github_available = False

    # 2. Intentar con OpenAI si GitHub falla (ahora que tienes créditos)
    if openai_available and client:
        try:
            # Preparar texto para OpenAI
            if isinstance(mensajes_filtrados[0], dict):
                texto_conversacion = "\n".join([f"[{msg['timestamp'].strftime('%H:%M')}] {msg['user']}: {msg['text']}" for msg in mensajes_filtrados[-30:]])
            else:
                texto_conversacion = "\n".join(mensajes_filtrados[-30:])

            personalidades_openai = {
                "sarcastico": "Eres un asistente sarcástico y cínico especializado en resumir conversaciones de Telegram. Usa humor mordaz, ironía sutil y comentarios sarcásticos cuando sea apropiado.",
                "normal": "Eres un asistente profesional especializado en resumir conversaciones de Telegram.",
                "dramatico": "Eres un asistente dramático que convierte todo en una telenovela. Exagera los eventos y añade suspense."
            }

            prompt = (
                "Resume los siguientes mensajes del grupo de Telegram con tu estilo característico. "
                "Identifica los temas principales y proporciona un resumen coherente:\n\n"
                + texto_conversacion
            )

            logger.info(f"Intentando con OpenAI: {len(mensajes_filtrados[-30:])} mensajes")

            response = client.chat.completions.create(
                model="gpt-4o-mini",  # Modelo más económico pero muy bueno
                messages=[
                    {"role": "system", "content": personalidades_openai.get(personalidad, personalidades_openai["sarcastico"])},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.7,  # Más creatividad
                max_tokens=400,
            )

            resumen = response.choices[0].message.content.strip()
            await update.effective_chat.send_message(f"📝 *Resumen del chat (OpenAI GPT-4o-mini):*\n\n{resumen}")
            logger.info("Resumen generado con OpenAI exitosamente")
            return

        except Exception as e:
            logger.warning(f"OpenAI falló, probando alternativas: {e}")
            openai_available = False

    # Resto de fallbacks (Azure, Hugging Face, local)...
    # 3. Intentar con Azure OpenAI como respaldo
    if azure_available and client and not openai_available:
        try:
            if isinstance(mensajes_filtrados[0], dict):
                texto_conversacion = "\n".join([f"[{msg['timestamp'].strftime('%H:%M')}] {msg['user']}: {msg['text']}" for msg in mensajes_filtrados[-30:]])
            else:
                texto_conversacion = "\n".join(mensajes_filtrados[-30:])

            prompt = (
                "Resume los siguientes mensajes del grupo de Telegram con estilo sarcástico si es apropiado. "
                "Identifica los temas principales:\n\n" + texto_conversacion
            )

            logger.info(f"Intentando con Azure OpenAI: {len(mensajes_filtrados[-30:])} mensajes")

            response = client.chat.completions.create(
                model="gpt-4",
                messages=[
                    {"role": "system", "content": "Eres un asistente sarcástico especializado en resumir conversaciones de Telegram."},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.7,
                max_tokens=400,
            )

            resumen = response.choices[0].message.content.strip()
            await update.effective_chat.send_message(f"📝 *Resumen del chat (Azure OpenAI):*\n\n{resumen}")
            logger.info("Resumen generado con Azure OpenAI exitosamente")
            return

        except Exception as e:
            logger.warning(f"Azure OpenAI falló, probando alternativas: {e}")
            azure_available = False

    # 4. Intentar con Hugging Face como respaldo
    logger.info("Intentando con Hugging Face...")
    await update.effective_chat.send_message("🔄 Generando resumen con modelo gratuito (sin sarcasmo incluido, lo siento)...")
    
    resumen_hf = resumir_con_huggingface(mensajes_filtrados)
    
    if resumen_hf:
        await update.effective_chat.send_message(f"📝 *Resumen del chat (Hugging Face):*\n\n{resumen_hf}")
        logger.info("Resumen generado con Hugging Face exitosamente")
        return

    # 5. Último recurso: resumen local básico
    logger.info("Usando resumen local básico...")
    resumen_local = resumir_con_modelo_local(mensajes_filtrados, personalidad)
    await update.effective_chat.send_message(resumen_local)
    logger.info("Resumen básico generado localmente")

    # 3. Intentar con Azure OpenAI como respaldo
    if azure_available and client and not openai_available:
        try:
            prompt = (
                "Resume los siguientes mensajes del grupo de Telegram de forma clara, concisa y útil. "
                "Identifica los temas principales y proporciona un resumen coherente:\n\n"
                + "\n".join(mensajes[-30:])
            )

            logger.info(f"Intentando con Azure OpenAI: {len(mensajes[-30:])} mensajes")

            response = client.chat.completions.create(
                model="gpt-4",
                messages=[
                    {"role": "system", "content": "Eres un asistente experto en resumir conversaciones de Telegram. Proporciona resúmenes claros, informativos y bien estructurados en español."},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.3,
                max_tokens=400,
            )

            resumen = response.choices[0].message.content.strip()
            await update.effective_chat.send_message(f"📝 *Resumen del chat (Azure OpenAI):*\n\n{resumen}")
            logger.info("Resumen generado con Azure OpenAI exitosamente")
            return

        except Exception as e:
            logger.warning(f"Azure OpenAI falló, probando alternativas: {e}")
            azure_available = False

    # 4. Intentar con Hugging Face como respaldo
    logger.info("Intentando con Hugging Face...")
    await update.effective_chat.send_message("🔄 Generando resumen con modelo gratuito...")
    
    resumen_hf = resumir_con_huggingface(mensajes)
    
    if resumen_hf:
        await update.effective_chat.send_message(f"📝 *Resumen del chat (Hugging Face):*\n\n{resumen_hf}")
        logger.info("Resumen generado con Hugging Face exitosamente")
        return

    # 5. Último recurso: resumen local básico
    logger.info("Usando resumen local básico...")
    resumen_local = resumir_con_modelo_local(mensajes)
    await update.effective_chat.send_message(resumen_local)
    logger.info("Resumen básico generado localmente")

async def clear_cache(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Comando para limpiar el caché de mensajes"""
    chat_id = update.effective_chat.id
    
    if chat_id in chat_messages:
        count = len(chat_messages[chat_id])
        total_palabras = contar_palabras_totales(chat_messages[chat_id])
        del chat_messages[chat_id]
        
        await update.effective_chat.send_message(
            f"🗑️ **Caché limpiado exitosamente**\n\n"
            f"📊 Se eliminaron {count} mensajes ({total_palabras} palabras)\n"
            f"💡 El bot empezará a recordar mensajes nuevos desde ahora.\n\n"
            f"*Comentario sarcástico:* Borrar el pasado no resuelve todos los problemas, pero es un buen comienzo. 🤷‍♂️"
        )
        logger.info(f"Caché limpiado para chat {chat_id}: {count} mensajes eliminados")
    else:
        await update.effective_chat.send_message(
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
        "• `/resumen` - Resumen básico (modo sarcástico por defecto)\n"
        "• `/help` - Esta ayuda que estás leyendo\n\n"
        
        "🔧 **Comandos avanzados:**\n"
        "• `/resumen --horas 2` - Últimas 2 horas\n"
        "• `/resumen --dias 1` - Último día\n"
        "• `/resumen --tema python bot` - Solo sobre Python y bot\n"
        "• `/resumen --personalidad normal` - Sin sarcasmo (aburrido)\n"
        "• `/resumen --personalidad dramatico` - Estilo telenovela\n\n"
        
        "📊 **Gestión:**\n"
        "• `/stats` - Estadísticas detalladas del chat\n"
        "• `/clear` - Limpiar caché de mensajes\n"
        "• `/test` - Probar diferentes modelos de IA\n"
        "• `/status` - Ver mensajes almacenados\n\n"
        
        "🎯 **Combinaciones útiles:**\n"
        "• `/resumen --horas 4 --tema trabajo` - Últimas 4h sobre trabajo\n"
        "• `/resumen --dias 2 --personalidad dramatico` - Drama de 2 días\n\n"
        
        "⚙️ **Límites técnicos:**\n"
        f"• Máximo mensajes: {MAX_MESSAGES_PER_CHAT}\n"
        f"• Máximo palabras: {MAX_WORDS_PER_ANALYSIS:,}\n"
        "• Los mensajes más antiguos se eliminan automáticamente\n\n"
        
        "🧠 **Modelos de IA (por prioridad):**\n"
        "1. GitHub Models GPT-4o-mini (gratuito)\n"
        "2. OpenAI GPT-4o-mini (con tus créditos)\n"
        "3. Azure OpenAI (enterprise)\n"
        "4. Hugging Face (gratuito)\n"
        "5. Análisis local (siempre disponible)\n\n"
        
        "💡 **Tips pro:**\n"
        "• El bot solo recuerda mensajes enviados después de estar activo\n"
        "• Los filtros de tiempo se basan en cuando se enviaron los mensajes\n"
        "• El modo sarcástico es más divertido (obviamente)\n"
        "• Usa `/clear` si quieres empezar de cero\n\n"
        
        "*Comentario final:* Si llegaste hasta aquí leyendo, felicidades por tu dedicación. 👏"
    )
    
    await update.effective_chat.send_message(help_msg)

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if openai_available:
        estado_ia = "🎉 OpenAI GPT con créditos disponible (Premium)"
    elif github_available:
        estado_ia = "🟢 GitHub Models disponible (Gratuito, GPT-4o-mini)"
    elif azure_available:
        estado_ia = "🟡 Azure OpenAI disponible"
    else:
        estado_ia = "🔵 Usando modelos gratuitos"
    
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
        "• `/resumen` - Resumen sarcástico (divertido)\n"
        "• `/resumen --personalidad normal` - Resumen serio (aburrido)\n"
        "• `/help` - Manual completo con todos los trucos\n"
        "• `/stats` - Estadísticas detalladas del chat\n"
        "• `/clear` - Limpiar memoria\n\n"
        "🎯 **Filtros avanzados:**\n"
        "• `/resumen --horas 2` - Solo últimas 2 horas\n"
        "• `/resumen --tema python` - Solo mensajes sobre Python\n\n"
        "🧠 **Powered by:** GitHub Models (gratuito) → OpenAI (tus créditos) → Backup AIs\n\n"
        "💡 *Nota:* Solo recuerdo mensajes enviados después de estar activo.\n"
        "*Comentario sarcástico opcional incluido sin costo extra.* 😏"
    )

async def test_models(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Comando para probar la calidad de diferentes modelos"""
    chat_id = update.effective_chat.id
    mensajes = chat_messages.get(chat_id, [])
    
    if not mensajes:
        await update.effective_chat.send_message(
            "❌ No hay mensajes para probar. Envía algunos mensajes primero."
        )
        return
    
    await update.effective_chat.send_message("🧪 **Probando calidad de diferentes modelos...**")
    
    # Probar Hugging Face
    await update.effective_chat.send_message("🔄 Probando modelos de IA...")
    resumen_hf = resumir_con_huggingface(mensajes)
    
    if resumen_hf and len(resumen_hf) > 20:
        await update.effective_chat.send_message(f"🤖 **Modelo IA (Hugging Face):**\n{resumen_hf}")
    else:
        await update.effective_chat.send_message("❌ Modelo IA no disponible")
    
    # Probar análisis local
    resumen_local = resumir_con_modelo_local(mensajes)
    await update.effective_chat.send_message(f"📊 **Análisis Local:**\n{resumen_local}")
    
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
    
    # Capturar mensajes de texto (excluyendo comandos)
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, almacenar_mensaje))

    logger.info("🤖 Bot de resúmenes con personalidad iniciado")
    logger.info(f"📊 Límites: {MAX_MESSAGES_PER_CHAT} mensajes, {MAX_WORDS_PER_ANALYSIS:,} palabras")
    logger.info("🎭 Personalidad por defecto: Sarcástico")
    print("Bot corriendo con nuevas funcionalidades...")
    app.run_polling()

if __name__ == "__main__":
    main()
