@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist venv\Scripts\python.exe (
    python --version >nul 2>&1 || (echo Python est introuvable. Installe-le depuis python.org en cochant "Add Python to PATH". & pause & exit /b 1)
    echo Création de l'environnement virtuel...
    python -m venv venv || (echo Impossible de créer l'environnement virtuel. & pause & exit /b 1)
)
venv\Scripts\python -m pip --version >nul 2>&1
if errorlevel 1 (
    echo Réparation de pip dans l'environnement virtuel...
    venv\Scripts\python -m ensurepip --upgrade
    if errorlevel 1 (
        echo Recréation de l'environnement virtuel...
        python --version >nul 2>&1 || (echo Python est introuvable. & pause & exit /b 1)
        rmdir /s /q venv
        python -m venv venv || (echo Impossible de recréer l'environnement virtuel. & pause & exit /b 1)
    )
)
echo Installation / mise à jour (la première fois prend quelques minutes)...
venv\Scripts\python -m pip install --disable-pip-version-check -U flask "yt-dlp[default]" static-ffmpeg deno
if errorlevel 1 (
    echo Mise à jour impossible, vérification de la version installée...
    venv\Scripts\python -c "import flask, yt_dlp, static_ffmpeg" >nul 2>&1 || (echo Dépendances manquantes. Vérifie ta connexion Internet et relance lancer.bat. & pause & exit /b 1)
)
echo Laisse cette fenêtre ouverte. Ferme-la pour arrêter.
venv\Scripts\python app.py
pause
