# -*- coding: utf-8 -*-
"""
Configuracao da abertura automatica de renovacoes.

Tudo que pode mudar de um mes para o outro (ou que o INTERFOCUS pode renomear)
esta reunido aqui, para nao precisar mexer no codigo do robo.
"""

# Versao do robo. Aparece no rodape da janela, para dar para saber, olhando a
# tela, se uma maquina ficou com copia antiga. SUBIR A CADA MUDANCA
# distribuida - senao o numero mente, que e pior do que nao ter numero.
VERSAO = "1.21"
DATA_VERSAO = "29/12/2026"

# ---------------------------------------------------------------------------
# Tela de HISTORICO
# ---------------------------------------------------------------------------
# Padrao do sistema, confirmado pelo Caio: SEM ACENTO e tudo em MAIUSCULA.
# Mesmo assim a comparacao com as opcoes das listas ignora acento, para o caso
# de alguma opcao do i-Manager ter sido cadastrada acentuada.
GRUPO = "COMERCIAL"
ASSUNTO = "RENOVACAO DE CONTRATO"
CONTATO = "WHATSAPP"
SITUACAO = "EM ANDAMENTO"  # RESOLVIDO e so para contrato ja renovado

# ---------------------------------------------------------------------------
# Tela de ORDEM DE SERVICO (aberta pelo botao "Ordem Serviço" do historico)
# ---------------------------------------------------------------------------
OS_ACAO = "INCLUIR"
OS_SERVICO = "RENOVACAO DE CONTRATO"
OS_EQUIPE = "EQUIPE ADMINISTRATIVA"

# O i-Manager guarda servico e equipe como CODIGO + descricao. Digitar o codigo
# e mais confiavel do que procurar o texto numa lista. Lidos de uma OS real:
OS_SERVICO_CODIGO = "1881"  # RENOVACAO DE CONTRATO
OS_EQUIPE_CODIGO = "111"  # EQUIPE ADMINISTRATIVA
# O agendamento e a data em que a renovacao esta sendo aberta (hoje).
# As observacoes da OS sao o mesmo texto do historico.

# ---------------------------------------------------------------------------
# Texto gravado no historico e nas observacoes da OS
# ---------------------------------------------------------------------------
# {mes} e {ano} saem da data de fim do aditivo (coluna data_fim da planilha).
# Ex.: data fim 05/08/2026 -> "PREVISAO DE RENOVACAO: AGOSTO 2026"
MODELO_TEXTO = "RENOVACAO DE CONTRATO\nPREVISAO DE RENOVACAO: {mes} {ano}"

# Quando a planilha nao traz a data de fim do aditivo (modelo novo), o mes da
# previsao vem daqui - a interface preenche com o que o atendente escolher.
# Formato: "AGOSTO 2026".
MES_PREVISAO: str | None = None

MESES = {
    1: "JANEIRO",
    2: "FEVEREIRO",
    3: "MARCO",
    4: "ABRIL",
    5: "MAIO",
    6: "JUNHO",
    7: "JULHO",
    8: "AGOSTO",
    9: "SETEMBRO",
    10: "OUTUBRO",
    11: "NOVEMBRO",
    12: "DEZEMBRO",
}

# ---------------------------------------------------------------------------
# Regras de exclusao
# ---------------------------------------------------------------------------
# Se o assinante ja tiver um historico com qualquer um destes assuntos,
# o robo PULA o cliente e registra o motivo. Comparacao ignora acento,
# maiuscula e espacos extras.
ASSUNTOS_QUE_BLOQUEIAM = [
    "RENOVACAO DE CONTRATO",
    "ACEITE DE CONTRATO",
    "ENVIO DE CARTA DE RENOVACAO",
    "REAJUSTE DE MENSALIDADE",
]

# Processa somente as linhas deste responsavel. Deixe None para processar todas.
RESPONSAVEL = "CAIO"

# Coluna "Aberto" da planilha: SIM = renovacao ja aberta (pular);
# em branco = ainda nao foi aberta (processar).
# O robo escreve SIM depois de gravar, o que permite retomar do ponto certo
# se algo travar no meio do lote.
ABERTO_JA_FEITO = "SIM"

