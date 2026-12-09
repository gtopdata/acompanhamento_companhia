@echo off
cd /d "%~dp0"
echo 1/2 Gerando relatorio da diretoria com IA...
".venv\Scripts\python.exe" gerar_relatorio.py --modelo diretoria
if errorlevel 1 goto erro
echo.
echo 2/2 Enviando SOMENTE para o EMAIL_TESTE pelo n8n...
".venv\Scripts\python.exe" enviar_manifesto.py --enviar --webhook --exigir-teste
goto fim
:erro
echo Falha ao gerar o relatorio.
:fim
pause
