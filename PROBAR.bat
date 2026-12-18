@echo off
title Probar Organizador de Musica
cd /d "%~dp0"
set "PY=python"
python -c "import sys" >nul 2>nul
if errorlevel 1 set "PY=py"
%PY% -m pip install -r requirements.txt
if errorlevel 1 goto err
%PY% -m unittest discover -s pruebas -v
if errorlevel 1 goto err
echo.
echo Todas las pruebas pasaron.
pause
exit /b 0
:err
echo.
echo [!] Algo fallo (vea los mensajes de arriba).
pause
exit /b 1
