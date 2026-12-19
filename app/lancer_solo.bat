@echo off
rem Al Qarar - mode solo (1 poste, IA pour le camp Rouge)
cd /d "%~dp0"
python main.py --role solo --scenario scenarios\bouclier_anp2025.json
if errorlevel 1 pause
