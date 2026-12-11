# AimSense AI — Asistente Personal de Sensibilidad & Entrenador Táctico

Herramienta de escritorio 100% local, gratuita y sin suscripciones diseñada para optimizar tu sensibilidad y mejorar tu puntería en **múltiples juegos** (**Fortnite**, **Apex Legends**, **Overwatch 2**, **Valorant**, **CS2** y **Rainbow Six Siege**).

## Qué incluye

1. **Buscador IA de Sensibilidad Adaptado por Género (Optimización Bayesiana + Biomecánica)**
   - **Battle Royale / Tracking (Fortnite, Apex, Overwatch 2)**: combina `Box-Fight & Shotgun`, `Tracking 3D & Planeo`, `Wide Flick & Giros` y `Strafe Peek`, e incluye recomendación de **Apuntado (ADS %)** y **Mira (Scope %)** para Fortnite.
   - **FPS Tácticos (Valorant, CS2, R6)**: combina `Micro-Flick`, `Angle Hold`, `Wide Flick & Giros` y `Strafe Peek`.
   - Mide en tiempo real: **Overshoot / Over-track**, **Undershoot / Lag**, **Micro-Jitter**, **Eficiencia de Trazo**, **Tiempo de Reacción**, **TTK** y **% en Objetivo**.
   - Guarda una sensibilidad independiente por cada juego (`game_cm360_map` en `data/profile.json`).

2. **Entrenamiento 3D con Movimiento Relativo Real (`cm/360` y FOV exactos)**
   - **Micro-Flick (Sixshot)**: microajustes de alta precisión a altura de cabeza.
   - **Wide Flick & Giros**: flicks largos alternados y transferencia.
   - **Angle Hold (Peeks)**: enemigos asomándose desde cobertura con oclusión 3D.
   - **Strafe Peek & Click**: objetivos con counter-strafe lateral impredecible.
   - **Tracking 3D & Planeo**: seguimiento continuo con curvas 3D y cambios de altura/profundidad (ideal para AR/SMG y planeo en Fortnite/Apex).
   - **Box-Fight & Shotgun**: duelos cercanos con saltos verticales y flicks rápidos.

3. **Conversor Universal de Sensibilidad**
   - Conversión física exacta preservando `cm/360` y `eDPI` entre **Valorant**, **CS2 / CS:GO**, **Apex Legends**, **Overwatch 2**, **Fortnite (%)** y **Rainbow Six Siege**.

4. **Analíticas y Personalización**
   - Historial local persistente en `data/profile.json`.
   - Personalización completa de mira (crosshair): color, largo, gap, grosor y punto central.

## Descarga rápida para probar (sin instalar Python)

1. Entra a la sección **Releases** (a la derecha en GitHub) y descarga **`AimSense-AI.exe`**.
2. Haz doble clic en `AimSense-AI.exe` (si Windows muestra SmartScreen por ser una app personal sin firma, pulsa **Más información → Ejecutar de todas formas**).
3. El programa guardará tu perfil e historial en una carpeta `data/` junto al `.exe`.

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
