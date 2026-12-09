@echo off
cd /d "%~dp0"
echo Gerando todos os relatorios (diretoria com IA, departamentos e unidades)...
echo.
".venv\Scripts\python.exe" gerar_relatorio.py --modelo todos
echo.
echo Pronto. Arquivos em data\output (abra email.html e o PDF gestao_AAAAMMDD.pdf).
pause
