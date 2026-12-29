# -*- coding: utf-8 -*-
"""
Traduz o que o robo encontrou para a lingua de quem esta na frente da tela.

O robo fala com o Clarion em termos de campo 16396 e impressao digital. A
atendente precisa de tres coisas: o que houve, o que ela faz agora, e se
resolve sozinha ou chama o Caio. Tudo que ela le sai deste arquivo.

O texto tecnico nao se perde: vai no `relatorio`, sem nome de cliente, que e o
que se manda para o Caio.
"""

from __future__ import annotations

import re
import unicodedata

ATENDENTE, CAIO = "atendente", "caio"

RODE_DE_NOVO = "Depois é só rodar de novo: quem já foi aberto fica de fora."

# codigo: (mensagem, o que fazer, quem resolve, parou por problema?)
MOTIVOS: dict[str, tuple[str, str, str, bool]] = {
    # Fins normais
    "concluido": (
        "Terminei. {placar}.",
        "Confira a planilha de resultado.", ATENDENTE, False),
    "limite_atingido": (
        "Cheguei na quantidade pedida. {placar}.",
        "Ainda há clientes na planilha.",
        ATENDENTE, False),
    "nada_a_fazer": (
        "Não há nenhum cliente para abrir nesta planilha.",
        "Confira se o nome no campo do responsável está igual ao da planilha. Se está, todos já foram abertos.",
        ATENDENTE, False),
    "parada_pedida": (
        "Parei, como você pediu. {placar}. Ninguém ficou pela metade.",
        "Quando quiser, é só rodar de novo.", ATENDENTE, False),
    "parada_agora": (
        "Parei na hora, como você pediu. {placar}.",
        "Feche as telas que ficaram abertas no i-Manager antes de rodar de novo.", ATENDENTE, False),
    "cancelado": (
        "Você não confirmou, então não abri ninguém.", "Quando quiser, é só rodar de novo.", ATENDENTE, False),

    # Antes de comecar
    "ja_rodando": (
        "Já tem um robô abrindo renovações neste computador.",
        "Espere ele terminar, ou pare com Ctrl+Alt+P.", ATENDENTE, True),
    "planilha_nao_encontrada": (
        "Não achei a planilha.", "Escolha a planilha de novo. Ela pode ter mudado de pasta ou de nome.",
        ATENDENTE, True),
    "planilha_formato": (
        "O arquivo da planilha não está no formato que eu leio.",
        "Baixe de novo pelo Google Sheets: Arquivo, Fazer download, Microsoft Excel (.xlsx).", ATENDENTE, True),
    "planilha_colunas": (
        "Não achei as colunas Contrato e Nome na primeira linha da planilha.",
        "Confira se a primeira linha tem os títulos das colunas e se é a planilha certa.", ATENDENTE, True),
    "planilha_vazia": (
        "A planilha está vazia.", "Confira se é o arquivo certo.", ATENDENTE, True),
    "planilha_ocupada": (
        "Não consegui abrir a planilha porque outro programa está usando.",
        "Feche a planilha no Excel ou no LibreOffice e rode de novo.", ATENDENTE, True),
    "registro_travado": (
        "Não consegui anotar no registro.csv, e sem anotar eu poderia abrir alguém em dobro.",
        "Se o registro.csv estiver aberto no Excel ou no LibreOffice, feche sem salvar. " + RODE_DE_NOVO,
        ATENDENTE, True),
    "registro_ilegivel": (
        "O registro.csv não está como eu deixei, e sem ele eu não sei quem já foi aberto.",
        "Não rode de novo por enquanto. Avise o Caio.", CAIO, True),
    "imanager_fechado": (
        "O i-Manager não está aberto.",
        "Abra o i-Manager na tela de Atendimento, com o Filtro em Contrato. " + RODE_DE_NOVO, ATENDENTE, True),
    "imanager_repetido": (
        "Tem mais de um i-Manager aberto.", "Deixe só um aberto. " + RODE_DE_NOVO, ATENDENTE, True),
    "filtro_errado": (
        "O Filtro da tela de Atendimento não está em Contrato.",
        "Mude o campo Filtro para Contrato. " + RODE_DE_NOVO, ATENDENTE, True),
    "atendimento_fechado": (
        "Não achei a tela de Atendimento do i-Manager.",
        "Abra a tela de Atendimento. " + RODE_DE_NOVO, ATENDENTE, True),

    # No meio do caminho
    "aviso_na_tela": (
        "O i-Manager está com um aviso aberto, esperando resposta.",
        "Leia o aviso, responda e feche o que ficou aberto. " + RODE_DE_NOVO, ATENDENTE, True),
    "tela_repetida": (
        "Tem telas repetidas abertas no i-Manager, e eu não sei em qual mexer.",
        "Feche as repetidas e deixe só a de Atendimento. " + RODE_DE_NOVO, ATENDENTE, True),
    "tela_nao_abriu": (
        "O i-Manager demorou e a próxima tela não abriu.",
        "Feche as telas que sobraram, deixe só a de Atendimento. " + RODE_DE_NOVO
        + " Se acontecer de novo, avise o Caio.", ATENDENTE, True),
    "acesso_remoto_caiu": (
        "A conexão com este computador caiu ou foi fechada, e sem tela eu não consigo clicar.",
        "Conecte de novo e deixe a janela aberta enquanto eu trabalho. " + RODE_DE_NOVO, ATENDENTE, True),
    "botao_fora_da_tela": (
        "O botão que eu precisava ficou fora da parte visível da tela.",
        "Maximize a janela do acesso remoto e não a diminua enquanto eu trabalho. " + RODE_DE_NOVO, ATENDENTE, True),
    "sem_foco": (
        "Outro programa ficou na frente do i-Manager e eu parei para não digitar no lugar errado.",
        "Feche o que apareceu na frente e não use o mouse enquanto eu trabalho. " + RODE_DE_NOVO, ATENDENTE, True),
    "campo_recusou": (
        "Um campo do i-Manager não aceitou o que eu escrevi.",
        "Feche as telas que sobraram, sem gravar. " + RODE_DE_NOVO + " Se acontecer de novo, avise o Caio.",
        ATENDENTE, True),
    "botao_nao_respondeu": (
        "Um botão ou uma lista do i-Manager não respondeu.",
        "Feche as telas que sobraram, sem gravar. " + RODE_DE_NOVO + " Se acontecer de novo, avise o Caio.",
        ATENDENTE, True),
    "campo_nao_encontrado": (
        "Não achei um campo que deveria estar na tela do i-Manager.",
        "Se o i-Manager foi atualizado há pouco, o robô precisa de ajuste. Avise o Caio.", CAIO, True),
    "os_preenchida_errada": (
        "O serviço ou a equipe da ordem de serviço ficou diferente do certo, e eu parei antes de gravar.",
        "Feche a ordem de serviço sem gravar e avise o Caio.", CAIO, True),
    "historico_nao_gravou": (
        "Pedi para gravar o histórico e a tela não fechou.", "Avise o Caio.", CAIO, True),
    "nao_assumiu": (
        "Gravei o histórico e não consegui confirmar que ele foi assumido.", "Avise o Caio.", CAIO, True),
    "limpeza_falhou": (
        "Uma tela do i-Manager não quis fechar depois do último cliente.",
        "Feche as telas que sobraram e deixe só a de Atendimento. " + RODE_DE_NOVO, ATENDENTE, True),
    "muitos_nao_encontrados": (
        "Não encontrei cinco contratos seguidos, e isso costuma ser a tela, não a planilha.",
        "Confira se o Filtro está em Contrato e se não há aviso aberto. " + RODE_DE_NOVO, ATENDENTE, True),
    "finalizar_a_mao": (
        "Parei no meio do contrato {contrato}, depois de começar a gravar.",
        "Você precisa terminar esta renovação à mão. {ate_onde_foi} Eu não vou mexer mais nesse contrato.",
        ATENDENTE, True),
    "erro_inesperado": (
        "Aconteceu algo que eu não conheço e parei por segurança.",
        "Avise o Caio e mande o relatório.", CAIO, True),
}