# ---------------------------------------------------------------------------
# Identificadores dos campos na tela (control_id do Clarion)
# ---------------------------------------------------------------------------
# Mapeados com o inspetor. O robo mira por estes IDs, nao por posicao de pixel.
# Janela "Histórico" - a lista de historicos do assinante, aberta pelo botao
# "Histórico" da tela de Atendimento. E aqui que se verifica a regra de exclusao
# e de onde se inclui um historico novo.
HISTORICO_LISTA = {
    "filtrar_por": 16385,  # criterio do filtro (Data, etc.)
    "lista": 16386,  # PROTOCOLO | CADASTRO | FECHAMENTO | ATENDENTE | GRUPO/ASSUNTO
    "btn_incluir_historico": 16387,
    "btn_incluir_andamento": 16388,
    "btn_arquivos": 16389,
    "btn_participantes": 16390,
    "btn_assumir": 16391,  # ASSUMIR HISTORICO - obrigatorio apos gravar
    "btn_liberar": 16392,
    "btn_fechar_historico": 16393,
    "btn_checklist": 16395,
    "btn_fechar": 16402,
    "aba_com_acompanhamento": 16409,
    "aba_sem_acompanhamento": 16410,
    "filtro_periodo": 16422,  # vem como "até 60 dias" - PRECISA SER ALARGADO
    "filtro_de": 16419,
    "filtro_ate": 16420,
    "situacao": 16398,
    "contato": 16400,
    "texto_selecionado": 16432,
    # Contrato do assinante carregado. SEMPRE preenchido, mesmo quando o
    # cliente nao tem nenhum historico - por isso e a ancora da conferencia.
    "contrato_atual": 16429,
    # Contrato do historico SELECIONADO. Fica vazio quando nao ha historico
    # nenhum na lista; serve so como confirmacao extra.
    "contrato": 16435,
    # Protocolo do historico selecionado. Vem "0" quando a lista esta vazia.
    "protocolo": 16437,
    "responsavel": 16439,
}

# Decisao do Caio sobre o alcance da conferencia (2026-08-06):
#   - Manter o filtro como vem ("até 60 dias"). A renovacao e mensal, entao
#     historico mais antigo que isso nao vale mais para a regra.
#   - Conferir SOMENTE a aba "Histórico com Acompanhamento".
# Ou seja: vale o que estiver na lista, do jeito que ela abre.
ALARGAR_FILTRO_PERIODO = False
CONFERIR_SEM_ACOMPANHAMENTO = False

# NAO MEXER NO "Filtrar por:" DESTA TELA.
# Correcao do Caio (2026-08-06): dentro da tela de Historico o caminho e o
# botao "Incluir Histórico", no rodape esquerdo - e so isso. Filtrar por
# contrato aqui dentro nao faz parte do processo e nao deve ser tentado.

# A conferencia automatica de historico ja existente esta DESLIGADA.
# Motivo tecnico: a lista e um ClaList do Clarion e nao expoe o texto das
# linhas (medido: texts() -> [''], uia -> so a barra de rolagem), e nenhum
# campo legivel da tela mostra o Assunto do historico selecionado. Nao ha,
# hoje, como o robo conferir a regra "ja tem renovacao / aceite / carta /
# reajuste" sem inventar.
#
# Enquanto estiver False, quem garante que o cliente pode ser aberto e a
# planilha (a lista que chega ja filtrada) mais o registro.csv, que impede
# abrir o mesmo contrato duas vezes. O robo avisa isso em toda execucao.
CONFERIR_HISTORICO_EXISTENTE = False

# A coluna GRUPO/ASSUNTO da lista vem no formato "[COMERCIAL]-ACEITE DE CONTRATO".
FORMATO_GRUPO_ASSUNTO = "[{grupo}]-{assunto}"

# Formulario "Alterando/Incluindo Histórico Futuro Assinante"
HISTORICO = {
    "grupo": 16385,
    "assunto": 16386,
    "contato": 16387,
    "situacao": 16388,
    # ClaDrop puro (sem parte editavel): o robo NAO escreve nem le este campo.
    # O contrato vem herdado da tela de onde o historico foi aberto.
    "contrato": 16389,
    "texto": 16390,
    "responsavel": 16391,
    "protocolo": 16406,
    "data": 16418,
    "hora": 16420,
    "atendente": 16422,
    "btn_ordem_servico": 16397,
    "btn_gravar": 16401,
    "btn_cancelar": 16424,
    "btn_participantes": 16426,
}

