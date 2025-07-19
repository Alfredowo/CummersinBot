# Ejemplo de cómo usar GitHub Models API (Beta gratuita)
# Requiere token de GitHub con permisos de "repo" y "user"

import requests

def resumir_con_github_models(mensajes, github_token):
    """
    Usar GitHub Models API (gratuita en beta)
    """
    try:
        url = "https://models.inference.ai.azure.com/chat/completions"
        headers = {
            "Authorization": f"Bearer {github_token}",
            "Content-Type": "application/json"
        }
        
        data = {
            "model": "gpt-4o-mini",  # Modelo gratuito en GitHub
            "messages": [
                {"role": "system", "content": "Eres un experto en resumir conversaciones de Telegram en español."},
                {"role": "user", "content": f"Resume esta conversación:\n\n{chr(10).join(mensajes)}"}
            ],
            "temperature": 0.3,
            "max_tokens": 500
        }
        
        response = requests.post(url, headers=headers, json=data, timeout=30)
        
        if response.status_code == 200:
            result = response.json()
            return result["choices"][0]["message"]["content"]
        else:
            return None
            
    except Exception as e:
        print(f"Error con GitHub Models: {e}")
        return None

# Para obtener el token:
# 1. Ve a https://github.com/settings/tokens
# 2. Crea un "Fine-grained personal access token"  
# 3. Dale permisos de "repo" y "user"
# 4. Úsalo como GITHUB_TOKEN
