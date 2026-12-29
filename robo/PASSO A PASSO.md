# ABERTURA DE RENOVAÇÕES — passo a passo

Robô que abre o histórico e a ordem de serviço de cada cliente da planilha,
no i-Manager. Da versão 1.21 em diante ele se atualiza sozinho ao abrir.

Este arquivo é feito para ser lido no Bloco de Notas mesmo, sem editor especial.

---

## 0. Antes de tudo — um aviso que vale até para "teste"

O i-Manager grava num SERVIDOR REMOTO, não na máquina. Qualquer rodada com
`--valendo`, em qualquer PC, abre histórico e OS DE VERDADE, na base de
produção. Instalar em outra máquina é teste da instalação e das telas — o
efeito no sistema é real.

Por isso o roteiro separa o que é SÓ LEITURA (etapas 5 e 6) do que GRAVA
(etapa 7).

---

## 1. Copiar a pasta

Copie a pasta `auto-renovacao` inteira para o Desktop da outra máquina.

Se vier em ZIP: clique no ZIP com o botão direito, "Extrair tudo...", e
trabalhe na pasta extraída. Abrir os arquivos DE DENTRO do ZIP não funciona —
o Windows extrai um arquivo só, e o programa não acha o resto.

Pode deixar de fora, é só peso: a pasta `__pycache__` e os arquivos
`telas-*.txt`.

TRAGA O `registro.csv`. Ele é a trava que impede reabrir um contrato já
aberto — sem ele, a máquina nova não sabe o que a antiga já fez.

---

## 2. Instalar

Duplo clique em `INSTALAR.bat`. Precisa de internet.

Ele acha o Python (3.11, 3.12 ou 3.13) ou instala o 3.12 pelo winget, instala
as bibliotecas (pywinauto, comtypes, openpyxl, pillow) e testa no fim.

Se o winget não existir na máquina, ele manda instalar o Python 3.12 pelo site
python.org e rodar de novo.

Se algo der errado depois, rode `CONFERIR INSTALACAO.bat`: ele diz o que está
faltando e salva um relatório em `diagnostico-instalacao.txt`.

---

## 3. Conferir a versão

Não é preciso editar arquivo nenhum. O nome do atendente vai no campo
**"Quem está abrindo"**, na própria janela — como aparece na coluna
Responsável da planilha.

Tem que ser igual, letra por letra: se a planilha diz "MARIA" e o campo diz
"MARIA S", o robô mostra "elegiveis: 0" e pula todas as linhas (visto em
03/11/2026). Nada é gravado; é só corrigir o nome e rodar de novo.

A única conferência aqui é o rodapé da janela: a versão mostrada tem que bater
com a do pacote que você instalou. Se estiver mais baixa, a pasta é uma cópia
antiga e a atualização não chegou nessa máquina.

---

## 4. Preparar o i-Manager

    1. UMA única sessão do i-Manager aberta — feche as demais.
    2. Tela de Atendimento aberta.
    3. No painel Assinantes, campo "Filtro" em "Contrato".
    4. Nenhuma janela de aviso pendente na tela.

O filtro em "Contrato" é obrigatório: o robô não consegue mudar esse campo
(limitação do Clarion), só confere e recusa rodar se estiver errado.

---

## 5. Ensaio — nada é gravado

Abra o Prompt de Comando na pasta e rode, nesta ordem:

    %LOCALAPPDATA%\Programs\Python\Python312\python.exe conferir.py "CAMINHO\DA\PLANILHA.xlsx"

    %LOCALAPPDATA%\Programs\Python\Python312\python.exe diagnostico.py

    %LOCALAPPDATA%\Programs\Python\Python312\python.exe robo.py "CAMINHO\DA\PLANILHA.xlsx" --limite 2 --detalhado

O `conferir.py` só lê a planilha. O `diagnostico.py` só olha as telas. O
`robo.py` SEM `--valendo` é ensaio: narra o que faria, sem escrever nada.

É aqui que se valida uma instalação nova, sem risco.

---

## 6. As teclas de parada — leia antes de rodar valendo

Com o robô rodando, a tela é dele: ele fica com o foco e mexe o mouse. O botão
"Parar" da janela NÃO é alcançável nessa hora — o clique vai parar no
i-Manager. A parada é pelo teclado, e funciona com qualquer janela na frente,
sem precisar clicar em nada:

    Ctrl+Alt+P        para quando o cliente atual TERMINAR       1 bipe
                      (ninguém fica pela metade)

    Ctrl+Alt+X        para AGORA, no meio do cliente             3 bipes

    Ctrl+Alt+P        apertado de novo, vira emergência          3 bipes
                      (mesmo efeito do Ctrl+Alt+X)