# Tela "i-Manager - [Atendimento]": e onde se busca o assinante e de onde saem
# os botoes de Historico e Ordem de Servico.
# As abas (16427..16436) escolhem POR QUAL CAMPO a busca acontece. Como a
# planilha traz o numero do contrato, usamos a aba "Contrato" - assim o nome
# duplicado deixa de ser um problema.
ATENDIMENTO = {
    "campo_busca": 16385,
    "filtro_drop": 16600,  # o dropdown "Filtro:" - quem realmente troca a busca
    "filtro_rotulo": 16425,  # mostra o filtro em uso: "Nome:", "Contrato:", ...
    # As "abas" 16427..16437 (Codigo, Nome, CPF, Contrato, Hist./OS...) sao
    # paginas logicas de tamanho zero e invisiveis - NAO da para clicar nelas.
    # Ficam aqui so como documentacao de quais filtros existem.
    "aba_codigo": 16427,
    "aba_nome": 16428,
    "aba_contrato": 16432,
    "lista_cidades": 16394,
    "lista_assinantes": 16401,  # resultado da busca
    "btn_historico": 16417,
    "btn_ordem_servico": 16413,
    "btn_os_administrativa": 16419,
    # ATENCAO: os botoes Incluir/Alterar/Excluir de id 16422/16423/16424 ficam
    # embaixo da lista de TELEFONES - nao sao os do historico. Nao confundir.
}

# O robo NAO troca o filtro de busca sozinho: mexer no dropdown do Clarion e a
# parte mais fragil de todo o processo. Em vez disso, o Caio deixa o filtro em
# "Contrato" uma vez por sessao e o robo apenas CONFERE, recusando-se a rodar
# se estiver em outro campo. Um clique manual troca a parte mais quebradica
# da automacao por uma verificacao simples.
FILTRO_ESPERADO = "Contrato"

# Tela "i-Manager - [Técnica]": consulta de Ordem de Servico com painel de
# detalhe. Os ids abaixo sao do painel de detalhe (OS ja gravada). O
# formulario de INCLUSAO ainda precisa ser mapeado.
ORDEM_SERVICO_CONSULTA = {
    "numero_os": 16405,
    "assinante_codigo": 16438,
    "assinante_nome": 16439,
    "contrato_numero": 16441,
    "servico_codigo": 16458,
    "servico_descricao": 16459,
    "equipe_codigo": 16460,
    "equipe_descricao": 16461,
    "periodo": 16463,
    "valor": 16467,
    "observacao": 16484,
}

# Ainda nao mapeados - dependem de as telas estarem ABERTAS na hora de rodar
# o inspetor. Estrutura conhecida pelos prints, faltam os control_id:
#
#   "Incluindo Agendamento" / "Agendamento da Ordem de Servico"
#       Atendimento (data) | Hora | Situacao (Pendente)
#       Assinante (codigo + nome) | Contrato (codigo + logradouro)
#       Servico (lista)  <- RENOVACAO DE CONTRATO
#       Equipe (lista)   <- EQUIPE ADMINISTRATIVA
#       Agendamento (data) + periodo (Manha) | Solicitante | Cancelamento
#       Observacoes (texto) | botoes Gravar e Cancelar
#
#   "Ordem de Servico" [Tecnica] - lista das OS do contrato,
#       com os botoes Incluir / Alterar / Excluir no rodape.
#       O caminho e: historico -> botao "Ordem Servico" -> "Incluir".
ORDEM_SERVICO_LISTA = {
    "btn_incluir": 16560,  # janela "Ordem de Serviço" [Tecnica]
    "btn_alterar": 16561,
    "btn_excluir": 16562,
    # Precisa ser fechada depois de gravar a OS: enquanto ela fica aberta,
    # o clique em Gravar do formulario de historico nao tem efeito.
    "btn_fechar": 16554,
}
# Formulario "Incluindo Agendamento" / "Agendamento da Ordem de Servico".
# Confirmado cruzando cada campo com a posicao do seu rotulo na tela.
ORDEM_SERVICO_INCLUSAO = {
    "atendimento_data": 16408,
    "atendimento_hora": 16409,
    "situacao": 16410,  # vem "Pendente"
    "assinante_codigo": 16385,
    "assinante_nome": 16420,
    "contrato_codigo": 16387,
    "numero": 16389,
    "tipo_casa": 16390,
    "servico": 16392,  # <- RENOVACAO DE CONTRATO
    "pgmq": 16393,
    "recorrencia": 16395,
    "equipe": 16396,  # <- EQUIPE ADMINISTRATIVA
    "agendamento_data": 16397,  # <- data de hoje
    "periodo": 16405,  # "Manha" por padrao - NAO MEXER (decisao do Caio)
    "comissao": 16399,
    "equipe_comissao": 16400,
    "vendedor": 16401,
    "solicitante": 16402,
    "cancelamento": 16403,
    "observacoes": 16404,  # <- mesmo texto do historico
    "btn_gravar": 16406,
    "btn_cancelar": 16407,
}

