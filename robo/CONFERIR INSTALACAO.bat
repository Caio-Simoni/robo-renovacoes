@echo off
REM ============================================================
REM  CONFERIR INSTALACAO
REM
REM  Para quando a janela "nao abre" e ninguem sabe por que.
REM  Nao toca no i-Manager e nao grava nada no sistema: so olha a
REM  maquina e escreve um relatorio.
REM
REM  Clique duas vezes. No fim, mande o arquivo
REM  diagnostico-instalacao.txt para o Caio.
REM ============================================================

setlocal
chcp 1252 >nul
cd /d "%~dp0"

set RELATORIO=%~dp0diagnostico-instalacao.txt

echo ============================================================ > "%RELATORIO%"
echo  DIAGNOSTICO DA INSTALACAO >> "%RELATORIO%"
echo  %DATE% %TIME%  -  maquina %COMPUTERNAME%  -  usuario %USERNAME% >> "%RELATORIO%"
echo ============================================================ >> "%RELATORIO%"
echo. >> "%RELATORIO%"
echo Pasta: %~dp0 >> "%RELATORIO%"
echo. >> "%RELATORIO%"

echo.
echo Conferindo... isso leva alguns segundos.
echo.

REM --- Os arquivos do programa estao todos aqui? ---------------
echo --- ARQUIVOS DO PROGRAMA --- >> "%RELATORIO%"
set FALTOU=
for %%A in (
    interface.py robo.py ui.py config.py parada.py planilha.py
    conferir.py diagnostico.py resultado.py logo.png
) do (
    if exist "%~dp0%%A" (
        echo   ok       %%A >> "%RELATORIO%"
    ) else (
        echo   FALTA    %%A >> "%RELATORIO%"
        set FALTOU=1
    )
)
echo. >> "%RELATORIO%"

REM --- Onde esta o Python? -------------------------------------
echo --- PYTHON --- >> "%RELATORIO%"
set PYTHON=
for %%P in (
    "%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
    "%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
    "%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
    "%ProgramFiles%\Python312\python.exe"
    "%ProgramFiles%\Python313\python.exe"
    "%ProgramFiles%\Python311\python.exe"
) do if exist %%P set PYTHON=%%P
if "%PYTHON%"=="" (
    for /f "delims=" %%P in ('where python 2^>nul') do if not defined PYTHON set PYTHON="%%P"
)

if "%PYTHON%"=="" (
    echo   NAO ENCONTRADO em nenhum lugar conhecido. >> "%RELATORIO%"
    echo   Rode o INSTALAR.bat. >> "%RELATORIO%"
    goto :fim
)

echo   executavel: %PYTHON% >> "%RELATORIO%"
%PYTHON% -c "import sys; print('  versao:', sys.version.split()[0]); print('  64 bits:', sys.maxsize > 2**32)" >> "%RELATORIO%" 2>&1
echo. >> "%RELATORIO%"

REM --- As bibliotecas ------------------------------------------
echo --- BIBLIOTECAS --- >> "%RELATORIO%"
for %%M in (tkinter pywinauto comtypes openpyxl PIL) do (
    %PYTHON% -c "import %%M" 2>nul && (echo   ok       %%M >> "%RELATORIO%") || (echo   FALTA    %%M >> "%RELATORIO%")
)
echo. >> "%RELATORIO%"

REM --- Os modulos do proprio robo ------------------------------
echo --- MODULOS DO ROBO --- >> "%RELATORIO%"
for %%M in (config parada registro motivos planilha continuacao ui robo atualizador ana_planilha ana ambiente avisar janela interface) do (
    %PYTHON% -c "import %%M" 2>nul && (echo   ok       %%M >> "%RELATORIO%") || (echo   FALHOU   %%M >> "%RELATORIO%")
)
echo. >> "%RELATORIO%"

REM --- O erro completo, quando algum modulo falhou --------------
echo --- DETALHE DO ERRO, SE HOUVER --- >> "%RELATORIO%"
%PYTHON% -c "import tkinter, interface; print('  nenhum: a janela consegue carregar')" >> "%RELATORIO%" 2>&1
echo. >> "%RELATORIO%"

REM --- Versao e teclas de parada -------------------------------
echo --- VERSAO E TECLAS DE PARADA --- >> "%RELATORIO%"
%PYTHON% -c "import config; print('  versao do robo:', config.VERSAO, config.DATA_VERSAO)" >> "%RELATORIO%" 2>&1
%PYTHON% -c "import parada; t=parada.iniciar(); print('  teclas aceitas pelo Windows:', ', '.join(t) if t else 'NENHUMA - outro programa ja usa essas teclas')" >> "%RELATORIO%" 2>&1
echo. >> "%RELATORIO%"

REM --- Sobrou erro de uma tentativa anterior? -------------------
if exist "%~dp0erro.txt" (
    echo --- ERRO.TXT DA ULTIMA TENTATIVA DE ABRIR --- >> "%RELATORIO%"
    type "%~dp0erro.txt" >> "%RELATORIO%"
    echo. >> "%RELATORIO%"
)

:fim
echo ============================================================ >> "%RELATORIO%"

type "%RELATORIO%"
echo.
echo ============================================================
echo  Relatorio salvo em:
echo    %RELATORIO%
echo.
echo  Mande esse arquivo para o Caio.
echo ============================================================
echo.
pause
