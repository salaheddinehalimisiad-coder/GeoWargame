@echo off
rem Al Qarar - autorise le reseau multi-postes dans le pare-feu Windows (a lancer UNE fois sur chaque PC).
rem Ouvre les ports TCP 8765 (parties, TLS), 8443 (web joueurs, HTTPS), 8080 (page d'import du certificat)
rem et le port UDP 8766 (detection automatique de l'Arbitre),
rem uniquement pour les reseaux prives (Wi-Fi de confiance), pas pour les reseaux publics.
net session >nul 2>&1
if errorlevel 1 (
    echo Droits administrateur requis : Windows va demander une confirmation.
    powershell -Command "Start-Process '%~f0' -Verb RunAs"
    exit /b
)
netsh advfirewall firewall delete rule name="Al Qarar - parties (TCP 8765)" >nul 2>&1
netsh advfirewall firewall delete rule name="Al Qarar - detection (UDP 8766)" >nul 2>&1
netsh advfirewall firewall delete rule name="Al Qarar - web joueurs (TCP 8080)" >nul 2>&1
netsh advfirewall firewall delete rule name="Al Qarar - web chiffre (TCP 8443)" >nul 2>&1
netsh advfirewall firewall add rule name="Al Qarar - parties (TCP 8765)" dir=in action=allow protocol=TCP localport=8765 profile=private
netsh advfirewall firewall add rule name="Al Qarar - detection (UDP 8766)" dir=in action=allow protocol=UDP localport=8766 profile=private
netsh advfirewall firewall add rule name="Al Qarar - web joueurs (TCP 8080)" dir=in action=allow protocol=TCP localport=8080 profile=private
netsh advfirewall firewall add rule name="Al Qarar - web chiffre (TCP 8443)" dir=in action=allow protocol=TCP localport=8443 profile=private
echo.
echo Pare-feu configure. Verifiez que le Wi-Fi est en profil "Prive" (Parametres > Reseau > Wi-Fi > Profil reseau).
pause
