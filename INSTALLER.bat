@echo off
chcp 65001 >nul
cd /d "%~dp0"
setlocal EnableExtensions
title Etabli - installation

rem =====================================================================
rem  Etabli : installation des modules facultatifs (calcul, PDF, images)
rem  dans un environnement isole .venv\ a cote de ce fichier.
rem  Sans elevation, sans registre. A relancer sans risque (mise a jour).
rem =====================================================================

set "PYCMD="
rem Un .venv deja utilisable n'a pas besoin du Python du systeme.
if exist ".venv\Scripts\python.exe" goto :venv
python -c "import sys;sys.exit(0 if sys.version_info>=(3,10) else 1)" >nul 2>&1
if not errorlevel 1 set "PYCMD=python"
if defined PYCMD goto :venv
py -3 -c "import sys;sys.exit(0 if sys.version_info>=(3,10) else 1)" >nul 2>&1
if not errorlevel 1 set "PYCMD=py -3"
if defined PYCMD goto :venv

echo.
echo  Aucun Python 3.10+ utilisable n'a ete trouve.
echo  Installez Python depuis python.org, "Install for me only",
echo  cochez "Add python.exe to PATH", puis relancez INSTALLER.bat.
echo.
pause
exit /b 1

:venv
rem Un .venv existant n'est JAMAIS recree, vide ni remplace.
if exist ".venv\Scripts\python.exe" goto :existant
if exist ".venv\" goto :inconnu
echo  Creation de l'environnement .venv ...
%PYCMD% -m venv .venv
if errorlevel 1 goto :echec
".venv\Scripts\python.exe" -m pip install --upgrade pip
goto :pip

:existant
".venv\Scripts\python.exe" -c "import sys;sys.exit(0 if sys.version_info>=(3,10) else 1)" >nul 2>&1
if errorlevel 1 goto :tropvieux
echo  Environnement .venv deja present : il est conserve tel quel.
echo  Verification de ce que l'installation changerait (rien n'est encore installe) ...
".venv\Scripts\python.exe" -I verifier_venv.py requirements.txt
set "VERIF=%errorlevel%"
if "%VERIF%"=="1" goto :echec
if "%VERIF%"=="0" goto :pip
echo.
echo  Ce .venv sert peut-etre a autre chose : changer ces versions peut le casser.
choice /c ON /n /m "  Modifier quand meme ces modules ? [O]ui / [N]on : "
if errorlevel 2 goto :abandon

:pip
echo  Installation des modules (sympy, numpy, scipy, matplotlib, pymupdf, pypdf, Pillow) ...
rem Sans --upgrade : un paquet deja installe a une version acceptable reste tel quel.
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto :echec

echo.
echo  Installation terminee. Lancez START.bat : il utilisera .venv automatiquement.
echo.
pause
exit /b 0

:abandon
echo.
echo  Installation annulee : le .venv n'a pas ete modifie.
echo  Pour garder cet environnement intact, renommez-le (ex. .venv-autre) et
echo  relancez INSTALLER.bat : un nouveau .venv sera cree pour Etabli.
echo.
pause
exit /b 1

:inconnu
echo.
echo  Un dossier .venv existe deja mais ne contient pas Scripts\python.exe.
echo  Par securite, l'installation ne le modifie pas. Verifiez son contenu,
echo  renommez-le ou supprimez-le vous-meme, puis relancez INSTALLER.bat.
echo.
pause
exit /b 1

:tropvieux
echo.
echo  Le .venv existant utilise un Python plus ancien que 3.10 ; il n'est pas modifie.
echo  Renommez-le ou supprimez-le vous-meme, puis relancez INSTALLER.bat.
echo.
pause
exit /b 1

:echec
echo.
echo  L'installation a echoue (voir ci-dessus). Etabli fonctionne quand meme
echo  sans ces modules : seuls le calcul, les PDF et la reduction d'images manqueront.
echo.
pause
exit /b 1
