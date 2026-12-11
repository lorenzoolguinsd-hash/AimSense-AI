# AimSense Lab — Calibración Bayesiana & Entrenamiento Progresivo

Herramienta de escritorio 100% local, gratuita y sin suscripciones diseñada para optimizar tu sensibilidad mediante **Optimización Bayesiana (Gaussian Process)** y **análisis biomecánico** en **múltiples juegos** (**Fortnite**, **Apex Legends**, **Overwatch 2**, **Valorant**, **CS2** y **Rainbow Six Siege**).

## Qué incluye

1. **Programa Progresivo de 5 Etapas (con ajuste adaptativo por etapa)**
   - **Etapa 1 · Control Puro:** `Tracking Puro 3D` (sin arma ni clics) para medir fluidez base.
   - **Etapa 2 · Cadencia y Anti-Spam:** tiros semi-automáticos con límite de cadencia real.
   - **Etapa 3 · Control de Bloom:** solo dispersión dinámica (first-shot accuracy + control de ráfagas).
   - **Etapa 4 · Control de Recoil:** `Tracking + Disparo` sobre objetivos con HP compensando retroceso.
   - **Etapa 5 · Combate Pro Completo:** recoil + bloom + munición + recarga `[R]` y mira lejana.
   - También incluye **Calibración Rápida Bayesiana** (sin recoil ni bloom) y exportación completa a **`.txt`** (`Descargar .TXT`).

2. **Entrenamiento Libre con Dificultad, Armas y Reglas**
   - **3 Dificultades:** `Principiante`, `Intermedio` y `Difícil (Pro)` (escalan tamaño, velocidad, recoil y bloom).
   - **Armas reales:** `Sin arma` (Tracking Puro), `Pistola Táctica (Semi)`, `Escopeta Pump (Semi)`, `Fusil AR (Auto)`, `Subfusil SMG (Auto)` y `Francotirador (Scope)` con cadencia anti-spam, cargador y recarga `[R]`.
   - **4 Reglas de Mecánica:** `Puro`, `Solo Bloom`, `Solo Recoil` y `Completo`.
   - **8 Escenarios 3D:** `Micro-Flick`, `Wide Flick & Giros`, `Angle Hold`, `Strafe Peek`, `Tracking Puro 3D`, `Tracking + Disparo`, `Box-Fight & Shotgun` y `Mira / Scope Lejana`.
   - **Warmup Diario (3m):** rutina guiada de 4 rondas encadenadas (40s c/u) con tu sensibilidad actual.

3. **Conversor Universal de Sensibilidad**
   - Conversión física exacta preservando `cm/360` y `eDPI` entre **Valorant**, **CS2 / CS:GO**, **Apex Legends**, **Overwatch 2**, **Fortnite (%)** y **Rainbow Six Siege**.

4. **Analíticas Multi-Día, Audio Táctico y Personalización**
   - Comparativa Día 1 vs Hoy, precisión media, tendencia Overshoot/Undershoot y exportación **`Exportar Historial (.CSV)`** compatible con Excel.
   - **Audio táctico procedural** (`disparo`, `hitmarker`, `headshot`, `recarga`, `bloqueo anti-spam`) con interruptor **Sonido ON/OFF** en `Ajustes` (sin archivos externos).
   - Historial y ajustes persistentes en `%LOCALAPPDATA%\AimSenseLab\profile.json`, selector de resoluciones (`1280×720`, `1366×768`, `1600×900`, `1920×1080`, `2560×1440`), pantalla completa adaptativa (`F11`) y mira configurable.

## Descarga rápida para probar (sin instalar Python)

1. Entra a la sección **Releases** (a la derecha en GitHub) y descarga **`AimSense-AI.exe`**.
2. Haz doble clic en `AimSense-AI.exe` (si Windows muestra SmartScreen por ser una app personal sin firma, pulsa **Más información → Ejecutar de todas formas**).
3. El programa guardará automáticamente tu perfil e historial en `%LOCALAPPDATA%\AimSenseLab\profile.json` (mantiene tus ajustes entre versiones del `.exe`).

## Instalación rápida desde código fuente (opcional)

1. Instala **Python 3.10+** (marcando **"Add python.exe to PATH"** en el instalador).
2. Haz doble clic en `setup_amigos.bat` (crea el entorno virtual `.venv` e instala las dependencias automáticamente).

## Cómo ejecutarlo

Haz doble clic en `run_aimsense.bat` o ejecuta desde PowerShell en esta carpeta:

```powershell
.\.venv\Scripts\python.exe main.py
```

## Cómo correr los tests

```powershell
.\.venv\Scripts\pytest.exe
```
