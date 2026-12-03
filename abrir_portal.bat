@echo off
cd /d "%~dp0"
echo Abrindo o portal de consulta... (feche esta janela para encerrar)
".venv\Scripts\python.exe" -m streamlit run portal.py
pause
