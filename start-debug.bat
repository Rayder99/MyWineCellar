@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\activate.bat" (
    echo Virtuelle Umgebung .venv wurde nicht gefunden.
    echo Erstelle sie mit: py -m venv .venv
    exit /b 1
)

call ".venv\Scripts\activate.bat"
if errorlevel 1 exit /b 1

python -m flask --app mywinecellar run --debug
