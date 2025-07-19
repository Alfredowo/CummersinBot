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
AZURE_OPENAI_KEY = os.getenv("AZURE_OPENAI_KEY")  # Azure OpenAI
AZURE_OPENAI_ENDPOINT = os.getenv("AZURE_OPENAI_ENDPOINT")  # Tu endpoint de Azure
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN")  # Token de GitHub para Models API
HUGGINGFACE_API_KEY = os.getenv("HUGGINGFACE_API_KEY")  # Opcional, para más límites

# TEMPORAL: Hardcodear API key para testing (REMOVER DESPUÉS)
if not OPENAI_API_KEY or OPENAI_API_KEY.strip().startswith("="):
    OPENAI_API_KEY = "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"
    logger.info("🧪 TESTING: Usando API key hardcodeada temporalmente")

# DEBUG: Mostrar el valor crudo antes de limpiar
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

# Almacenar mensajes en memoria
chat_messages = {}

def resumir_con_github_models(mensajes):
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
        texto_conversacion = "\n".join(mensajes[-30:])
        
        data = {
            "model": "gpt-4o-mini",  # Modelo gratuito y muy bueno
            "messages": [
                {
                    "role": "system", 
                    "content": "Eres un experto asistente especializado en resumir conversaciones de Telegram. "
                              "Proporciona resúmenes claros, informativos y bien estructurados en español. "
                              "Identifica los temas principales, el contexto y las conclusiones importantes."
                },
                {
                    "role": "user", 
                    "content": f"Resume esta conversación de Telegram de manera clara y concisa:\n\n{texto_conversacion}"
                }
            ],
            "temperature": 0.3,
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

def resumir_con_modelo_local(mensajes):
    """
    Función de respaldo mejorada para análisis local inteligente
    """
    try:
        if len(mensajes) < 3:
            return "📊 Muy pocos mensajes para generar un resumen significativo."
        
        # Análisis más sofisticado
        texto_completo = " ".join(mensajes[-30:]).lower()
        mensajes_completos = [msg.lower() for msg in mensajes[-30:]]
        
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
            "Compras": ["comprar", "precio", "tienda", "amazon", "mercado", "dinero", "pagar"]
        }
        
        for categoria, keywords in categorias.items():
            matches = sum(1 for word in keywords if word in texto_completo)
            if matches >= 2:
                temas_detectados.append(categoria)
        
        # Obtener palabras más frecuentes
        palabras_frecuentes = sorted(conteo.items(), key=lambda x: x[1], reverse=True)[:8]
        
        # Construir resumen inteligente
        resumen_partes = []
        resumen_partes.append(f"📊 **Análisis de {len(mensajes)} mensajes del chat:**\n")
        
        if temas_detectados:
            resumen_partes.append(f"🎯 **Temas principales:** {', '.join(temas_detectados)}")
        
        if palabras_frecuentes:
            palabras_top = [palabra for palabra, count in palabras_frecuentes[:5] if count >= 2]
            if palabras_top:
                resumen_partes.append(f"� **Palabras clave:** {', '.join(palabras_top)}")
        
        # Análisis del tono de la conversación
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
        
        return "\n\n".join(resumen_partes)
            
    except Exception as e:
        logger.exception("Error en resumen local")
        return f"📊 Resumen básico: Se analizaron {len(mensajes)} mensajes. Error en análisis detallado."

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
    global openai_available, azure_available, github_available  # Declarar al inicio de la función
    
    chat_id = update.effective_chat.id
    mensajes = chat_messages.get(chat_id, [])

    logger.info(f"Solicitado resumen para chat {chat_id}. Mensajes disponibles: {len(mensajes)}")

    if not mensajes:
        await update.effective_chat.send_message(
            "No hay mensajes que resumir. 💡 *Tip:* El bot solo resume mensajes enviados después de que esté activo.\n\n"
            "Escribe algunos mensajes y luego usa /resumen nuevamente."
        )
        return

    # 1. Intentar con GitHub Models API primero (GRATIS y excelente)
    if github_available:
        try:
            logger.info(f"Intentando con GitHub Models API: {len(mensajes[-30:])} mensajes")
            await update.effective_chat.send_message("🔄 Generando resumen con GitHub Models API...")
            
            resumen_gh = resumir_con_github_models(mensajes)
            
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
            prompt = (
                "Resume los siguientes mensajes del grupo de Telegram de forma clara, concisa y útil. "
                "Identifica los temas principales y proporciona un resumen coherente:\n\n"
                + "\n".join(mensajes[-30:])
            )

            logger.info(f"Intentando con OpenAI: {len(mensajes[-30:])} mensajes")

            response = client.chat.completions.create(
                model="gpt-4o-mini",  # Modelo más económico pero muy bueno
                messages=[
                    {"role": "system", "content": "Eres un asistente experto en resumir conversaciones de Telegram. Proporciona resúmenes claros, informativos y bien estructurados en español."},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.3,
                max_tokens=400,
            )

            resumen = response.choices[0].message.content.strip()
            await update.effective_chat.send_message(f"📝 *Resumen del chat (OpenAI GPT-4o-mini):*\n\n{resumen}")
            logger.info("Resumen generado con OpenAI exitosamente")
            return

        except Exception as e:
            logger.warning(f"OpenAI falló, probando alternativas: {e}")
            openai_available = False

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

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if openai_available:
        estado_ia = "🎉 OpenAI GPT con créditos disponible (Premium)"
    elif github_available:
        estado_ia = "🟢 GitHub Models disponible (Gratuito, GPT-4o-mini)"
    elif azure_available:
        estado_ia = "🟡 Azure OpenAI disponible"
    else:
        estado_ia = "🔵 Usando modelos gratuitos"
    
    await update.effective_chat.send_message(
        f"¡Hola! Soy tu bot de resúmenes avanzado 🤖\n\n"
        f"📊 *Estado actual:* {estado_ia}\n\n"
        "📝 *Comandos disponibles:*\n"
        "• `/resumen` - Generar resumen inteligente\n"
        "• `/resume` - Alias en inglés\n"
        "• `/status` - Ver mensajes almacenados\n"
        "• `/test` - Probar calidad de modelos\n\n"
        "🔄 *Modelos disponibles (por prioridad):*\n"
        "1. **GitHub Models GPT-4o-mini** (gratuito, excelente)\n"
        "2. **OpenAI GPT-4/3.5** (premium con créditos)\n"
        "3. **Azure OpenAI** (enterprise)\n"
        "4. **BART/FLAN-T5** (gratuito Hugging Face)\n"
        "5. **Análisis inteligente** (siempre disponible)\n\n"
        "💡 *Nota:* Solo resumo mensajes enviados después de estar activo."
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
    app.add_handler(CommandHandler("test", test_models))  # Comando para probar modelos
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, almacenar_mensaje))  # Captura solo texto, no comandos

    print("Bot corriendo...")
    app.run_polling()

if __name__ == "__main__":
    main()