# O campo Periodo ja vem preenchido com "Manha". Por decisao do Caio o robo
# nao encosta nele - existem outras opcoes, mas nenhuma nos interessa.
MEXER_NO_PERIODO = False

# ---------------------------------------------------------------------------
# Telas que aparecem no meio do caminho
# ---------------------------------------------------------------------------
# "Recorrencia de Historico": as vezes abre sozinha ao entrar no historico.
# Instrucao do Caio: apenas fechar e seguir.
JANELA_RECORRENCIA = "Recorrência de Histórico"

# "NetTalk Object Error": erro de rede do proprio i-Manager, com um botao OK.
# Instrucao do Caio: dar OK e seguir.
# Causa provavel: erro 10048 (WSAEADDRINUSE, porta TCP ja em uso) acontece
# quando ha MAIS DE UMA sessao do i-Manager tentando abrir a mesma porta.
# Ou seja, e mais um motivo para rodar com uma sessao so.
JANELA_NETTALK = "NetTalk Object Error"

# Cliente inadimplente: ao abrir a OS o i-Manager avisa do debito e pergunta
# se deseja continuar. Instrucao do Caio (02/09/2026): seguir em frente - a
# renovacao e aberta do mesmo jeito, que e o que o operador faz a mao.
#
# Antes desta lista existir, a caixa caia no "desconhecida" do tratar_dialogos
# e o robo parava no cliente. Como caixa aberta desabilita a janela inteira,
# parar era o comportamento seguro - mas o lote nao andava.
#
# Texto capturado da caixa real em 02/09/2026:
#
#     titulo: "Atencao"
#     texto : "Foi selecionado um contrato com situacao inadimplente
#              tem certeza que deseja continuar?"
#     botoes: OK (id=1) - SO OK, apesar de terminar em pergunta.
#
# Casamos por "INADIMPLEN" para cobrir inadimplente e inadimplencia, sem
# depender do resto da frase - que e o pedaco que a Interfocus mais mexe
# de uma versao para outra.
MARCAS_INADIMPLENTE = ("INADIMPLEN",)

# Seguir com a renovacao mesmo com o cliente em debito. Se um dia a orientacao
# mudar, basta desligar aqui: o robo volta a parar no cliente e deixar a caixa
# para o operador decidir.
SEGUIR_COM_INADIMPLENTE = True

# Depois de gravar o historico o sistema pergunta se deseja finaliza-lo.
# A resposta tem de ser NAO - o historico fica em aberto para o contato
# posterior com o cliente.
FINALIZAR_HISTORICO = False

# Apos gravar, e obrigatorio ASSUMIR o historico.
ASSUMIR_HISTORICO = True

# ---------------------------------------------------------------------------
# Processo do i-Manager
# ---------------------------------------------------------------------------
# Atencao: as janelas do i-Manager sao sustentadas pelo tvcontrol.exe.
# gerenciador.exe e o atualizador e atalho.exe apenas o lancador.
PROCESSO = "tvcontrol.exe"
BACKEND = "win32"

# COMO O ROBO ACHA CADA TELA
#
# Varias telas se chamam "i-Manager - [Atendimento] PRATANET" ao mesmo tempo,
# entao o titulo nao distingue nada.
#
# A classe da janela TAMBEM NAO SERVE: medimos e o sufixo (ClaWin01000000H_40)
# e um contador sequencial de janelas abertas na sessao, nao o tipo da tela.
# A mesma tela de historico apareceu como _40 numa sessao e _17 na seguinte.
#
# O que identifica de verdade e a IMPRESSAO DIGITAL da tela: um punhado de
# control_id cujo texto so bate naquela tela. Todos os pares precisam casar.
JANELAS = {
    "atendimento": {16417: "&Histórico", 16413: "&Ordem Serviço"},
    "historico_lista": {16391: "Assumir Histórico", 16387: "Incluir &Histórico"},
    "historico_form": {16401: "&Gravar", 16397: "Ordem Serviço"},
    "os_lista": {16560: "&Incluir", 16418: "&Reagendar"},
    "os_inclusao": {16406: "&Gravar", 16413: "Agendamento da Ordem de Serviço"},
}

# Tempo maximo de espera (segundos) por uma tela ou campo aparecer.
ESPERA_PADRAO = 15
