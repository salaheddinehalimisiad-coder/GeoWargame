@echo off
rem Al Qarar - poste commandant ROUGE (client reseau)
rem Sans argument : la fenetre de connexion detecte automatiquement l'Arbitre sur le meme Wi-Fi.
rem Mode historique SANS authentification : accepte UNIQUEMENT sur le poste Arbitre (127.0.0.1).
rem Sur plusieurs PC, utiliser lancer_al_qarar.bat (page de connexion) ou le lien web de l Arbitre.
cd /d "%~dp0"
if "%~1"=="" (
    python main.py --role rouge
) else (
    python main.py --role rouge --connect %~1:8765
)
if errorlevel 1 pause
