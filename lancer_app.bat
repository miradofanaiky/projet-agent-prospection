@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Démarrage de l'Agent IA de Prospection B2B sur http://localhost:8501 ...
"%LOCALAPPDATA%\Programs\Python\Python312\python.exe" -m streamlit run app.py --server.port 8501 --browser.gatherUsageStats false
pause
