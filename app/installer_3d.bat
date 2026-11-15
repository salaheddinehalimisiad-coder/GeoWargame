@echo off
cd /d "%~dp0"
echo ============================================================
echo   INSTALLATION DE QtQuick3D (PySide6-Addons, ~168 Mo)
echo   NE FERMEZ PAS cette fenetre et N APPUYEZ sur AUCUNE touche
echo   avant le message "TERMINE". Patientez 2 a 5 minutes.
echo ============================================================
echo.
del /q install_3d_log.txt 2^>nul
python -m pip install --force-reinstall "PySide6-Addons>=6.7,<6.12" > install_3d_log.txt 2>&1
echo. >> install_3d_log.txt
echo --- test import QtQuick3D --- >> install_3d_log.txt
python -c "from PySide6.QtQuick3D import QQuick3DGeometry; print('RESULTAT: QtQuick3D OK')" >> install_3d_log.txt 2>&1
echo ===== INSTALL_TERMINE ===== >> install_3d_log.txt
type install_3d_log.txt
echo.
echo ============================================================
echo   TERMINE. Dites "fait" dans le chat.
echo ============================================================
pause
