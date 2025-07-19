# 🚀 Guía completa: Configurar GitHub Models API

## ✨ ¿Qué es GitHub Models API?
- **API gratuita** de GitHub (en beta)
- Acceso a **GPT-4o-mini** sin costo
- **Calidad excelente** para resúmenes
- **Límites generosos** para usuarios de GitHub

## 🔑 Paso 1: Generar GitHub Token

### 1. Ve a GitHub Settings:
- Abre: https://github.com/settings/tokens
- Haz clic en **"Generate new token"**
- Selecciona **"Fine-grained personal access token"**

### 2. Configurar el token:
- **Token name:** `TelegramBot-Models`
- **Expiration:** 90 días o custom
- **Resource owner:** Tu usuario

### 3. Permisos necesarios:
- ✅ **Contents:** Read
- ✅ **Metadata:** Read
- ✅ **Pull requests:** Read

### 4. Generar y copiar:
- Haz clic en **"Generate token"**
- **¡COPIA EL TOKEN INMEDIATAMENTE!** 
- Se ve como: `github_pat_xxxxxxxxxxxxxxxxx`

## ⚙️ Paso 2: Configurar en tu deployment

### Agregar variable de entorno:
```bash
GITHUB_TOKEN=github_pat_xxxxxxxxxxxxxxxxx
```

### Ejemplos por plataforma:

#### **Railway:**
1. Ve a tu proyecto
2. Variables → Add Variable
3. Name: `GITHUB_TOKEN`
4. Value: `github_pat_xxxxxxxxxxxxxxxxx`

#### **Render:**
1. Environment → Add Environment Variable
2. Key: `GITHUB_TOKEN`
3. Value: `github_pat_xxxxxxxxxxxxxxxxx`

#### **Heroku:**
```bash
heroku config:set GITHUB_TOKEN=github_pat_xxxxxxxxxxxxxxxxx
```

#### **Docker:**
```bash
docker run -e GITHUB_TOKEN=github_pat_xxxxxxxxxxxxxxxxx mybot
```

## 🎯 Paso 3: Verificar funcionamiento

### 1. Redesplegar el bot
### 2. Usar `/start` - debería mostrar:
```
📊 Estado actual: 🟢 GitHub Models API disponible (Gratuito + Premium)
```

### 3. Probar con `/resumen`
### 4. Debería mostrar:
```
📝 Resumen del chat (GitHub Models - GPT-4o-mini):
[resumen de alta calidad]
```

## 💡 Ventajas de GitHub Models API:

✅ **100% Gratuito** (en beta)
✅ **GPT-4o-mini** - calidad excelente
✅ **Sin costos ocultos**
✅ **Límites generosos**
✅ **Integración perfecta con GitHub**
✅ **Acceso preferencial** para usuarios de Copilot

## 🔧 Solución de problemas:

### Error 401 - Unauthorized:
- ✅ Verificar que el token sea correcto
- ✅ Verificar permisos del token
- ✅ Regenerar token si es necesario

### Error 429 - Rate Limited:
- ✅ Esperar unos minutos
- ✅ Los límites son muy generosos en beta

### Sin acceso a GitHub Models:
- ✅ Verificar que tengas acceso a GitHub Copilot
- ✅ Solicitar acceso en: https://github.com/marketplace/models

## 🎉 ¡Una vez configurado tendrás resúmenes de calidad premium completamente gratis!
