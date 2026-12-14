@echo off
chcp 65001 >nul
cd /d "%~dp0"
setlocal EnableExtensions
title Etabli - atelier d'IA locale

rem =====================================================================
rem  Etabli : lanceur sans elevation, sans registre, sans telechargement.
rem  Glissez-deposez un dossier sur ce fichier pour le proposer a l'ouverture.
rem =====================================================================

set "PYCMD="
rem L'environnement cree par INSTALLER.bat passe en premier.
if exist ".venv\Scripts\python.exe" set "PYCMD=.venv\Scripts\python.exe"
if defined PYCMD goto :suite
python -c "import sys;sys.exit(0 if sys.version_info>=(3,10) else 1)" >nul 2>&1
if not errorlevel 1 set "PYCMD=python"
if defined PYCMD goto :suite
py -3 -c "import sys;sys.exit(0 if sys.version_info>=(3,10) else 1)" >nul 2>&1
if not errorlevel 1 set "PYCMD=py -3"
if defined PYCMD goto :suite

echo.
echo  Aucun Python 3.10+ utilisable n'a ete trouve.
echo  (Le python.exe de WindowsApps est un faux lanceur du Microsoft Store.)
echo.
echo  Installez Python depuis python.org, "Install for me only",
echo  cochez "Add python.exe to PATH", puis relancez START.bat.
echo.
pause
exit /b 1

:suite
%PYCMD% -I -X utf8 start.py %*
if errorlevel 1 (
  echo.
  echo  Etabli s'est arrete avec une erreur ^(voir ci-dessus^).
  pause
)
endlocal
