@echo off
cd /d "%~dp0"
echo === AimSense AI - Instalador para pruebas ===
echo Creando entorno virtual e instalando dependencias...
python -m venv .venv
if errorlevel 1 (
    echo [ERROR] No se encontro Python 3.10+ en el sistema.
    echo Instala Python desde https://www.python.org/downloads/ marcando "Add python.exe to PATH".
    pause
    exit /b 1
)
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
echo.
echo Instalacion completada! Ya puedes abrir el programa con run_aimsense.bat
pause
