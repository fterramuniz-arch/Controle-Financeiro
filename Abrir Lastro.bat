@echo off
chcp 65001 >nul
title Lastro
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
  echo.
  echo  Nao achei o Python neste computador.
  echo  Instale o Python marcando a caixinha "Add python.exe to PATH" e tente de novo.
  echo.
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo.
  echo  Preparando o Lastro pela primeira vez. Isso leva 1 ou 2 minutos...
  echo.
  python -m venv .venv
)

fc /b requirements.txt ".venv\requisitos-instalados.txt" >nul 2>nul
if errorlevel 1 (
  echo  Instalando as pecas do app...
  ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements.txt
  if errorlevel 1 (
    echo.
    echo  Deu erro na instalacao. Tire um print desta tela e mande para o Claude.
    pause
    exit /b 1
  )
  copy /y requirements.txt ".venv\requisitos-instalados.txt" >nul
)

start "" ".venv\Scripts\pythonw.exe" -m lastro
exit /b 0
