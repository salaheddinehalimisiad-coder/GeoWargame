@echo off
rem Wargame - poste commandant BLEU (client reseau)
cd /d "%~dp0"
set "IP=%~1"
if "%IP%"=="" set /p "IP=Adresse IP de l'Arbitre (Entree = 127.0.0.1) : "
if "%IP%"=="" set "IP=127.0.0.1"
echo Connexion du camp Bleu a %IP%:8765...
python main.py --role bleu --connect %IP%:8765
if errorlevel 1 pause
