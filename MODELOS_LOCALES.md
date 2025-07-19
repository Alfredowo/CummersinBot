# 🧠 Guía de Modelos Locales

## 📋 ¿Qué son los modelos locales?

Los modelos locales te permiten generar resúmenes **sin conexión a internet** y **sin API keys**, usando IA que se ejecuta directamente en tu servidor.

## ✅ Ventajas

- **🔒 Privacidad total**: Los datos nunca salen de tu servidor
- **🌐 Sin internet**: Funciona completamente offline
- **💰 Gratis**: Sin costos de API después de la descarga
- **⚡ Rápido**: No hay latencia de red
- **🎯 Personalizable**: Puedes usar diferentes modelos

## ❌ Desventajas

- **💾 Espacio**: Requiere 1-2GB de espacio en disco
- **🖥️ RAM**: Necesita 4-8GB de RAM disponible
- **⏱️ Descarga inicial**: Puede tardar 10-30 minutos la primera vez
- **🔄 Calidad**: Menor que GPT-4, pero mejor que análisis básico

## 🛠️ Instalación

### 1. Instalar dependencias

```bash
pip install torch transformers sentencepiece accelerate
```

### 2. Primera ejecución

El bot descargará automáticamente el modelo la primera vez:

```
/local  # Comando para gestionar modelos locales
```

## 🤖 Modelos disponibles

El bot intentará cargar en este orden:

1. **facebook/bart-large-cnn** (~1.6GB)
   - Excelente para resúmenes
   - Calidad muy alta
   - Recomendado para servidores potentes

2. **google/flan-t5-base** (~990MB)
   - Buena calidad general
   - Menos uso de memoria
   - Buen balance calidad/recursos

3. **sshleifer/distilbart-cnn-12-6** (~1.2GB)
   - Versión optimizada de BART
   - Más rápido
   - Buena calidad

4. **microsoft/DialoGPT-medium** (~800MB)
   - Especializado en conversaciones
   - Menor tamaño
   - Para servidores con poca RAM

## 🖥️ Requisitos del sistema

### Mínimo
- **RAM**: 4GB libres
- **Disco**: 2GB libres
- **CPU**: Cualquier CPU moderna

### Recomendado
- **RAM**: 8GB+ libres
- **Disco**: 5GB+ libres
- **GPU**: NVIDIA con CUDA (opcional, acelera mucho)

### Con GPU NVIDIA
```bash
# Instalar PyTorch con CUDA
pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu118
```

## 📊 Rendimiento esperado

| Modelo | Tamaño | RAM | CPU Time | GPU Time | Calidad |
|--------|--------|-----|----------|----------|---------|
| BART-large | 1.6GB | 6-8GB | 30-60s | 3-10s | ⭐⭐⭐⭐⭐ |
| FLAN-T5-base | 990MB | 4-6GB | 20-40s | 2-8s | ⭐⭐⭐⭐ |
| DistilBART | 1.2GB | 5-7GB | 25-45s | 3-9s | ⭐⭐⭐⭐ |
| DialoGPT | 800MB | 3-5GB | 15-30s | 2-6s | ⭐⭐⭐ |

## 🚀 Comandos útiles

```bash
# Probar modelo local
/local

# Comparar todos los modelos
/test

# Ver estado del sistema
/status
```

## 🔧 Troubleshooting

### Error: "torch not found"
```bash
pip install torch --index-url https://download.pytorch.org/whl/cpu
```

### Error: "Out of memory"
- Cierra otras aplicaciones
- Usa un modelo más pequeño (DialoGPT)
- Aumenta swap/memoria virtual

### Error: "Model download failed"
- Verifica conexión a internet
- Libera espacio en disco
- Prueba más tarde (servidores de Hugging Face ocupados)

### Modelo muy lento
- Considera usar GPU
- Usa un modelo más pequeño
- Verifica que no compita con otros procesos

## 📈 Mejores prácticas

1. **Primera instalación**: Hazla en horarios de poco tráfico
2. **Monitoreo**: Vigila uso de RAM y CPU
3. **Backup**: Los modelos se guardan en `~/.cache/huggingface/`
4. **Updates**: Los modelos se actualizan automáticamente

## 🔄 Actualización de modelos

```python
# Forzar descarga de nuevo modelo
modelo_local_transformers.cargar_modelo(forzar_descarga=True)
```

## 📞 Soporte

Si tienes problemas:
1. Revisa logs del bot
2. Verifica recursos del sistema
3. Prueba con modelo más pequeño
4. Considera usar solo APIs externas

---

💡 **Tip**: Empieza con `google/flan-t5-base` para probar, luego actualiza a `facebook/bart-large-cnn` si tienes recursos suficientes.
