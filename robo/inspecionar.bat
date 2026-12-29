@echo off
REM Roda o inspetor de telas do INTERFOCUS (somente leitura).
REM Uso: deixe a tela que quer mapear aberta no i-Manager e clique duas vezes aqui.
REM O segundo parametro define o nome do relatorio, ex.: inspecionar.bat telas-busca.txt

setlocal
set PYTHON=%LOCALAPPDATA%\Programs\Python\Python312\python.exe
set SAIDA=%~1
if "%SAIDA%"=="" set SAIDA=telas-interfocus.txt

if not exist "%PYTHON%" (
    echo ERRO: Python nao encontrado em %PYTHON%
    pause
    exit /b 1
)

"%PYTHON%" "%~dp0inspetor.py" --saida "%~dp0%SAIDA%"

echo.
pause
