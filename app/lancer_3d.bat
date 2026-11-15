@echo off
cd /d "%~dp0"
echo Lancement WarGame avec relief 3D...
python main.py --scenario scenarios\mookow2025_original.json > lancement_log.txt 2>&1
echo.
echo ===== Fin (code %errorlevel%) - voir lancement_log.txt =====
pause
