@echo off
REM ============================================================
REM  ABERTURA DE RENOVACOES - clique duas vezes para abrir
REM
REM  Este atalho chama o pythonw.exe, que roda SEM janela preta.
REM  Isso deixa a tela limpa, mas tem um preco: se algo estiver
REM  faltando, o programa morre calado e o usuario so ve "nao
REM  abre". Por isso tudo e conferido AQUI antes, com mensagem.
REM ============================================================

setlocal
chcp 1252 >nul
cd /d "%~dp0"

REM --- A pasta esta inteira? -----------------------------------
REM  Clicar no .bat DE DENTRO do ZIP e a causa numero um de "nao
REM  abre": o Windows extrai so o arquivo clicado para uma pasta
REM  temporaria, e o resto do programa nao esta la.
if not exist "%~dp0abrir_janela.py" goto :faltando
if not exist "%~dp0interface.py" goto :faltando
if not exist "%~dp0robo.py" goto :faltando
if not exist "%~dp0config.py" goto :faltando
if not exist "%~dp0parada.py" goto :faltando

REM --- Onde esta o Python? -------------------------------------
REM  O `if not defined` faz a lista valer como ORDEM DE
REM  PREFERENCIA. Sem ele o for continua ate o fim e o ultimo
REM  acerto vence - numa maquina com 3.12 e 3.11 ganhava o 3.11,
REM  o inverso do que a lista diz. Mesma ordem do INSTALAR.bat,
REM  para as bibliotecas cairem no Python que vai rodar.
set "PYTHONW="
for %%P in (
    "%LOCALAPPDATA%\Programs\Python\Python312\pythonw.exe"
    "%LOCALAPPDATA%\Programs\Python\Python313\pythonw.exe"
    "%LOCALAPPDATA%\Programs\Python\Python311\pythonw.exe"
    "%ProgramFiles%\Python312\pythonw.exe"
    "%ProgramFiles%\Python313\pythonw.exe"
    "%ProgramFiles%\Python311\pythonw.exe"
) do if not defined PYTHONW if exist %%P set "PYTHONW=%%~P"

REM  Instalado fora do lugar de sempre (ou por outro usuario):
REM  acha pelo PATH e deduz o pythonw a partir do python.
if "%PYTHONW%"=="" (
    for /f "delims=" %%P in ('where pythonw 2^>nul') do if not defined PYTHONW set "PYTHONW=%%P"
)
if "%PYTHONW%"=="" (
    for /f "delims=" %%P in ('where python 2^>nul') do if not defined PYTHONW set "PYTHONW=%%~dpPpythonw.exe"
)

if "%PYTHONW%"=="" (
    echo.
    echo ============================================================
    echo  O PYTHON NAO ESTA INSTALADO NESTA MAQUINA
    echo ============================================================
    echo.
    echo  Rode o INSTALAR.bat primeiro - so precisa uma vez por
    echo  maquina, e leva uns minutos.
    echo.
    pause
    exit /b 1
)

REM --- Abre a janela -------------------------------------------
REM  Chama o abrir_janela.py, nunca o interface.py direto: e ele
REM  que transforma um erro de partida em caixa de aviso + erro.txt.
REM  Sem isso, uma biblioteca faltando mata o pythonw em silencio.
del "%~dp0erro.txt" 2>nul
start "" "%PYTHONW%" "%~dp0abrir_janela.py"
exit /b 0

:faltando
echo.
echo ============================================================
echo  ESTAO FALTANDO ARQUIVOS DO PROGRAMA
echo ============================================================
echo.
echo  Esta pasta nao tem o programa completo.
echo.
echo  Quase sempre e isto: o arquivo foi aberto DE DENTRO do ZIP.
echo  O Windows extrai so o que voce clicou, e o resto fica para
echo  tras.
echo.
echo  Feche esta janela. Clique no ZIP com o botao DIREITO,
echo  escolha "Extrair tudo...", e rode o RENOVACOES.bat de dentro
echo  da pasta que aparecer.
echo.
echo  Pasta onde procurei:
echo    %~dp0
echo.
pause
exit /b 1
