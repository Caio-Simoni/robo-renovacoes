@echo off
REM ============================================================
REM  ATUALIZAR UMA INSTALACAO QUE JA EXISTE
REM
REM  Clique duas vezes DE DENTRO da pasta nova (a que voce acabou
REM  de extrair do ZIP). Ele copia os arquivos novos por cima da
REM  instalacao antiga.
REM
REM  O QUE ELE NUNCA TOCA: o registro.csv, que e o historico do
REM  que aquela atendente ja abriu. Apagar a pasta antiga e colar
REM  a nova destroi esse arquivo, e o robo perde a memoria do que
REM  ja foi feito - podendo reabrir cliente e duplicar historico e
REM  OS no i-Manager. Por isso este .bat existe: copiar POR CIMA,
REM  nunca substituir a pasta.
REM
REM  Tambem aceita arrastar a pasta da instalacao antiga para cima
REM  deste arquivo, se a busca automatica nao achar.
REM ============================================================

setlocal enabledelayedexpansion
chcp 1252 >nul
cd /d "%~dp0"
set "ORIGEM=%~dp0"
if "%ORIGEM:~-1%"=="\" set "ORIGEM=%ORIGEM:~0,-1%"

echo.
echo ============================================================
echo  ATUALIZAR O ROBO DE RENOVACOES
echo ============================================================
echo.

REM --- A pasta de onde estou rodando esta completa? -------------
if not exist "%ORIGEM%\interface.py" goto :origem_incompleta

for /f "tokens=2 delims==" %%V in ('findstr /b /c:"VERSAO = " "%ORIGEM%\config.py"') do set "VNOVA=%%~V"
set "VNOVA=%VNOVA: =%"
set "VNOVA=%VNOVA:"=%"
echo Versao nova (esta pasta): %VNOVA%
echo.

REM --- Onde esta a instalacao antiga? ---------------------------
REM  Instalacao de verdade e pasta com interface.py que NAO e esta.
set "DESTINO="

REM  1. Arrastaram a pasta para cima do .bat?
if not "%~1"=="" if exist "%~1\interface.py" set "DESTINO=%~1"

REM  2. Senao, procura uma pasta so nos lugares de sempre.
if not defined DESTINO (
    for %%B in (
        "%USERPROFILE%\Desktop"
        "%USERPROFILE%\OneDrive\Desktop"
        "%USERPROFILE%\Documents"
    ) do if exist "%%~B" (
        for /d %%D in ("%%~B\*") do (
            if exist "%%~fD\interface.py" (
                if /i not "%%~fD"=="%ORIGEM%" (
                    if not defined DESTINO set "DESTINO=%%~fD"
                )
            )
        )
    )
)

if not defined DESTINO goto :nao_achei
if /i "%DESTINO%"=="%ORIGEM%" goto :mesma_pasta

for /f "tokens=2 delims==" %%V in ('findstr /b /c:"VERSAO = " "%DESTINO%\config.py" 2^>nul') do set "VVELHA=%%~V"
if not defined VVELHA set "VVELHA=(nao consegui ler)"
set "VVELHA=%VVELHA: =%"
set "VVELHA=%VVELHA:"=%"

echo Instalacao encontrada:
echo    %DESTINO%
echo    versao atual: %VVELHA%
echo.

REM --- O historico daquela maquina esta la? ---------------------
set "TINHA_REGISTRO="
if exist "%DESTINO%\registro.csv" (
    set "TINHA_REGISTRO=1"
    echo O registro.csv dessa maquina sera PRESERVADO.
) else (
    echo Essa instalacao ainda nao tem registro.csv - nada a preservar.
)
echo.

set /p RESPOSTA="Atualizar para %VNOVA%? (S/N) "
if /i not "%RESPOSTA%"=="S" (
    echo.
    echo Cancelado. Nada foi alterado.
    echo.
    pause
    exit /b 0
)

echo.
echo Copiando...

REM  /XF: os arquivos que nascem na maquina e sao dela.
REM  O registro.csv nem vem no pacote, mas fica listado de
REM  proposito - se um dia voltar a ser empacotado por engano,
REM  esta linha impede que ele atropele o historico de alguem.
robocopy "%ORIGEM%" "%DESTINO%" /E ^
    /XF registro.csv erro.txt erro-renovacoes.txt diagnostico-instalacao.txt ^
    /XD __pycache__ ^
    /NFL /NDL /NJH /NJS /NP >nul

REM  robocopy: 0-7 e sucesso, 8 ou mais e falha de verdade.
if errorlevel 8 (
    echo.
    echo ============================================================
    echo  A COPIA FALHOU
    echo ============================================================
    echo.
    echo  Confira se a pasta de destino nao esta aberta em outro
    echo  programa, e se voce tem permissao de escrita nela.
    echo.
    pause
    exit /b 1
)

REM --- Conferencia final ---------------------------------------
if defined TINHA_REGISTRO if not exist "%DESTINO%\registro.csv" (
    echo.
    echo  ATENCAO: o registro.csv sumiu do destino. Isso nao devia
    echo  acontecer. NAO rode o robo nessa maquina e avise o Caio.
    echo.
    pause
    exit /b 1
)

set "VCONF="
for /f "tokens=2 delims==" %%V in ('findstr /b /c:"VERSAO = " "%DESTINO%\config.py"') do set "VCONF=%%~V"
set "VCONF=%VCONF: =%"
set "VCONF=%VCONF:"=%"

echo.
echo ============================================================
if /i "%VCONF%"=="%VNOVA%" (
    echo  ATUALIZADO PARA %VCONF%
) else (
    echo  TERMINOU, mas a versao no destino ficou %VCONF%
    echo  em vez de %VNOVA%. Avise o Caio.
)
echo.
if defined TINHA_REGISTRO echo  O registro.csv foi preservado.
echo.
echo  Abra o JANELA e confira a versao no rodape.
echo ============================================================
echo.
pause
exit /b 0

:origem_incompleta
echo ============================================================
echo  ESTA PASTA NAO TEM O PROGRAMA COMPLETO
echo ============================================================
echo.
echo  Quase sempre e isto: voce clicou DE DENTRO do ZIP.
echo  Feche esta janela, clique no ZIP com o botao DIREITO,
echo  escolha "Extrair tudo...", e rode o ATUALIZAR.bat de
echo  dentro da pasta que aparecer.
echo.
echo  Pasta de onde tentei rodar:
echo    %ORIGEM%
echo.
pause
exit /b 1

:mesma_pasta
echo ============================================================
echo  ORIGEM E DESTINO SAO A MESMA PASTA
echo ============================================================
echo.
echo  Rode este arquivo de dentro da pasta NOVA, a que voce
echo  acabou de extrair do ZIP - nao de dentro da instalacao
echo  que voce quer atualizar.
echo.
pause
exit /b 1

:nao_achei
echo ============================================================
echo  NAO ACHEI A INSTALACAO ANTIGA
echo ============================================================
echo.
echo  Procurei por uma pasta com o programa na Area de Trabalho
echo  e em Documentos, e nao encontrei nenhuma alem desta.
echo.
echo  Se a instalacao estiver em outro lugar, ARRASTE a pasta
echo  dela para cima deste arquivo (ATUALIZAR.bat) e solte.
echo.
echo  Se for uma maquina nova, sem instalacao anterior, use o
echo  INSTALAR.bat em vez deste.
echo.
pause
exit /b 1
