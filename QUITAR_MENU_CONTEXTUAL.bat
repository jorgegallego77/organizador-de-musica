@echo off
title Quitar el menu contextual de Organizador de Musica
echo Quitando "Organizar con Organizador de Musica" del clic derecho del Explorador...
for %%K in ("Directory\shell" "Directory\Background\shell" "Drive\shell" "SystemFileAssociations\.mp3\shell" "SystemFileAssociations\.flac\shell" "SystemFileAssociations\.m4a\shell" "SystemFileAssociations\.ogg\shell" "SystemFileAssociations\.opus\shell") do (
    reg delete "HKCU\Software\Classes\%%~K\OrganizadorMusica" /f >nul 2>nul
)
echo Listo. Si la opcion sigue apareciendo, cierre y vuelva a abrir el Explorador.
pause
exit /b 0