# Trecho da mensagem tecnica (sem acento, maiusculo) -> codigo. O primeiro que
# bater vale, entao o mais especifico vem antes.
_MARCAS = (
    ("NAO ESTA ABERTO", "imanager_fechado"),
    ("SESSOES DO I-MANAGER", "imanager_repetido"),
    ("FILTRO DA BUSCA ESTA EM", "filtro_errado"),
    ("CAIXA DE DIALOGO ABERTA", "aviso_na_tela"),
    ("SESSAO DO WINDOWS ESTA DESCONECTADA", "acesso_remoto_caiu"),
    ("FICOU FORA DA TELA", "botao_fora_da_tela"),
    ("TRAZER O I-MANAGER PARA A FRENTE", "sem_foco"),
    ("IDENTIFICAR A JANELA ALVO", "tela_nao_abriu"),
    ("TELAS DE", "tela_repetida"),
    ("JANELAS COM O TITULO", "tela_repetida"),
    ("A TELA 'ATENDIMENTO' NAO APARECEU", "atendimento_fechado"),
    ("NAO APARECEU", "tela_nao_abriu"),
    ("DA OS FICOU COMO", "os_preenchida_errada"),
    ("CLIQUEI EM GRAVAR", "historico_nao_gravou"),
    ("RECUSOU CANCELAR", "historico_nao_gravou"),
    ("NAO ACHEI O HISTORICO", "nao_assumiu"),
    ("NAO CONFIRMOU", "nao_assumiu"),
    ("FICOU DIFERENTE", "campo_recusou"),
    ("O DROPDOWN DO CAMPO", "botao_nao_respondeu"),
    ("CLICAR NO BOTAO", "botao_nao_respondeu"),
    ("NAO ACHEI O CAMPO", "campo_nao_encontrado"),
    ("LER O CAMPO", "campo_nao_encontrado"),
    ("PLANILHA NAO ENCONTRADA", "planilha_nao_encontrada"),
    ("COLUNAS OBRIGATORIAS", "planilha_colunas"),
    ("PLANILHA VAZIA", "planilha_vazia"),
    ("OUTRO PROGRAMA ESTA USANDO", "planilha_ocupada"),
    ("FORMATO NAO SUPORTADO", "planilha_formato"),
    ("POR DENTRO", "planilha_formato"),
    ("DANIFICADO", "planilha_formato"),
    ("NUM GRAFICO", "planilha_formato"),
    ("GRAVAR NO REGISTRO.CSV", "registro_travado"),
    ("GRAVO NO REGISTRO.CSV", "registro_travado"),
    ("LER O REGISTRO.CSV", "registro_travado"),
    ("REGISTRO.CSV TEM CONTEUDO", "registro_ilegivel"),
)


