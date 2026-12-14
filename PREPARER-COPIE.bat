@echo off
chcp 65001 >nul
setlocal EnableExtensions
title Etabli - copie propre pour un autre PC

rem =====================================================================
rem  Prepare une copie d'Etabli pour un autre PC, SANS ce qui est propre
rem  a ce PC-ci :
rem    state\              journal d'audit, sauvegardes, memoire, carte
rem    config\etabli.json  dossiers recents, droits, commande du modele,
rem                        repertoires de la carte (recree par defaut)
rem    .venv\              environnement Python (a refaire : INSTALLER.bat)
rem    __pycache__\        fichiers compiles
rem  Usage : PREPARER-COPIE.bat [dossier de destination]
rem  Sans argument : un dossier "harnais-copie" a cote de celui-ci.
rem  Un dossier existant n'est JAMAIS remplace.
rem =====================================================================

set "SOURCE=%~dp0"
if "%SOURCE:~-1%"=="\" set "SOURCE=%SOURCE:~0,-1%"
set "DEST=%~1"
if not defined DEST set "DEST=%SOURCE%\..\harnais-copie"
for %%I in ("%DEST%") do set "DEST=%%~fI"

if exist "%DEST%" (
  echo.
  echo  Le dossier de destination existe deja : %DEST%
  echo  Par securite, rien n'est copie. Choisissez un dossier qui n'existe pas :
  echo    PREPARER-COPIE.bat E:\etabli
  echo.
  pause
  exit /b 1
)

echo  Copie de %SOURCE%
echo       vers %DEST%
robocopy "%SOURCE%" "%DEST%" /E /XD "%SOURCE%\state" "%SOURCE%\.venv" __pycache__ state.ancien-* /XF "%SOURCE%\config\etabli.json" etabli.ancien-*.json *.pyc /NFL /NDL /NJH /NJS /NP /R:0 /W:0
if errorlevel 8 (
  echo.
  echo  La copie a echoue ^(voir ci-dessus^).
  pause
  exit /b 1
)

echo.
echo  Copie propre prete : %DEST%
echo  Sur le nouveau PC :
echo    1. INSTALLER.bat  ^(modules facultatifs : calcul, PDF, images^)
echo    2. START.bat      ^(reglages par defaut ; la carte et la memoire repartent de zero^)
echo    3. /carte         ^(ajouter les repertoires de ce PC-la, puis Scanner^)
echo  A verifier : config\security.json, section "ask_claude" : le chemin du
echo  script d'aide externe est celui de ce PC-ci.
echo.
pause
exit /b 0
