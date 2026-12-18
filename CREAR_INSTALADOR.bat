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

title Crear el instalador de "Organizador de Musica" v%VER%
echo ==========================================================
echo   Crear el INSTALADOR de Organizador de Musica - version %VER%
echo   Resultado: Instalador\Instalar Organizador de Musica v%VER%.exe
echo   (necesita Python, Inno Setup e internet solo esta vez)
echo ==========================================================
echo.
if not exist "OrganizadorMusica.iss" goto sinarchivos

:buscarinno
set "ISCC="
for %%P in ("%ProgramFiles(x86)%\Inno Setup 7\ISCC.exe" "%ProgramFiles%\Inno Setup 7\ISCC.exe" "%LOCALAPPDATA%\Programs\Inno Setup 7\ISCC.exe" "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" "%ProgramFiles%\Inno Setup 6\ISCC.exe" "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe") do (
    if not defined ISCC if exist "%%~P" set "ISCC=%%~P"
)
if not defined ISCC for /f "delims=" %%I in ('where iscc 2^>nul') do if not defined ISCC set "ISCC=%%I"
if defined ISCC goto conInno
if defined YA_INTENTO goto sininno
echo No encontre Inno Setup en este computador.
where winget >nul 2>nul
if errorlevel 1 goto sininno
choice /C SN /M "Desea instalarlo ahora (gratis, con winget)"
if errorlevel 2 goto sininno
winget install --id JRSoftware.InnoSetup -e --accept-package-agreements --accept-source-agreements
set "YA_INTENTO=1"
goto buscarinno

:conInno
echo Inno Setup encontrado: "%ISCC%"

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
echo Construyendo el programa (1-2 minutos)...
%PY% -m PyInstaller --onedir --windowed --clean --noconfirm --collect-all tkinterdnd2 --collect-all sv_ttk --icon=icono.ico --add-data=icono.ico;. --name "Organizador de Musica" organizador_musica.py
if errorlevel 1 goto errbuild
if not exist "dist\Organizador de Musica\Organizador de Musica.exe" goto errbuild

echo.
echo Creando el instalador con Inno Setup...
"%ISCC%" "/DMyAppVersion=%VER%" "OrganizadorMusica.iss"
if errorlevel 1 goto errinno

rmdir /s /q build >nul 2>nul
rmdir /s /q dist >nul 2>nul
del /q "Organizador de Musica.spec" >nul 2>nul

echo.
echo ==========================================================
echo   LISTO. El instalador esta en la carpeta "Instalador":
echo      Instalar Organizador de Musica v%VER%.exe
echo   Doble clic para instalar. No pide permisos de administrador.
echo   Se desinstala desde Configuracion, Aplicaciones.
echo ==========================================================
start "" explorer "%~dp0Instalador"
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

:sininno
echo.
echo [!] Se necesita Inno Setup (gratuito) para crear el instalador.
echo     Descarguelo de https://jrsoftware.org/isdl.php , instalelo
echo     y vuelva a ejecutar este archivo.
pause
exit /b 1

:errinno
echo.
echo [!] Inno Setup no pudo crear el instalador (vea los mensajes de arriba).
pause
exit /b 1
