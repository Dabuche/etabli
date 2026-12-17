@echo off
chcp 65001 >nul
cd /d "%~dp0"
setlocal EnableExtensions
set "PYTHONIOENCODING=utf-8"
title Etabli - mise a jour

rem =====================================================================
rem  Recupere la derniere version d'Etabli depuis son depot (GitHub) avec
rem  la bibliotheque Python dulwich : le programme Git n'est PAS necessaire.
rem  Marche aussi sur un dossier venu d'un zip (il est rattache au depot).
rem  Ne touche pas a ce qui est propre a ce PC : state\, config\etabli.json
rem  et .venv\ sont hors de git. Refuse si des fichiers d'Etabli ont ete
rem  modifies a la main (rien n'est ecrase).
rem  Autre adresse de depot (Bitbucket...) : 1re ligne de config\depot.txt.
rem =====================================================================

set "PY="
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
if not defined PY where py >nul 2>&1 && set "PY=py -3"
if not defined PY where python >nul 2>&1 && set "PY=python"
if not defined PY (
  echo.
  echo  Python est introuvable. Lancez d'abord INSTALLER.bat.
  echo.
  pause
  exit /b 1
)

%PY% -c "import dulwich" >nul 2>&1
if errorlevel 1 (
  echo  Installation de dulwich ^(bibliotheque git en Python, une seule fois^) ...
  %PY% -m pip install dulwich
  if errorlevel 1 (
    echo.
    echo  Installation de dulwich impossible : verifiez la connexion ^(VPN, proxy^).
    echo.
    pause
    exit /b 1
  )
)

echo.
%PY% -I mettre_a_jour.py
if errorlevel 1 (
  echo.
  echo  La mise a jour a echoue ^(voir ci-dessus^). Rien n'a ete ecrase.
  echo.
  pause
  exit /b 1
)
echo.
echo  Si requirements.txt a change, relancez INSTALLER.bat.
echo  Fermez puis relancez Etabli pour utiliser la nouvelle version.
echo.
pause
