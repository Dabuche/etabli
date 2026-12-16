@echo off
chcp 65001 >nul
cd /d "%~dp0"
setlocal EnableExtensions
title Etabli - mise a jour

rem =====================================================================
rem  Recupere la derniere version d'Etabli depuis son depot git (GitHub).
rem  Ne touche pas a ce qui est propre a ce PC : state\, config\etabli.json
rem  et .venv\ sont hors de git. Refuse si des fichiers d'Etabli ont ete
rem  modifies a la main (rien n'est ecrase).
rem =====================================================================

where git >nul 2>&1
if errorlevel 1 (
  echo.
  echo  git est introuvable. Installez Git pour Windows : https://git-scm.com
  echo.
  pause
  exit /b 1
)
if not exist ".git\" (
  echo.
  echo  Ce dossier n'est pas un clone git. Installez Etabli avec :
  echo    git clone ADRESSE_DU_DEPOT etabli
  echo.
  pause
  exit /b 1
)

echo  Recherche de la derniere version ...
git pull --ff-only
if errorlevel 1 (
  echo.
  echo  Mise a jour impossible : des fichiers d'Etabli ont ete modifies sur ce PC,
  echo  ou la connexion a echoue. Rien n'a ete ecrase. Voir : git status
  echo.
  pause
  exit /b 1
)
echo.
git log -1 --format="  Version installee : %%h  %%s  (%%cd)" --date=short
echo.
echo  Si requirements.txt a change, relancez INSTALLER.bat.
echo.
pause