def _limpo(texto) -> str:
    sem_acento = unicodedata.normalize("NFKD", str(texto or ""))
    sem_acento = "".join(c for c in sem_acento if not unicodedata.combining(c))
    return " ".join(sem_acento.upper().split())


def descobrir(tecnico: str) -> str:
    """O codigo do motivo por tras de uma mensagem tecnica."""
    marca = _limpo(tecnico)
    for trecho, codigo in _MARCAS:
        if trecho in marca:
            return codigo
    return "erro_inesperado"


def placar(abertos: int, pedidos: int, nao_encontrados: int = 0, ensaio: bool = False) -> str:
    """'5 de 20 renovações abertas, 1 contrato não encontrado'"""
    if ensaio:
        frase = f"{abertos} de {pedidos} seriam abertas (foi só um ensaio, nada foi gravado)"
    else:
        frase = f"{abertos} de {pedidos} {'renovação aberta' if pedidos == 1 else 'renovações abertas'}"
    if nao_encontrados:
        frase += f", {nao_encontrados} contrato{'s' if nao_encontrados > 1 else ''} não encontrado{'s' if nao_encontrados > 1 else ''}"
    return frase


def montar(codigo: str, **dados) -> dict:
    """{codigo, mensagem, o_que_fazer, quem_resolve, problema}, com os dados no lugar."""
    if codigo not in MOTIVOS:
        codigo = "erro_inesperado"
    mensagem, fazer, quem, problema = MOTIVOS[codigo]
    dados = {"placar": "", "contrato": "", "ate_onde_foi": "", **dados}
    return {
        "codigo": codigo,
        "mensagem": mensagem.format(**dados),
        "o_que_fazer": fazer.format(**dados),
        "quem_resolve": quem,
        "problema": problema,
    }


