@echo off
rem Al Qarar - Arbitre + Bleu + Rouge sur ce meme PC (3 fenetres reliees par le reseau local 127.0.0.1)
cd /d "%~dp0"
echo [1/3] Arbitre...
start "Al Qarar - Arbitre" python main.py --role arbitre --scenario scenarios\bouclier_anp2025.json
timeout /t 2 /nobreak > nul
echo [2/3] Commandant Bleu...
start "Al Qarar - Bleu" python main.py --role bleu --connect 127.0.0.1:8765
echo [3/3] Commandant Rouge...
start "Al Qarar - Rouge" python main.py --role rouge --connect 127.0.0.1:8765