O bipe é a confirmação de que a tecla pegou — não dá para ler a tela nessa
hora, porque o i-Manager está na frente.

Na parada de emergência o robô LARGA TUDO como está, sem tentar limpar. Se ainda
não tinha gravado nada, o cliente fica como INTERROMPIDO e volta na próxima
rodada. Se já tinha começado a gravar, fica como CONFERIR: o robô não mexe mais
nele e diz o que falta terminar à mão.

Se o Windows não aceitar as teclas (outro programa já as usa), o robô avisa na
abertura da rodada. Nesse caso o único jeito de parar é fechar a janela preta.

Vale gastar um cliente testando isso numa instalação nova: rode valendo com
`--limite 1`, aperte Ctrl+Alt+X no meio e veja o robô soltar a tela.

---

## 7. Valendo — a partir daqui grava no sistema

PELA JANELA (é o que o atendente usa no dia a dia):

Duplo clique em `JANELA.pyw` — ou em `RENOVACOES.bat`, tanto faz.

Os dois abrem a mesma janela, sem tela preta atrás. O `JANELA.pyw` existe para
as máquinas em que o Windows implica com arquivo de lote: ele não passa por
`.bat` nenhum. Se um não funcionar, tente o outro.

NÃO abra clicando no `interface.py`: funciona, mas deixa uma tela preta aberta
atrás e, se algo quebrar depois, o erro some sem deixar rastro. Escolha o atendente, a planilha e a
quantidade, confira o ambiente pelo botão "Conferir agora" e mande abrir. No
fim ela gera a planilha de resultado sozinha.

Atenção: a janela SEMPRE roda valendo. O ensaio é o comando da etapa 5.

PELA LINHA DE COMANDO (bom para o primeiro teste de uma instalação nova):

    %LOCALAPPDATA%\Programs\Python\Python312\python.exe robo.py "CAMINHO\DA\PLANILHA.xlsx" --valendo --limite 1 --detalhado

Comece com `--limite 1`. Confira o cliente no sistema (histórico gravado, OS
criada, histórico assumido) e só então aumente.

ARRASTANDO: soltar a planilha em cima de `ABRIR RENOVACOES.bat` encadeia
conferir -> diagnóstico -> robô valendo -> resultado.

---

## 8. Resultado

    %LOCALAPPDATA%\Programs\Python\Python312\python.exe resultado.py "CAMINHO\DA\PLANILHA.xlsx"

Gera `... - RESULTADO.xlsx` na mesma pasta da planilha, com protocolo e status
por linha. Pela janela isso já sai automático.

Não esqueça de marcar SIM na coluna Aberto da planilha do mês.

---

## Durante a rodada — o que não fazer

- NÃO mexa no mouse nem no teclado, fora as teclas de parada. O robô clica com
  mouse de verdade e digita na janela que estiver em foco.
- Não abra outra sessão do i-Manager, nem outras telas dele.
- Para interromper, use Ctrl+Alt+P ou Ctrl+Alt+X. Não mate o processo no meio
  de um cliente.

Ritmo esperado: cerca de 1 minuto por cliente. Um lote de 250 leva umas 4h30.

---

## Se der errado

A JANELA NÃO ABRE, OU CLICO E NÃO ACONTECE NADA
    Rode `CONFERIR INSTALACAO.bat`. Ele confere Python, bibliotecas e arquivos,
    mostra o que está faltando e salva o relatório em
    `diagnostico-instalacao.txt`. Se existir um `erro.txt` na pasta, ele tem o
    motivo exato da última tentativa.

    Se nem esse arquivo reagir ao duplo clique, abra o Prompt de Comando na
    pasta e chame pelo nome — assim a janela não some antes de você ler:

        cd /d "CAMINHO\DA\PASTA\auto-renovacao"
        "CONFERIR INSTALACAO.bat"

    Para abrir o Prompt na pasta: clique na barra de endereço do Explorador,
    apague o que estiver escrito, digite cmd e aperte Enter.

O ROBÔ PARA LOGO NO COMEÇO
    Rode `diagnostico.py`. Quase todo comportamento estranho (campo que não
    aceita texto, botão que não clica) é CAIXA DE DIÁLOGO ABERTA travando a
    tela inteira do i-Manager.

PAREI NO MEIO E QUERO RODAR DE NOVO
    Pode rodar, com a planilha "- CONTINUAR" que o robô deixou pronta ou com a
    mesma. O `registro.csv` garante que ninguém é aberto duas vezes. Os marcados
    como CONFERIR ficam de fora: termine à mão, ou libere depois de olhar no
    i-Manager com `python registro.py liberar 12345 "motivo"`.