# ---------------------------------------------------------------------------
# Ate onde foi o cliente que ficou pela metade
# ---------------------------------------------------------------------------

NAO, TALVEZ, SIM = "nao", "talvez", "sim"


def ate_onde_foi(os: str, historico: str, assumido: str) -> str:
    """
    O que a atendente precisa terminar a mao.

    Cada passo chega como "nao", "talvez" (o robo clicou e nao viu a prova) ou
    "sim" (viu a prova na tela). So o "sim" vira afirmacao; o resto e "confira".
    """
    if historico == NAO:
        if os == SIM:
            return "A ordem de serviço foi criada, falta gravar o histórico e assumir."
        return ("Confira se a ordem de serviço foi criada. Se foi, falta gravar o histórico e assumir. "
                "Se não foi, faça a abertura do começo.")
    ordem = "" if os == SIM else "Confira se a ordem de serviço foi criada. "
    if historico == TALVEZ:
        if os == SIM:
            ordem = "A ordem de serviço foi criada. "
        return ordem + "Confira se o histórico foi gravado. Se foi, falta só assumir."
    gravado = "A ordem de serviço e o histórico foram gravados" if os == SIM else "O histórico foi gravado"
    if assumido == NAO:
        return f"{ordem}{gravado}, falta assumir o histórico."
    return f"{ordem}{gravado}. Confira se ele foi assumido por você."


# ---------------------------------------------------------------------------
# Relatorio para o Caio
# ---------------------------------------------------------------------------

def _mesmo_tamanho(texto: str) -> str:
    """Sem acento e maiusculo, mantendo a posicao de cada letra."""
    saida = []
    for c in texto:
        base = unicodedata.normalize("NFD", c)[0].upper()
        saida.append(base if len(base) == 1 else c)
    return "".join(saida)


def sem_dados_de_cliente(texto: str, nomes=()) -> str:
    """Tira nome, CPF ou CNPJ, telefone e e-mail do texto tecnico."""
    texto = str(texto or "")
    for nome in sorted({" ".join(str(n).split()) for n in nomes if n}, key=len, reverse=True):
        if len(nome) < 4:
            continue
        padrao = r"\s+".join(re.escape(_mesmo_tamanho(p)) for p in nome.split())
        for achado in reversed(list(re.finditer(padrao, _mesmo_tamanho(texto)))):
            texto = texto[: achado.start()] + "(cliente)" + texto[achado.end():]
    texto = re.sub(r"\d{3}\.?\d{3}\.?\d{3}-\d{2}|\d{2}\.?\d{3}\.?\d{3}/\d{4}-?\d{2}", "(documento)", texto)
    texto = re.sub(r"\(?\b\d{2}\)?\s?9?\d{4}-\d{4}\b", "(telefone)", texto)
    return re.sub(r"[\w.+-]+@[\w-]+\.[\w.]+", "(e-mail)", texto)
