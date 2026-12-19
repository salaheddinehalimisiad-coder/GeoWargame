@echo off
rem Al Qarar - lancement standard (page de connexion : Arbitre ou Joueur)
cd /d "%~dp0"
python main.py
if errorlevel 1 pause
