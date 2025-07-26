# ChatGPT Telegram Bot

Un bot de Telegram que funciona como ChatGPT con capacidades de reconocimiento de imágenes.

## Características

🤖 **Asistente de IA Personal**
- Responde preguntas sobre cualquier tema
- Mantiene conversaciones naturales
- Powered by OpenAI GPT-4

🖼️ **Análisis de Imágenes**
- Describe y analiza imágenes que le envíes
- Utiliza GPT-4 Vision para reconocimiento avanzado
- Responde preguntas específicas sobre las fotos

💬 **Conversación Natural**
- Mantiene el contexto de la conversación
- Historial inteligente (últimos 20 mensajes)
- Respuestas rápidas y precisas

## Comandos

- `/start` - Mensaje de bienvenida
- `/help` - Ver ayuda completa
- `/nueva` - Empezar nueva conversación

## Uso

1. **Mensajes de texto**: Simplemente escribe tu pregunta o mensaje
2. **Imágenes**: Envía una foto y el bot la analizará automáticamente
3. **Conversación**: El bot recuerda el contexto de tus mensajes anteriores

## Configuración

### Variables de entorno requeridas:

```env
TELEGRAM_TOKEN=tu_token_de_telegram
OPENAI_API_KEY=tu_api_key_de_openai
```

### Instalación:

```bash
pip install -r requirements.txt
python bot.py
```

## Tecnologías

- Python 3.8+
- python-telegram-bot
- OpenAI API (GPT-4 con visión)
- Railway (hosting)
