@echo off
cd /d "%~dp0"
echo Bot do Telegram em execucao... (feche esta janela para encerrar)
".venv\Scripts\python.exe" telegram_bot.py
pause
