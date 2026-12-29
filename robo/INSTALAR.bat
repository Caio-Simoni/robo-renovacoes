@echo off
REM ============================================================
REM  INSTALACAO EM UMA MAQUINA NOVA
REM
REM  Clique duas vezes. Instala o Python (se faltar) e as
REM  bibliotecas que o robo usa. Precisa de internet.
REM
REM  A busca pelo Python e a MESMA do RENOVACOES.bat, e de
REM  proposito. Quando as duas divergiam, dava o pior tipo de
REM  erro: o instalador achava que nao havia Python, instalava
REM  outro no perfil do usuario e punha as bibliotecas nele,
REM  enquanto o RENOVACOES.bat achava o de Arquivos de Programas
REM  e rodava sem biblioteca nenhuma. O instalador dizia "tudo
REM  certo" e o programa reclamava de pywinauto.
REM ============================================================

setlocal
chcp 1252 >nul
cd /d "%~dp0"

echo.
echo ============================================================
echo  INSTALACAO DO ROBO DE RENOVACOES
echo ============================================================
echo.

REM --- Python ja existe? ---------------------------------------
REM  O `if not defined` faz a lista valer como ORDEM DE
REM  PREFERENCIA. Sem ele o for continua ate o fim e o ultimo
REM  acerto vence - numa maquina com 3.12 e 3.11 ganhava o 3.11,
REM  o inverso do que a lista diz.
set "PYTHON="
for %%P in (
    "%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
    "%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
    "%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
    "%ProgramFiles%\Python312\python.exe"
    "%ProgramFiles%\Python313\python.exe"
    "%ProgramFiles%\Python311\python.exe"
) do if not defined PYTHON if exist %%P set "PYTHON=%%~P"

REM  Instalado fora do lugar de sempre: acha pelo PATH.
if not defined PYTHON (
    for /f "delims=" %%P in ('where python 2^>nul') do if not defined PYTHON set "PYTHON=%%~P"
)

if defined PYTHON goto :bibliotecas

echo Python nao encontrado. Instalando...
where winget >nul 2>&1
if errorlevel 1 (
    echo.
    echo ERRO: o winget nao esta disponivel nesta maquina.
    echo Baixe o Python 3.12 em https://www.python.org/downloads/
    echo e rode este instalador de novo depois.
    echo.
    pause
    exit /b 1
)

winget install --id Python.Python.3.12 --scope user --silent ^
    --accept-package-agreements --accept-source-agreements --disable-interactivity
if errorlevel 1 (
    echo.
    echo A instalacao do Python falhou. Veja a mensagem acima.
    pause
    exit /b 1
)

set "PYTHON=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if not exist "%PYTHON%" (
    echo.
    echo Python instalado, mas nao achei o executavel no lugar esperado.
    echo Feche esta janela, abra de novo e rode o INSTALAR.bat mais uma vez.
    pause
    exit /b 1
)

:bibliotecas
echo.
echo Python: %PYTHON%
echo Instalando as bibliotecas...
"%PYTHON%" -m pip install --upgrade pip --quiet
"%PYTHON%" -m pip install pywinauto comtypes openpyxl pillow --quiet
if errorlevel 1 (
    echo.
    echo Falha ao instalar as bibliotecas. Confira a internet.
    pause
    exit /b 1
)

REM --- O caminho do JANELA.pyw usa o MESMO Python? -------------
REM  O duplo clique no JANELA.pyw nao passa por aqui: ele vai
REM  pelo launcher (py.exe), que pode apontar para outra
REM  instalacao. Se apontar, aquele Python tambem precisa das
REM  bibliotecas - senao a janela abre e morre no "Conferir".
set "PYLAUNCH="
for /f "delims=" %%E in ('py -c "import sys; print(sys.executable)" 2^>nul') do set "PYLAUNCH=%%E"

if not defined PYLAUNCH goto :testar
if /i "%PYLAUNCH%"=="%PYTHON%" goto :testar

echo.
echo O JANELA.pyw usa outro Python: %PYLAUNCH%
echo Instalando as bibliotecas nele tambem...
"%PYLAUNCH%" -m pip install pywinauto comtypes openpyxl pillow --quiet
if errorlevel 1 (
    echo.
    echo Nao consegui instalar no Python do JANELA.pyw.
    echo O RENOVACOES.bat vai funcionar; o JANELA.pyw talvez nao.
    echo.
)

:testar
echo.
echo Testando...
"%PYTHON%" -c "import pywinauto, openpyxl; import config, parada, planilha, ui, robo; print('  tudo certo')"
if errorlevel 1 (
    echo.
    echo Algo ficou faltando. Veja a mensagem acima.
    pause
    exit /b 1
)

echo.
echo ============================================================
echo  INSTALADO.
echo.
echo  Abra o JANELA (ou o RENOVACOES.bat) e escreva o nome do
echo  atendente no campo "Quem esta abrindo", como aparece na
echo  coluna Responsavel da planilha.
echo ============================================================
echo.
pause
