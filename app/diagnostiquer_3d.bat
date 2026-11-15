@echo off
cd /d "%~dp0"
echo ===== Diagnostic PySide6 / QtQuick3D ===== > diagnostic_3d_log.txt
echo. >> diagnostic_3d_log.txt
echo --- python --version --- >> diagnostic_3d_log.txt
python --version >> diagnostic_3d_log.txt 2>&1
echo. >> diagnostic_3d_log.txt
echo --- pip show PySide6 --- >> diagnostic_3d_log.txt
python -m pip show PySide6 >> diagnostic_3d_log.txt 2>&1
echo. >> diagnostic_3d_log.txt
echo --- pip show PySide6-Essentials --- >> diagnostic_3d_log.txt
python -m pip show PySide6-Essentials >> diagnostic_3d_log.txt 2>&1
echo. >> diagnostic_3d_log.txt
echo --- pip show PySide6-Addons --- >> diagnostic_3d_log.txt
python -m pip show PySide6-Addons >> diagnostic_3d_log.txt 2>&1
echo. >> diagnostic_3d_log.txt
echo --- test import QtQuick3D (avant) --- >> diagnostic_3d_log.txt
python -c "from PySide6.QtQuick3D import QQuick3DGeometry; print('OK QtQuick3D importable')" >> diagnostic_3d_log.txt 2>&1
echo. >> diagnostic_3d_log.txt
echo --- reinstallation PySide6-Addons ^(<6.12^) --- >> diagnostic_3d_log.txt
python -m pip install --force-reinstall "PySide6-Addons>=6.7,<6.12" >> diagnostic_3d_log.txt 2>&1
echo. >> diagnostic_3d_log.txt
echo --- test import QtQuick3D (apres) --- >> diagnostic_3d_log.txt
python -c "from PySide6.QtQuick3D import QQuick3DGeometry; print('OK QtQuick3D importable')" >> diagnostic_3d_log.txt 2>&1
echo. >> diagnostic_3d_log.txt
echo ===== FIN ===== >> diagnostic_3d_log.txt
type diagnostic_3d_log.txt
echo.
echo Termine. Log dans diagnostic_3d_log.txt
pause
