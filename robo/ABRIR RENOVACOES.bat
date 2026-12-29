@echo off
REM ============================================================
REM  ABERTURA DE RENOVACOES - uso do dia a dia
REM
REM  COMO USAR: arraste a planilha (.xlsx) para cima deste
REM  arquivo e solte. Ou clique duas vezes e informe o caminho.
REM
REM  Antes de rodar, deixe:
REM    - UMA sessao do i-Manager aberta
REM    - o filtro da busca de assinantes em "Contrato"
REM ============================================================

setlocal
chcp 1252 >nul
cd /d "%~dp0"

REM --- A pasta esta inteira? ---
REM  Aberto DE DENTRO do ZIP, o Windows extrai so este arquivo para uma pasta
REM  temporaria e o resto do programa fica para tras.
for %%A in (robo.py conferir.py diagnostico.py resultado.py config.py parada.py) do (
    if not exist "%~dp0%%A" (
        echo.
        echo ============================================================
        echo  ESTAO FALTANDO ARQUIVOS DO PROGRAMA  ^(nao achei o %%A^)
        echo ============================================================
        echo.
        echo  Quase sempre e isto: o arquivo foi aberto DE DENTRO do ZIP.
        echo  Extraia o ZIP primeiro ^(botao direito, "Extrair tudo..."^)
        echo  e rode de dentro da pasta que aparecer.
        echo.
        echo  Pasta onde procurei: %~dp0
        echo.
        pause
        exit /b 1
    )
)

REM --- Localiza o Python ---
set PYTHON=
for %%P in (
    "%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
    "%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
    "%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
    "%ProgramFiles%\Python312\python.exe"
) do if exist %%P set PYTHON=%%P

if "%PYTHON%"=="" (
    for /f "delims=" %%P in ('where python 2^>nul') do if not defined PYTHON set PYTHON="%%P"
)

if "%PYTHON%"=="" (
    echo.
    echo ERRO: nao encontrei o Python nesta maquina.
    echo Rode o INSTALAR.bat primeiro.
    echo.
    pause
    exit /b 1
)

REM --- Planilha: arrastada ou digitada ---
set PLANILHA=%~1
if "%PLANILHA%"=="" (
    echo.
    set /p PLANILHA="Caminho da planilha .xlsx: "
)
if "%PLANILHA%"=="" (
    echo Nenhuma planilha informada.
    pause
    exit /b 1
)

echo.
echo ============================================================
echo  1) CONFERINDO A PLANILHA  (nao abre o sistema)
echo ============================================================
%PYTHON% conferir.py "%PLANILHA%"
if errorlevel 1 goto :erro

echo.
echo ============================================================
echo  2) CONFERINDO AS TELAS DO I-MANAGER  (somente leitura)
echo ============================================================
%PYTHON% diagnostico.py
if errorlevel 1 goto :erro

echo.
set /p QUANTOS="Quantos clientes abrir agora? (ex: 20)  "
if "%QUANTOS%"=="" set QUANTOS=20

echo.
echo ============================================================
echo  3) ABRINDO AS RENOVACOES  -  vai gravar no sistema
echo ============================================================
%PYTHON% robo.py "%PLANILHA%" --valendo --limite %QUANTOS% --detalhado
if errorlevel 1 goto :erro

echo.
echo ============================================================
echo  4) GERANDO A PLANILHA DE RESULTADO
echo ============================================================
%PYTHON% resultado.py "%PLANILHA%"

echo.
echo Pronto. Confira a planilha "... - RESULTADO.xlsx".
echo.
pause
exit /b 0

:erro
echo.
echo A execucao parou. Leia a mensagem acima antes de rodar de novo.
echo O registro.csv garante que ninguem sera aberto duas vezes.
echo.
pause
exit /b 1
