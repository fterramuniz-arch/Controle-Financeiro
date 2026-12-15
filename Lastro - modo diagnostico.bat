@echo off
chcp 65001 >nul
title Lastro - modo diagnostico
cd /d "%~dp0"
echo.
echo  Abrindo o Lastro com esta janela aberta para mostrar erros.
echo  Se algo der errado, tire um print desta tela e mande para o Claude.
echo.
if not exist ".venv\Scripts\python.exe" (
  echo  Abra primeiro o arquivo "Abrir Lastro.bat".
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m lastro
echo.
pause
