@echo off
cd /d "%~dp0"

if not exist "organizador_musica.py" goto sinarchivos
if not exist "version.py" goto sinarchivos
if not exist "requirements.txt" goto sinarchivos

set "PY=python"
python -c "import sys" >nul 2>nul
if errorlevel 1 set "PY=py"
%PY% -c "import sys" >nul 2>nul
if errorlevel 1 goto sinpython
%PY% -c "import tkinter" >nul 2>nul
if errorlevel 1 goto sintk

rem El numero de version se toma de version.py (unico lugar donde se cambia)
set "VER="
for /f "delims=" %%V in ('%PY% -c "from version import VERSION; print(VERSION)"') do set "VER=%%V"
if not defined VER goto sinarchivos

title Crear "Organizador de Musica.exe" v%VER%
echo ==========================================================
echo   Creando el ejecutable portable de Organizador de Musica v%VER%
echo   (solo se hace UNA vez; necesita Python e internet)
echo ==========================================================

echo Instalando componentes (versiones fijas de requirements.txt)...
%PY% -m pip install -r requirements.txt
if errorlevel 1 goto errpip
%PY% -c "import mutagen, PIL.ImageTk, tkinterdnd2, sv_ttk" >nul 2>nul
if errorlevel 1 goto errpip

echo.
echo Probando el programa (pruebas automaticas)...
%PY% -m unittest discover -s pruebas
if errorlevel 1 goto errtest

echo.
echo Construyendo el .exe (1-2 minutos)...
%PY% -m PyInstaller --onefile --windowed --clean --noconfirm --collect-all tkinterdnd2 --collect-all sv_ttk --icon=icono.ico --add-data=icono.ico;. --name "Organizador de Musica" organizador_musica.py
if errorlevel 1 goto errbuild
if not exist "dist\Organizador de Musica.exe" goto errbuild

move /y "dist\Organizador de Musica.exe" "."
if errorlevel 1 goto errmove
rmdir /s /q build >nul 2>nul
rmdir /s /q dist >nul 2>nul
del /q "Organizador de Musica.spec" >nul 2>nul

echo.
echo ==========================================================
echo   LISTO: "Organizador de Musica.exe" v%VER% esta en esta carpeta.
echo   Ya no necesita Python. Se puede copiar a cualquier lugar.
echo   Clic derecho del Explorador: activelo en Opciones dentro del programa.
echo ==========================================================
pause
exit /b 0

:sinarchivos
echo [!] Faltan archivos. Extraiga TODO el .zip y ejecute este archivo
echo     desde la carpeta extraida.
pause
exit /b 1

:sinpython
echo [!] No se encontro Python.
echo     Descarguelo de https://www.python.org/downloads/
echo     y al instalar MARQUE la casilla "Add Python to PATH".
pause
exit /b 1

:sintk
echo [!] Su Python no tiene Tkinter (la parte grafica).
echo     Reinstale Python dejando marcada la opcion "tcl/tk and IDLE".
pause
exit /b 1

:errpip
echo.
echo [!] Algun componente no se instalo bien. Revise su conexion a internet.
pause
exit /b 1

:errtest
echo.
echo [!] Alguna prueba automatica fallo (vea los mensajes de arriba).
echo     No se creo el programa. Envie esos mensajes para revisarlo.
pause
exit /b 1

:errbuild
echo.
echo [!] Hubo un error al construir el programa (vea los mensajes de arriba).
pause
exit /b 1

:errmove
echo.
echo [!] No se pudo reemplazar "Organizador de Musica.exe".
echo     Cierre el programa si esta abierto y ejecute este archivo de nuevo.
pause
exit /b 1
