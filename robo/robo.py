# -*- coding: utf-8 -*-
"""
Abertura automatica de renovacoes no i-Manager.

DOIS MODOS
  --ensaio (padrao)  Busca o cliente e confere a regra de exclusao, mas NAO
                     inclui nem grava nada. Serve para ver de antemao quem
                     entraria e quem seria pulado.
  --valendo          Abre o historico e a ordem de servico de verdade.

Sempre roda com limite. Para o piloto, comece com --limite 1.

Uso:
    python robo.py planilha.xlsx
    python robo.py planilha.xlsx --valendo --limite 1
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

import config
import continuacao
import motivos
import parada
import planilha as pl
import registro
import ui

try:
    import atualizador
except Exception:  # o robo nao depende dele para trabalhar
    atualizador = None

PASTA = Path(__file__).resolve().parent

# O que a janela le para saber como a rodada vai e como acabou.
ANDAMENTO = PASTA / "andamento.json"
FIM = PASTA / "fim.json"

# Contrato que nao aparece acontece. Cinco seguidos e a tela que esta errada
# (filtro trocado, aviso por cima), e insistir so gasta a lista inteira.
LIMITE_NAO_ENCONTRADOS = 5

# O pedido de parada chega por tecla global (Ctrl+Alt+P / Ctrl+Alt+X) ou pelo
# arquivo parar.txt, que e como o botao da interface avisa - ver parada.py.
# O robo consulta ENTRE clientes, para nao deixar ninguem pela metade; so a
# emergencia interrompe no meio.


def pediram_para_parar() -> bool:
    return parada.pediu_parada()

# Ligado por --detalhado: narra cada passo dentro do i-Manager.
DETALHADO = False

# Avisos de debito respondidos no cliente da vez. Zerado a cada cliente e lido
# na hora de registrar, para o registro.csv mostrar quem estava inadimplente -
# do contrario o robo seguiria em frente sem deixar rastro de que seguiu.
INADIMPLENCIAS: list[str] = []

# Vai no relatorio do Caio: em que ponto o robo estava quando parou.
ULTIMO_PASSO = ""


@dataclass
class Atendimento:
    """O cliente da vez e ate onde a gravacao dele chegou de verdade."""

    item: pl.Renovacao | None = None
    valendo: bool = False
    # GRAVANDO ja esta no registro: daqui em diante toda falha vira CONFERIR.
    gravando: bool = False
    # "nao", "talvez" (cliquei e nao vi a prova) ou "sim" (vi a prova na tela).
    os: str = motivos.NAO
    historico: str = motivos.NAO
    assumido: str = motivos.NAO
    protocolo: str = ""


ATUAL = Atendimento()


def passo(mensagem: str) -> None:
    """
    Narra um passo, quando o modo detalhado esta ligado.

    Tambem e o ponto de checagem da parada de emergencia: como esta funcao e
    chamada entre um passo e outro dentro do cliente, e onde da para largar a
    tela sem ter acabado de mandar meia digitacao.
    """
    global ULTIMO_PASSO
    ULTIMO_PASSO = mensagem
    parada.conferir()
    if DETALHADO:
        print(f"      . {mensagem}", flush=True)


# ---------------------------------------------------------------------------
# Registro do que ja foi feito (permite retomar de onde parou)
# ---------------------------------------------------------------------------

def anotar(item: pl.Renovacao, valendo: bool, resultado: str, detalhe: str = "") -> None:
    """Escreve no registro.csv o que houve com um cliente."""
    if not valendo and resultado in (registro.GRAVANDO, registro.CONFERIR, registro.ABERTO, "ABRIRIA"):
        return  # ensaio nao abre nada: nao bloqueia ninguem nem enche o registro
    registro.registrar(item.contrato, item.nome, resultado, detalhe)


def antes_de_gravar() -> None:
    """
    Anota GRAVANDO antes do primeiro clique que cria algo no i-Manager.

    E a trava contra abrir em dobro. Se o robo morrer, a luz cair ou a tela
    travar logo depois do clique, o registro ja diz que aquele contrato PODE
    ter ordem de servico, e ninguem abre de novo sem olhar. Se nem isto der
    para anotar, o erro sobe e o clique nao acontece.
    """
    if not ATUAL.valendo:
        raise ui.ErroDeTela("Isto e um ensaio e eu ia gravar. Parei antes.")
    if not ATUAL.gravando:
        anotar(ATUAL.item, ATUAL.valendo, registro.GRAVANDO)
        ATUAL.gravando = True


# ---------------------------------------------------------------------------
# Passos dentro do i-Manager
# ---------------------------------------------------------------------------

def conferir_filtro(atendimento) -> None:
    """
    Confere que a busca esta filtrando por Contrato.

    O robo nao troca o filtro sozinho - o dropdown do Clarion e a parte mais
    fragil do processo. Ele so confere e se recusa a seguir se estiver errado,
    porque digitar um numero de contrato num campo de Nome nao acha nada e,
    pior, poderia achar o cliente errado.
    """
    rotulo = ui.ler(atendimento, config.ATENDIMENTO["filtro_rotulo"])
    if config.FILTRO_ESPERADO.upper() not in ui.normalizar(rotulo):
        raise ui.ErroDeTela(
            f"O filtro da busca esta em {rotulo!r} e precisa estar em "
            f"{config.FILTRO_ESPERADO!r}. Troque no campo 'Filtro:' da tela de "
            "Atendimento e rode de novo."
        )
    passo(f"filtro conferido: {rotulo}")


def buscar_contrato(numero: str) -> None:
    """Procura o assinante pelo numero do contrato na tela de Atendimento."""
    if ui.dispensar_erro_nettalk():
        passo("dispensei um NetTalk Object Error")

    passo("localizando a tela de Atendimento")
    atendimento = ui.tela("atendimento")

    conferir_filtro(atendimento)

    passo(f"digitando o contrato {numero} e buscando")
    ui.digitar_e_buscar(atendimento, config.ATENDIMENTO["campo_busca"], numero)

    if DETALHADO:
        try:
            achados = ui.linhas_da_lista(atendimento, config.ATENDIMENTO["lista_assinantes"])
            passo(f"a busca retornou {len(achados)} assinante(s)")
            for linha in achados[:3]:
                passo(f"  -> {linha[:70]}")
        except ui.ErroDeTela:
            passo("nao consegui ler a lista de assinantes (segue mesmo assim)")


def abrir_historicos() -> object:
    """Abre a lista de historicos do assinante e fecha a Recorrencia, se vier."""
    atendimento = ui.tela("atendimento")

    passo("clicando em Historico")
    ui.clicar(atendimento, config.ATENDIMENTO["btn_historico"])

    if ui.dispensar_erro_nettalk():
        passo("dispensei um NetTalk Object Error")
    if ui.fechar_se_aparecer(config.JANELA_RECORRENCIA):
        passo("fechei a Recorrencia de Historico")

    passo("aguardando a lista de historicos")
    return ui.tela("historico_lista")


def conferir_cliente_certo(lista_historicos, contrato: str) -> None:
    """
    Confirma que a tela aberta e a do contrato que pedimos.

    A lista de assinantes nao e legivel, entao a busca sozinha nao diz se
    achou alguem. A ancora e o campo 16429, que traz o contrato do assinante
    carregado e esta preenchido MESMO quando o cliente nao tem historico
    nenhum. (O campo 16435 mostra o contrato do historico selecionado e fica
    vazio com a lista vazia - usa-lo aqui abortava clientes sem historico.)
    """
    campos = ui.mapa_de_campos(lista_historicos.handle)

    def so_digitos(valor: str) -> str:
        return "".join(c for c in valor.split("-")[0] if c.isdigit()).lstrip("0")

    na_tela = so_digitos(campos.get(config.HISTORICO_LISTA["contrato_atual"], ""))
    esperado = registro.chave(contrato)

    if not na_tela:
        raise ui.ClienteNaoConfere(
            "a tela de historico nao mostrou nenhum contrato - a busca nao "
            "carregou o assinante"
        )

    if na_tela != esperado:
        # NAO e necessariamente cliente errado: assinante com mais de um ponto
        # abre no contrato "atual" dele, que pode ser o outro. Quem decide e a
        # conferencia dentro da OS, onde o contrato e legivel. Ate la nada e
        # gravado, entao da para seguir e descobrir.
        passo(
            f"a tela abriu no contrato {na_tela} e nao no {esperado} - "
            "pode ser assinante com mais de um ponto; vou conferir na OS"
        )
        return False

    # Confirmacao extra, quando ha algum historico selecionado. Divergir aqui
    # NAO e erro: o assinante com mais de um ponto abre a lista com uma linha
    # do outro contrato destacada (visto em campo: contrato pedido, veio a
    # lista com um historico de outro contrato do mesmo titular).
    # Nada foi escrito ainda, e quem decide o contrato de verdade e a
    # conferencia dentro da OS, que cancela e tenta a proxima posicao ate bater.
    detalhe = campos.get(config.HISTORICO_LISTA["contrato"], "").strip()
    if detalhe and so_digitos(detalhe) != esperado:
        passo(
            f"o historico selecionado e do contrato {detalhe!r}, nao do "
            f"{esperado} - assinante com mais de um ponto; vou conferir na OS"
        )
        return False

    passo(f"cliente conferido: contrato {na_tela}" + (f" ({detalhe})" if detalhe else " (sem historicos)"))
    return True


def tem_historico_que_bloqueia(lista_historicos) -> str | None:
    """
    Devolve o assunto que impede a abertura, ou None se pode seguir.

    Hoje esta desligada (config.CONFERIR_HISTORICO_EXISTENTE): a lista de
    historicos e um ClaList do Clarion e nao publica o texto das linhas, e
    nenhum campo legivel mostra o Assunto do historico selecionado.
    """
    if not config.CONFERIR_HISTORICO_EXISTENTE:
        passo("conferencia de historico existente DESLIGADA - vale a planilha")
        return None

    linhas = ui.linhas_da_lista(lista_historicos, config.HISTORICO_LISTA["lista"])
    passo(f"o cliente tem {len(linhas)} historico(s) na lista")
    for linha in linhas:
        if DETALHADO and linha.strip():
            passo(f"  | {linha[:80]}")
        texto = ui.normalizar(linha)
        for assunto in config.ASSUNTOS_QUE_BLOQUEIAM:
            if ui.normalizar(assunto) in texto:
                passo(f"BLOQUEIO: encontrei {assunto}")
                return assunto
    passo("nenhum historico impeditivo - pode abrir")
    return None


def preencher_historico(item: pl.Renovacao) -> object:
    """Inclui o historico e preenche os campos. Ainda nao grava."""
    lista = ui.tela("historico_lista")
    ui.clicar(lista, config.HISTORICO_LISTA["btn_incluir_historico"])

    formulario = ui.tela("historico_form")
    ui.escolher_na_lista(formulario, config.HISTORICO["grupo"], config.GRUPO)
    ui.escolher_na_lista(formulario, config.HISTORICO["assunto"], config.ASSUNTO)
    ui.escolher_na_lista(formulario, config.HISTORICO["contato"], config.CONTATO)
    ui.escolher_na_lista(formulario, config.HISTORICO["situacao"], config.SITUACAO)

    ui.escrever(formulario, config.HISTORICO["texto"], item.texto)

    return formulario


def escolher_contrato_e_abrir_os(item: pl.Renovacao, posicoes: int = 8) -> None:
    """
    Escolhe o contrato certo no dropdown e deixa a OS aberta e conferida.

    Por que por tentativa: o dropdown do Clarion nao e legivel, e o assinante
    pode ter mais de um ponto (ha quem tenha dois). Entao o
    robo escolhe uma posicao, abre a OS - onde o contrato APARECE num campo
    legivel - e confere. Se nao for o contrato pedido, cancela a OS, volta e
    tenta a proxima posicao. Nada e gravado enquanto nao bater.

    As duas primeiras linhas do popup sao cabecalho, e por isso a posicao 1
    costuma nem habilitar o botao de OS.
    """
    formulario = ui.tela("historico_form")
    campos = config.ORDEM_SERVICO_INCLUSAO
    esperado = registro.chave(item.contrato)
    vistos: list[str] = []

    for posicao in range(0, posicoes + 1):
        passo(f"escolhendo o contrato na posicao {posicao} da lista")
        ui.selecionar_no_drop(formulario, config.HISTORICO["contrato"], passos=posicao)

        if not ui.habilitado(formulario, config.HISTORICO["btn_ordem_servico"]):
            passo("posicao sem contrato (botao de OS nao habilitou)")
            continue

        passo("abrindo a Ordem de Servico")
        ui.clicar(formulario, config.HISTORICO["btn_ordem_servico"])
        lista_os = ui.tela("os_lista")
        ui.clicar(lista_os, config.ORDEM_SERVICO_LISTA["btn_incluir"])
        inclusao = ui.tela("os_inclusao")

        na_os = ui.ler(inclusao, campos["contrato_codigo"])
        if registro.chave(na_os) == esperado:
            passo(f"contrato conferido na OS: {na_os}")
            return

        # Contrato errado: desfaz tudo sem gravar e tenta a proxima posicao.
        vistos.append(na_os)
        passo(f"a OS abriu no contrato {na_os} - cancelando e tentando outra posicao")
        ui.clicar(inclusao, campos["btn_cancelar"])
        time.sleep(0.8)
        tratar_dialogos()
        if ui.telas("os_lista"):
            ui.clicar(ui.tela("os_lista"), config.ORDEM_SERVICO_LISTA["btn_fechar"])
            time.sleep(0.8)

    raise ui.ClienteNaoConfere(
        f"nao achei o contrato {item.contrato} no dropdown do assinante "
        f"(as posicoes testadas deram: {', '.join(vistos) or 'nenhuma valida'})"
    )


def preencher_ordem_servico(item: pl.Renovacao) -> None:
    """Preenche e grava a OS que ja esta aberta e conferida."""
    inclusao = ui.tela("os_inclusao")
    campos = config.ORDEM_SERVICO_INCLUSAO
    ui.escolher_na_lista(inclusao, campos["servico"], config.OS_SERVICO)

    # A ADVERTENCIA DE INADIMPLENCIA NASCE EXATAMENTE AQUI.
    #
    # Ao escolher o servico de um contrato em atraso, o i-Manager abre a caixa
    # "contrato com situacao inadimplente, tem certeza que deseja continuar?".
    # Caixa aberta desabilita a JANELA INTEIRA, entao a linha seguinte escreve
    # no campo Equipe e o campo simplesmente nao aceita - e o cliente cai com
    #
    #     Escrevi no campo 16396 3x e ficou diferente.
    #     Esperado 'EQUIPE ADMINISTRATIVA', ficou ''.
    #
    # que parece problema do dropdown e nao tem nada a ver com a causa.
    #
    # A v1.11 ensinou o tratar_dialogos a RECONHECER essa caixa, mas nao
    # adiantou: esta funcao nao chamava o tratador em lugar nenhum. Encadear
    # quatro operacoes de campo sem conferir caixa entre elas so funciona
    # enquanto nenhuma caixa aparece no meio - e aqui aparece.
    tratar_dialogos()
    ui.escolher_na_lista(inclusao, campos["equipe"], config.OS_EQUIPE)
    # Barato: sem caixa aberta, isto e uma varredura de janelas e volta.
    tratar_dialogos()
    ui.escrever(inclusao, campos["agendamento_data"], dt.date.today().strftime("%d/%m/%Y"))
    ui.escrever(inclusao, campos["observacoes"], item.texto)
    tratar_dialogos()
    # O campo Periodo fica como veio ("Manha") - decisao do Caio.

    # Conferencia final antes de gravar. O Caio pegou uma OS em que o campo
    # Equipe tinha ficado com um NUMERO no lugar de "EQUIPE ADMINISTRATIVA" -
    # o campo e de busca por codigo/descricao e pode resolver errado. Melhor
    # parar aqui do que gravar uma OS na equipe errada.
    for rotulo, chave, esperado in (
        ("Servico", "servico", config.OS_SERVICO),
        ("Equipe", "equipe", config.OS_EQUIPE),
    ):
        na_tela = ui.ler(inclusao, campos[chave])
        if ui.normalizar(na_tela) != ui.normalizar(esperado):
            raise ui.ErroDeTela(
                f"O campo {rotulo} da OS ficou como {na_tela!r} e deveria ser "
                f"{esperado!r}. Abortei antes de gravar."
            )
        passo(f"{rotulo} conferido: {na_tela}")

    passo("gravando a Ordem de Servico")
    janela_da_os = ui.alca_de(inclusao)
    antes_de_gravar()
    ATUAL.os = motivos.TALVEZ
    ui.clicar(inclusao, campos["btn_gravar"])
    time.sleep(1.2)

    # A lista de OS PRECISA ser fechada aqui. Enquanto ela fica aberta por
    # cima, o clique no Gravar do formulario de historico nao tem efeito - e
    # a rodada termina com a OS criada e o historico por gravar.
    if ui.telas("os_lista"):
        # O formulario acabou e a lista voltou: a ordem de servico existe. So
        # serve para dizer a atendente o que falta, se algo parar daqui em
        # diante; nao muda o caminho do robo.
        if ui.fechou(janela_da_os):
            ATUAL.os = motivos.SIM
        passo("fechando a lista de OS")
        ui.clicar(ui.tela("os_lista"), config.ORDEM_SERVICO_LISTA["btn_fechar"])
        time.sleep(1.0)


def tratar_dialogos(limite: int = 8) -> list[str]:
    """
    Responde as caixas de dialogo conhecidas do i-Manager.

    Elas nao aparecem sempre no mesmo momento - o "Deseja finalizar
    histórico?" ja apareceu depois do formulario fechar, quando o robo ja
    tinha seguido em frente. Como caixa aberta DESABILITA a janela inteira,
    tudo que vem depois falha em silencio. Por isso passamos por aqui a cada
    passo, e nao so onde a caixa era esperada.

    Caixa desconhecida nao e respondida: fica para o operador decidir.
    """
    tratadas: list[str] = []
    sem_progresso = 0

    for _ in range(limite):
        abertas = ui.dialogos_abertos()
        if not abertas:
            break
        _, texto = abertas[0]
        marca = ui.normalizar(texto)
        antes = len(abertas)

        if "FINALIZAR" in marca:
            ui.responder_pergunta(resposta_sim=config.FINALIZAR_HISTORICO, espera=2)
        elif "ASSUMIDO" in marca or "RESPONSAVEL" in marca:
            ui.dar_ok(espera=2)
        elif "CANCELAR" in marca:
            ui.responder_pergunta(resposta_sim=True, espera=2)
        elif any(m in marca for m in config.MARCAS_INADIMPLENTE):
            if not config.SEGUIR_COM_INADIMPLENTE:
                passo(f"cliente em debito e a orientacao e parar: {texto[:50]}")
                break
            # A caixa TERMINA em pergunta ("tem certeza que deseja
            # continuar?") mas so tem o botao OK - conferido na tela em
            # 02/09/2026. Por isso o OK vem primeiro; o Sim fica de reserva
            # para o dia em que a Interfocus resolver por dois botoes ali.
            if ui.dar_ok(espera=2) is None:
                ui.responder_pergunta(resposta_sim=True, espera=1.5)
            INADIMPLENCIAS.append(texto)
        else:
            break

        tratadas.append(texto)
        time.sleep(0.4)

        # A mesma caixa pode aparecer varias vezes seguidas - sao instancias
        # empilhadas na fila do i-Manager, nao repeticao da mesma. O criterio
        # de parada e o PROGRESSO: se responder nao reduz a fila, insistir nao
        # adianta e so gasta tempo.
        depois = len(ui.dialogos_abertos())
        if depois >= antes:
            sem_progresso += 1
            if sem_progresso >= 3:
                passo(f"a fila de caixas nao diminui, parei: {texto[:50]}")
                break
        else:
            sem_progresso = 0

    if len(tratadas) > 2:
        passo(f"respondi {len(tratadas)} caixas ({tratadas[0][:45]})")
    elif tratadas:
        for t in tratadas:
            passo(f"caixa respondida: {t[:60]}")
    return tratadas


# O ui nao pode importar o robo (importacao circular), entao o robo se
# apresenta: daqui em diante, quando um campo recusar o valor, o escrever()
# confere se ha caixa travando a janela e manda responder por aqui.
ui.DESTRAVAR = tratar_dialogos


def selecionar_historico(lista, protocolo: str, max_linhas: int = 40) -> None:
    """
    Deixa selecionado na lista o historico do protocolo informado.

    Clicar na primeira linha nao serve: a lista tem historicos antigos, e ja
    aconteceu de o robo selecionar um de 2026-07 em vez do recem-criado. Como
    a lista nao e legivel, andamos linha a linha conferindo o protocolo no
    painel de detalhe, que e legivel.
    """
    from pywinauto import keyboard

    alvo = "".join(c for c in protocolo if c.isdigit())
    campo_protocolo = config.HISTORICO_LISTA["protocolo"]

    ui.garantir_foco(lista)
    ui.clique_de_mouse(ui.campo(lista, config.HISTORICO_LISTA["lista"]), coords=(120, 10))
    time.sleep(0.5)
    keyboard.send_keys("{HOME}")
    time.sleep(0.5)

    for linha in range(max_linhas):
        atual = ui.mapa_de_campos(lista.handle).get(campo_protocolo, "").strip()
        if "".join(c for c in atual if c.isdigit()) == alvo:
            passo(f"historico {protocolo} selecionado na linha {linha + 1}")
            return
        keyboard.send_keys("{DOWN}")
        time.sleep(0.35)

    raise ui.ErroDeTela(
        f"Nao achei o historico {protocolo} na lista depois de {max_linhas} "
        "linhas - nao vou assumir outro no lugar."
    )


def gravar_historico(formulario, protocolo: str, tentativas: int = 3) -> None:
    """
    Grava o historico e so volta quando tiver certeza de que gravou.

    Um clique so nao basta: depois de fechar a lista de OS o formulario perde
    o primeiro plano, e o Clarion ignora o clique sem dar erro nenhum. Ja
    aconteceu de a rodada terminar com a OS criada e o historico por gravar.

    A prova de que gravou e o formulario sumir da tela. Enquanto ele estiver
    ali, insistimos - trazendo a janela para a frente e, na segunda tentativa,
    com clique de mouse de verdade.
    """
    for tentativa in range(1, tentativas + 1):
        passo(f"gravando o historico (tentativa {tentativa})")
        ui.garantir_foco(formulario)
        time.sleep(0.3)
        ATUAL.historico = motivos.TALVEZ

        try:
            if tentativa == 1:
                ui.clicar(formulario, config.HISTORICO["btn_gravar"])
            else:
                ui.clique_de_mouse(ui.campo(formulario, config.HISTORICO["btn_gravar"]))
        except ui.SemTela:
            raise
        except ui.ErroDeTela:
            pass

        # Espera o desfecho: ou aparece a pergunta de finalizar, ou o
        # formulario fecha. As duas coisas podem levar alguns segundos.
        limite = time.time() + 10
        while time.time() < limite:
            pergunta = ui.responder_pergunta(
                resposta_sim=config.FINALIZAR_HISTORICO, espera=0.4
            )
            if pergunta:
                passo(f"respondi NAO em: {pergunta[:60]}")
            if not ui.telas("historico_form"):
                passo("historico gravado")
                # A pergunta de finalizar as vezes chega DEPOIS do formulario
                # fechar. Se ficar sem resposta, trava o proximo passo.
                time.sleep(0.8)
                tratar_dialogos()
                return
            time.sleep(0.3)

    raise ui.ErroDeTela(
        f"Cliquei em Gravar {tentativas}x e o formulario do historico continua "
        f"aberto (protocolo {protocolo}). A ORDEM DE SERVICO PODE JA TER SIDO "
        "CRIADA - confira este cliente na mao antes de rodar de novo."
    )


def gravar_e_assumir() -> str:
    """Grava o historico, responde NAO ao 'finalizar?' e assume o historico."""
    formulario = ui.tela("historico_form")
    protocolo = ""
    try:
        protocolo = ui.ler(formulario, config.HISTORICO["protocolo"])
    except ui.ErroDeTela:
        pass
    ATUAL.protocolo = protocolo

    gravar_historico(formulario, protocolo)

    if config.ASSUMIR_HISTORICO:
        tratar_dialogos()
        lista = ui.tela("historico_lista")

        # Selecionar A LINHA CERTA - a do historico que acabamos de criar.
        selecionar_historico(lista, protocolo)
        if registro.chave(protocolo):
            ATUAL.historico = motivos.SIM  # esta na lista, com o nosso protocolo

        passo("assumindo o historico")
        ATUAL.assumido = motivos.TALVEZ
        ui.clicar(lista, config.HISTORICO_LISTA["btn_assumir"])
        time.sleep(1.2)
        avisos = tratar_dialogos()
        ui.dispensar_erro_nettalk()

        # A confirmacao que vale e a do proprio sistema. Ele responde
        # "Histórico assumido!" quando assume agora, ou "O usuário logado ... ja
        # e o responsável" quando ja era - os dois sao desfecho bom.
        confirmou = any(
            "ASSUMIDO" in ui.normalizar(a) or "RESPONSAVEL" in ui.normalizar(a)
            for a in avisos
        )

        # O painel de detalhe NAO se atualiza sozinho depois da caixa de aviso:
        # o Responsável continua aparecendo vazio mesmo com o historico ja
        # assumido. Reselecionar a linha forca a leitura correta.
        try:
            selecionar_historico(lista, protocolo)
        except ui.ErroDeTela:
            pass

        campos = ui.mapa_de_campos(lista.handle)
        responsavel = campos.get(config.HISTORICO_LISTA["responsavel"], "").strip()

        if responsavel:
            passo(f"historico {protocolo} assumido por {responsavel}")
        elif confirmou:
            passo(f"historico {protocolo} assumido (sistema confirmou)")
        else:
            raise ui.ErroDeTela(
                f"Assumi o historico {protocolo} e o sistema nao confirmou, "
                "nem o campo Responsável preencheu."
            )

    return protocolo


def fechar_historicos() -> list[str]:
    """
    Deixa a tela limpa para o proximo cliente. Devolve o que NAO conseguiu.

    Fecha tambem a OS e o formulario de historico se tiverem sobrado abertos -
    e o caso quando o contrato nao foi encontrado no dropdown, em que o
    formulario ja esta preenchido mas nao deve ser gravado.
    """
    sobrou: list[str] = []

    def tentar(nome: str, acao) -> None:
        try:
            acao()
        except ui.ErroDeTela as erro:
            passo(f"nao consegui fechar {nome}: {erro}")
            # Falhar porque a tela ja tinha se fechado sozinha nao e problema.
            if ui.telas(nome):
                sobrou.append(f"{nome}: {erro}")

    def cancelar_os() -> None:
        ui.clicar(ui.tela("os_inclusao"), config.ORDEM_SERVICO_INCLUSAO["btn_cancelar"])
        time.sleep(0.8)
        tratar_dialogos()

    def fechar_lista_de_os() -> None:
        ui.clicar(ui.tela("os_lista"), config.ORDEM_SERVICO_LISTA["btn_fechar"])
        time.sleep(0.8)

    def cancelar_historico() -> None:
        formulario = ui.tela("historico_form")
        ui.clicar(formulario, config.HISTORICO["btn_cancelar"])
        time.sleep(0.8)
        tratar_dialogos()

        # O i-Manager RECUSA cancelar um historico de onde ja se abriu uma
        # ordem de servico. Nesse caso cancelar e o oposto do que se quer:
        # a OS existe, entao o historico tem de existir tambem. Gravamos.
        negado = [t for _, t in ui.dialogos_abertos() if "NEGADO" in ui.normalizar(t)]
        if negado:
            passo("cancelamento recusado (ja ha OS) - vou gravar o historico")
            # E a prova de que existe ordem de servico: o contrato bloqueia
            # aqui, senao a segunda tentativa abriria tudo de novo.
            antes_de_gravar()
            ATUAL.os = motivos.SIM
            ui.dar_ok(espera=3)
            time.sleep(0.5)
            if ui.telas("historico_form"):
                protocolo = ui.ler(formulario, config.HISTORICO["protocolo"])
                ATUAL.protocolo = protocolo
                gravar_historico(formulario, protocolo)

    def fechar_lista() -> None:
        lista = ui.tela("historico_lista", espera=2, obrigatoria=False)
        if lista is not None:
            ui.clicar(lista, config.HISTORICO_LISTA["btn_fechar"])
            time.sleep(0.5)
            tratar_dialogos()

    tratar_dialogos()
    if ui.telas("os_inclusao"):
        tentar("os_inclusao", cancelar_os)
    if ui.telas("os_lista"):
        tentar("os_lista", fechar_lista_de_os)
    if ui.telas("historico_form"):
        tentar("historico_form", cancelar_historico)
    tentar("historico_lista", fechar_lista)
    return sobrou


# ---------------------------------------------------------------------------
# Um cliente
# ---------------------------------------------------------------------------

def processar(item: pl.Renovacao, valendo: bool) -> tuple[str, str]:
    """
    Faz um cliente. Devolve (resultado, detalhe).

    Nao limpa a tela no fim: quem chama anota o desfecho no registro ANTES, e
    so entao limpa. Uma limpeza que falha nao pode apagar um ABERTO.
    """

    # Caixa esquecida do cliente anterior desabilita a janela e faz este
    # falhar de um jeito que nao tem nada a ver com a causa. Se sobrar alguma
    # que o robo nao consegue fechar, e melhor parar o lote do que processar
    # dezenas de clientes com a tela travada.
    tratar_dialogos()
    ui.exigir_tela_livre()

    inicio = time.time()
    buscar_contrato(item.contrato)
    ui.cronometrar("buscar_contrato", inicio)
    inicio = time.time()
    lista = abrir_historicos()
    ui.cronometrar("abrir_historicos", inicio)
    conferir_cliente_certo(lista, item.contrato)

    bloqueio = tem_historico_que_bloqueia(lista)
    if bloqueio:
        return "PULADO", f"ja tem historico de {bloqueio}"

    if not valendo:
        return "ABRIRIA", "ensaio - nada foi gravado"

    # Ate abrir a OS, NADA foi escrito no sistema - da para limpar e tentar de
    # novo. E o que salva das intermitencias do Clarion (dropdown que nao
    # abre, campo que nao aceita valor), que sao a maioria das falhas.
    #
    # Depois da OS aberta nao ha volta: o proprio i-Manager recusa cancelar o
    # historico ("Cancelamento de Histórico Negado, pois foi aberta uma ordem
    # de serviço"). Por isso a repeticao para exatamente aqui.
    for tentativa in (1, 2):
        try:
            inicio = time.time()
            preencher_historico(item)
            ui.cronometrar("preencher_historico", inicio)
            inicio = time.time()
            escolher_contrato_e_abrir_os(item)
            ui.cronometrar("escolher_contrato_e_abrir_os", inicio)
            break
        except (ui.ClienteNaoConfere, ui.SemTela):
            raise
        except ui.ErroDeTela as erro:
            if tentativa == 2:
                raise
            passo(f"falhou antes de gravar ({erro}); limpando e tentando de novo")
            fechar_historicos()
            if ATUAL.gravando:
                raise ui.ErroDeTela(
                    "O i-Manager recusou cancelar o historico, porque ja ha uma "
                    "ordem de servico aberta a partir dele."
                ) from erro
            tratar_dialogos()
            buscar_contrato(item.contrato)
            abrir_historicos()

    inicio = time.time()
    preencher_ordem_servico(item)
    ui.cronometrar("preencher_ordem_servico", inicio)
    inicio = time.time()
    protocolo = gravar_e_assumir()
    ui.cronometrar("gravar_e_assumir", inicio)
    return "ABERTO", f"protocolo {protocolo}" if protocolo else ""


# Falhas de limpeza que ja tem explicacao melhor do que "a tela nao fechou".
_LIMPEZA_COM_CAUSA = ("acesso_remoto_caiu", "botao_fora_da_tela", "sem_foco", "aviso_na_tela")


def atender(item: pl.Renovacao, valendo: bool, rodada: "Rodada"):
    """
    Processa um cliente, anota no registro e limpa a tela, nesta ordem.

    Devolve (resultado, detalhe, parar). `parar` e None para seguir o lote, ou
    (codigo do motivo, texto tecnico). Nenhuma excecao sai daqui.
    """
    global ATUAL
    ATUAL = Atendimento(item=item, valendo=valendo)
    INADIMPLENCIAS.clear()
    parar = None

    def guardar() -> None:
        nonlocal parar
        try:
            anotar(item, valendo, resultado, detalhe)
        except (registro.RegistroTravado, registro.RegistroIlegivel) as erro:
            # O GRAVANDO ja esta no disco e segura o contrato. O desfecho fica
            # guardado para uma ultima tentativa quando a rodada encerrar.
            rodada.por_anotar.append((item, resultado, detalhe))
            parar = parar or (motivos.descobrir(str(erro)), str(erro))

    def virar_conferir(texto: str) -> None:
        nonlocal resultado, detalhe
        resultado = registro.CONFERIR
        partes = [texto, f"protocolo {ATUAL.protocolo}" if ATUAL.protocolo else "", ate_onde_foi()]
        detalhe = "; ".join(p for p in partes if p)

    try:
        resultado, detalhe = processar(item, valendo)
    except (parada.ParadaDeEmergencia, KeyboardInterrupt) as erro:
        # Nao tenta limpar a tela: o operador pediu para largar, e insistir
        # e justamente o que ele quis impedir. A proxima rodada fecha o que
        # tiver ficado aberto.
        resultado, detalhe = "INTERROMPIDO", str(erro) or "Ctrl+C"
        parar = ("parada_agora", "")
    except ui.ClienteNaoConfere as erro:
        # Nada foi escrito: da para pular so este e seguir o lote.
        resultado, detalhe = "NAO ENCONTRADO", str(erro)
    except (ui.ErroDeTela, registro.RegistroTravado, registro.RegistroIlegivel) as erro:
        resultado, detalhe = "ERRO", str(erro)
    except Exception as erro:  # nada pode derrubar o lote sem anotar
        resultado, detalhe = "ERRO", f"{type(erro).__name__}: {erro}"

    tecnico = detalhe
    if ATUAL.gravando and resultado != registro.ABERTO:
        virar_conferir(detalhe)
    if resultado in ("ERRO", registro.CONFERIR):
        parar = parar or (motivos.descobrir(tecnico), tecnico)
    if INADIMPLENCIAS:
        detalhe = (detalhe + "; " if detalhe else "") + "cliente em debito"

    guardar()

    if resultado in (registro.ABERTO, "PULADO", "ABRIRIA", "NAO ENCONTRADO"):
        inicio = time.time()
        falha = ""
        try:
            falha = "; ".join(fechar_historicos())
        except (parada.ParadaDeEmergencia, KeyboardInterrupt):
            parar = ("parada_agora", "")
        except Exception as erro:
            falha = str(erro) or type(erro).__name__
        ui.cronometrar("fechar_historicos", inicio)
        if falha:
            causa = motivos.descobrir(falha)
            parar = parar or (causa if causa in _LIMPEZA_COM_CAUSA else "limpeza_falhou", falha)
        if ATUAL.gravando and resultado != registro.ABERTO:
            # A limpeza descobriu que ja existia ordem de servico.
            texto = "o i-Manager recusou cancelar o historico, ja ha ordem de servico"
            virar_conferir(texto)
            parar = parar or (motivos.descobrir(texto), texto)
            guardar()

    return resultado, detalhe, parar


def ate_onde_foi() -> str:
    return motivos.ate_onde_foi(ATUAL.os, ATUAL.historico, ATUAL.assumido)


# ---------------------------------------------------------------------------
# A rodada
# ---------------------------------------------------------------------------

def gravar_json(caminho: Path, dados: dict) -> None:
    """
    Troca o arquivo de uma vez: quem le ve o antigo ou o novo, nunca meio.

    Falhar aqui nao pode parar o robo - e so o recado para a janela.
    """
    provisorio = caminho.with_name(caminho.name + ".tmp")
    try:
        with open(provisorio, "w", encoding="utf-8") as saida:
            json.dump(dados, saida, ensure_ascii=False, indent=1)
            saida.flush()
            os.fsync(saida.fileno())
        for tentativa in range(20):
            try:
                os.replace(provisorio, caminho)
                return
            except PermissionError:  # a janela esta lendo neste instante
                time.sleep(0.05)
    except OSError:
        pass


@dataclass
class Rodada:
    """Tudo que se sabe da rodada, para o andamento.json e o fim.json."""

    valendo: bool = False
    planilha: str = ""
    atendente: str = ""
    todos: list[pl.Renovacao] = field(default_factory=list)  # quem ainda falta na planilha
    fila: list[pl.Renovacao] = field(default_factory=list)  # quem entra nesta rodada
    nomes: list[str] = field(default_factory=list)
    repetidos: int = 0
    para_conferir: list[str] = field(default_factory=list)  # de rodadas anteriores
    posicao: int = 0
    contrato: str = ""
    desfechos: dict[str, str] = field(default_factory=dict)
    a_mao: list[dict] = field(default_factory=list)
    por_anotar: list[tuple] = field(default_factory=list)

    def contar(self, resultado: str) -> int:
        return sum(1 for r in self.desfechos.values() if r == resultado)

    def _comum(self) -> dict:
        return {
            "versao": config.VERSAO,
            "quando": dt.datetime.now().strftime("%d/%m/%Y %H:%M:%S"),
            "ensaio": not self.valendo,
            "atendente": self.atendente,
            "contrato": self.contrato,
            "posicao": self.posicao,
            "abertos": self.contar(registro.ABERTO),
        }

    def andar(self, rodando: bool = True) -> None:
        """Atualiza o andamento.json. Sem nome de cliente."""
        gravar_json(ANDAMENTO, {
            **self._comum(),
            "rodando": rodando,
            "pid": os.getpid(),
            "total": len(self.fila),
            "contagem": {r: self.contar(r) for r in sorted(set(self.desfechos.values()))},
            "ultimos": [
                {"contrato": c, "resultado": r} for c, r in list(self.desfechos.items())[-10:]
            ],
        })

    def concluir_cliente(self, item: pl.Renovacao, resultado: str) -> None:
        self.desfechos[item.contrato] = resultado
        if resultado == registro.CONFERIR:
            self.a_mao.append({
                "contrato": item.contrato,
                "protocolo": ATUAL.protocolo,
                "ate_onde_foi": ate_onde_foi(),
            })
        self.andar()

    def _ainda_faltam(self) -> list[pl.Renovacao]:
        """
        Quem vai para a planilha de continuacao.

        Entram os que o robo nem viu e os que falharam ANTES da gravacao. Quem
        pode ter ficado pela metade nunca entra: vai para finalizar_a_mao. Os
        nao encontrados vao para o fim, senao a proxima rodada comecaria por
        eles e pararia de novo no mesmo lugar.
        """
        voltam = [i for i in self.todos
                  if self.desfechos.get(i.contrato) in (None, "ERRO", "INTERROMPIDO")]
        return voltam + [i for i in self.todos if self.desfechos.get(i.contrato) == "NAO ENCONTRADO"]

    def encerrar(self, codigo: str, tecnico: str = "") -> int:
        """Escreve o fim.json, diz o desfecho e devolve o codigo de saida."""
        for item, resultado, detalhe in self.por_anotar:
            try:
                anotar(item, self.valendo, resultado, detalhe)
            except Exception:
                tecnico += f" | FICOU SEM ANOTAR: contrato {item.contrato} {resultado} {detalhe}"

        causa = codigo
        if self.a_mao and motivos.MOTIVOS.get(codigo, ("", "", "", True))[3]:
            codigo = "finalizar_a_mao"
        abertos = self.contar(registro.ABERTO if self.valendo else "ABRIRIA")
        da_vez = self.a_mao[-1] if self.a_mao else {"contrato": self.contrato, "ate_onde_foi": ""}
        fim = motivos.montar(
            codigo,
            placar=motivos.placar(abertos, len(self.fila), self.contar("NAO ENCONTRADO"), not self.valendo),
            contrato=da_vez["contrato"], ate_onde_foi=da_vez["ate_onde_foi"],
        )
        extras = []
        if self.a_mao and codigo != "finalizar_a_mao":
            extras.append(f"Você precisa terminar à mão o contrato {da_vez['contrato']}. {da_vez['ate_onde_foi']}")
        if self.para_conferir and codigo == "nada_a_fazer":
            extras.append("Estes contratos pararam no meio em outra rodada e esperam conferência: "
                          + ", ".join(self.para_conferir) + ".")

        # So ha o que continuar se a rodada chegou a comecar. Antes disso, a
        # planilha de continuacao seria uma copia da mesma.
        nova = None
        faltam = self._ainda_faltam()
        if self.valendo and self.posicao and faltam and codigo != "concluido":
            try:
                arquivo, quantos = continuacao.gerar(self.planilha, faltam)
                nova = {"arquivo": str(arquivo), "quantos": quantos}
                extras.append(f'A planilha para continuar já está pronta: "{arquivo.name}", '
                              f"com {quantos} cliente{'s' if quantos > 1 else ''}.")
            except Exception as erro:
                tecnico += f" | continuacao: {erro}"
                extras.append("Não consegui montar a planilha de continuação. Use a mesma planilha: "
                              "quem já foi aberto fica de fora.")
        fim["o_que_fazer"] = " ".join([fim["o_que_fazer"], *extras])

        dados = {
            **self._comum(), **fim,
            "causa": causa,
            "pedidos": len(self.fila),
            "faltam": sum(1 for i in self.fila
                          if self.desfechos.get(i.contrato) in (None, "ERRO", "INTERROMPIDO")),
            "faltam_na_planilha": len(faltam),
            "nao_encontrados": [c for c, r in self.desfechos.items() if r == "NAO ENCONTRADO"],
            "repetidos": self.repetidos,
            "para_conferir": self.para_conferir,
            "continuacao": nova,
            "finalizar_a_mao": self.a_mao,
        }
        dados["relatorio"] = motivos.sem_dados_de_cliente(
            f"Robô das renovações v{config.VERSAO}, {dados['quando']}, "
            f"computador {os.environ.get('COMPUTERNAME', '?')}\n"
            f"Motivo: {codigo} (causa: {causa})\n"
            f"Contrato: {self.contrato or 'nenhum'}, posição {self.posicao} de {len(self.fila)}, "
            f"{dados['abertos']} abertos\n"
            f"Último passo: {ULTIMO_PASSO or 'nenhum'}\n"
            f"Técnico: {tecnico.strip(' |') or 'nada'}",
            self.nomes,
        )
        self.andar(rodando=False)
        gravar_json(FIM, dados)

        print("\n" + "=" * 70)
        print(fim["mensagem"])
        print(fim["o_que_fazer"])
        if fim["problema"] and tecnico:
            print(f"\n(detalhe técnico: {tecnico.strip(' |')})")
        print("=" * 70)
        if codigo == "cancelado":
            return 1
        return 1 if fim["problema"] else 0


# ---------------------------------------------------------------------------
# Principal
# ---------------------------------------------------------------------------

class _SaidaSegura:
    """
    Um print que nunca derruba o robo.

    Se a janela que mostrava a saida fechar, escrever levanta erro - e isso ja
    aconteceu entre abrir um cliente e anotar que ele foi aberto.
    """

    def __init__(self, saida) -> None:
        self._saida = saida

    def write(self, texto: str) -> int:
        try:
            return self._saida.write(texto)
        except (OSError, ValueError, AttributeError):
            return len(texto)

    def flush(self) -> None:
        try:
            self._saida.flush()
        except (OSError, ValueError, AttributeError):
            pass

    def __getattr__(self, nome):
        return getattr(self._saida, nome)


def proteger_saida() -> None:
    for nome in ("stdout", "stderr"):
        saida = getattr(sys, nome)
        if isinstance(saida, _SaidaSegura):
            continue
        if hasattr(saida, "reconfigure"):
            # Sem isto a saida vai na tabela do Windows, e um nome com letra
            # fora dela derrubava o lote no print.
            saida.reconfigure(encoding="utf-8", errors="replace")
        setattr(sys, nome, _SaidaSegura(saida))


def montar_fila(elegiveis: list[pl.Renovacao], situacoes: dict, rodada: Rodada) -> None:
    """Tira da lista quem o registro bloqueia e quem se repete na planilha."""
    ja_abertos = 0
    vistos: set[str] = set()
    for item in elegiveis:
        chave = registro.chave(item.contrato)
        if not chave:
            print(f"Linha {item.linha} pulada: o contrato não tem número.")
            continue
        # Daqui em diante o contrato e so digito: e o que se digita na busca e
        # o que se compara com a tela.
        item.contrato = chave
        if chave in vistos:
            rodada.repetidos += 1
            continue
        vistos.add(chave)
        estado = situacoes[chave].estado if chave in situacoes else ""
        if estado == registro.ABERTO:
            ja_abertos += 1
        elif estado:
            rodada.para_conferir.append(chave)
        else:
            rodada.todos.append(item)

    if ja_abertos:
        print(f"Retomando: {ja_abertos} já constam como abertos no registro.csv.")
    if rodada.para_conferir:
        print(f"De fora, porque pararam no meio em outra rodada: {', '.join(rodada.para_conferir)}.")
        print("Confira no i-Manager. A ordem de serviço pode já existir.")
    if rodada.repetidos:
        n = rodada.repetidos
        print(f"{n} linha{'s' if n > 1 else ''} com contrato repetido na planilha: cada contrato entra uma vez só.")


def preparar_ambiente() -> None:
    """Confere o i-Manager ANTES de tocar em qualquer cliente."""
    ui.exigir_sessao_unica()
    ui.dispensar_erro_nettalk()

    # Caixa de dialogo aberta trava a janela inteira e faz tudo falhar de
    # um jeito confuso (campo que nao aceita texto, botao que nao clica).
    # Se sobrou uma pergunta de cancelamento de uma rodada anterior, ela e
    # respondida; qualquer outra pergunta e assunto do operador.
    # Podem estar empilhadas: cada Cancelar de uma rodada anterior deixou
    # a sua. Responde ate esvaziar.
    for _ in range(10):
        pendentes = ui.dialogos_abertos()
        if not pendentes:
            break
        _, texto = pendentes[0]
        if "cancelar" not in ui.normalizar(texto).lower():
            break  # pergunta que nao e nossa: exigir_tela_livre reclama
        print(f"Respondendo caixa pendente: {texto[:70]}")
        if ui.responder_pergunta(resposta_sim=True, espera=2) is None:
            break
        time.sleep(0.4)
    ui.exigir_tela_livre()

    # Uma rodada que parou no meio deixa telas abertas, e elas atrapalham a
    # proxima. Fechamos so as que o proprio robo abre. O formulario de
    # historico vai no Cancelar: se sobrou aberto e porque nao chegou a ser
    # gravado, entao nao ha nada a perder.
    for nome, botao in (
        ("historico_form", config.HISTORICO["btn_cancelar"]),
        ("historico_lista", config.HISTORICO_LISTA["btn_fechar"]),
    ):
        for _ in range(3):
            abertas = ui.telas(nome)
            if not abertas:
                break
            print(f"Fechando uma tela de {nome} que ficou aberta.")
            try:
                ui.clicar(abertas[0], botao)
                time.sleep(1.0)
                # O Cancelar do formulario pergunta "tem certeza?" - Sim.
                ui.responder_pergunta(resposta_sim=True, espera=2)
                time.sleep(0.5)
            except ui.ErroDeTela:
                break

    ui.exigir_tela_livre()
    conferir_filtro(ui.tela("atendimento"))
    print("\nAmbiente conferido: uma sessao, filtro por Contrato.")


def ler_argumentos() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Abre as renovacoes no i-Manager.")
    parser.add_argument("planilha", help="caminho do .xlsx ou .csv")
    parser.add_argument("--valendo", action="store_true", help="grava de verdade (padrao e ensaio)")
    parser.add_argument("--limite", type=int, default=5, help="maximo de clientes (padrao 5)")
    parser.add_argument("--detalhado", action="store_true", help="narra cada passo dentro do sistema")
    parser.add_argument(
        "--sim",
        action="store_true",
        help="pula a confirmacao digitada (so para quando alguem ja autorizou a rodada)",
    )
    parser.add_argument(
        "--atendente",
        default=None,
        help="processa so as linhas deste responsavel (padrao: o de config.py)",
    )
    parser.add_argument(
        "--mes",
        default=None,
        help='mes da previsao de renovacao, ex.: "AGOSTO 2026". '
        "Necessario quando a planilha nao traz a data de fim do aditivo.",
    )
    return parser.parse_args()


def main() -> int:
    proteger_saida()
    args = ler_argumentos()

    global DETALHADO
    DETALHADO = args.detalhado
    if args.atendente:
        config.RESPONSAVEL = args.atendente.strip()
    if args.mes:
        config.MES_PREVISAO = args.mes.strip().upper()

    # Um robo por vez. Este sai sem tocar em fim.json, andamento.json nem
    # parar.txt: os tres sao da rodada que esta andando.
    if not registro.ocupar():
        aviso = motivos.montar("ja_rodando")
        print(aviso["mensagem"], aviso["o_que_fazer"])
        return 3

    # Enquanto a rodada viver, ninguem troca os arquivos do programa.
    if atualizador is not None:
        atualizador.marcar_em_uso()

    rodada = Rodada(valendo=args.valendo, planilha=args.planilha, atendente=config.RESPONSAVEL or "")
    try:
        FIM.unlink(missing_ok=True)  # o desfecho anterior nao pode passar por este
    except OSError:
        pass
    rodada.andar()

    try:
        return rodar(args, rodada)
    except (parada.ParadaDeEmergencia, KeyboardInterrupt):
        return rodada.encerrar("parada_agora")
    except ui.ErroDeTela as erro:
        return rodada.encerrar(motivos.descobrir(str(erro)), str(erro))
    except (registro.RegistroTravado, registro.RegistroIlegivel) as erro:
        return rodada.encerrar(motivos.descobrir(str(erro)), str(erro))
    except Exception as erro:
        return rodada.encerrar("erro_inesperado", f"{type(erro).__name__}: {erro}")


def rodar(args: argparse.Namespace, rodada: Rodada) -> int:
    # Uma parada pedida na rodada anterior nao pode valer para esta. As teclas
    # ligam ja aqui, antes de conferir a tela: daqui em diante sempre ha como
    # interromper.
    parada.limpar()
    teclas = parada.iniciar()

    try:
        renovacoes, _, _ = pl.carregar(args.planilha)
    except (OSError, ValueError) as erro:
        codigo = motivos.descobrir(str(erro))
        return rodada.encerrar(
            codigo if codigo.startswith("planilha") else "planilha_formato", str(erro))

    rodada.nomes = [i.nome for i in renovacoes]
    elegiveis, pulados = pl.filtrar(renovacoes)
    escritos = [i.responsavel.strip() for i in elegiveis if i.responsavel.strip()]
    if escritos:  # do jeito que ela escreve na planilha
        rodada.atendente = max(set(escritos), key=escritos.count)

    montar_fila(elegiveis, registro.situacoes(), rodada)
    rodada.fila = fila = rodada.todos[: max(0, args.limite)]

    modo = "VALENDO - vai gravar no sistema" if args.valendo else "ENSAIO - nao grava nada"
    print("=" * 70)
    print(f"MODO: {modo}")
    print(f"Na planilha: {len(renovacoes)} | elegiveis: {len(rodada.todos)} | "
          f"pulados pela planilha: {len(pulados)}")
    print(f"Vai processar agora: {len(fila)} (limite {args.limite})")
    if not config.CONFERIR_HISTORICO_EXISTENTE:
        print()
        print("AVISO: o robo NAO confere se o cliente ja tem historico de")
        print("renovacao, aceite, carta ou reajuste - as listas do Clarion nao")
        print("sao legiveis. Quem garante isso e a planilha que voce montou.")
    print("=" * 70)

    if not fila:
        return rodada.encerrar("nada_a_fazer")

    if args.valendo:
        registro.testar_escrita()
    preparar_ambiente()

    if args.valendo and not args.sim:
        print("\nIsso vai criar historico e ordem de servico de verdade, para")
        print(f"{len(fila)} cliente(s). Digite ABRIR para confirmar: ", end="", flush=True)
        try:
            resposta = input().strip()
        except EOFError:
            resposta = ""
        if resposta != "ABRIR":
            return rodada.encerrar("cancelado")
        print()
    elif args.valendo:
        print(f"\nConfirmacao dispensada (--sim). Abrindo {len(fila)} cliente(s) de verdade.\n")

    print("=" * 70)
    if teclas:
        print("PARA INTERROMPER, a qualquer momento (funciona sem clicar em nada):")
        if parada.TECLA_SUAVE in teclas:
            print(f"  {parada.TECLA_SUAVE}    para quando o cliente atual terminar   (1 bipe)")
        if parada.TECLA_EMERGENCIA in teclas:
            print(f"  {parada.TECLA_EMERGENCIA}    para AGORA, no meio do cliente         (3 bipes)")
    else:
        print("ATENCAO: o Windows nao aceitou as teclas de parada (outro programa")
        print("ja as usa). Para interromper, feche esta janela preta.")
    print("=" * 70 + "\n")

    nao_encontrados = 0
    for posicao, item in enumerate(fila, start=1):
        if pediram_para_parar():
            return rodada.encerrar("parada_pedida")

        rodada.posicao, rodada.contrato = posicao, item.contrato
        rodada.andar()

        etiqueta = f"[{posicao}/{len(fila)}] contrato {item.contrato} - {item.nome[:40]}"
        if DETALHADO:
            print(f"\n{etiqueta}", flush=True)
        else:
            print(f"{etiqueta} ... ", end="", flush=True)

        resultado, detalhe, parar = atender(item, args.valendo, rodada)

        prefixo = "   => " if DETALHADO else ""
        print(f"{prefixo}{resultado}" + (f" ({detalhe})" if detalhe else ""), flush=True)
        rodada.concluir_cliente(item, resultado)

        if parar:
            return rodada.encerrar(*parar)

        nao_encontrados = nao_encontrados + 1 if resultado == "NAO ENCONTRADO" else 0
        if nao_encontrados >= LIMITE_NAO_ENCONTRADOS:
            return rodada.encerrar("muitos_nao_encontrados", detalhe)

    sobrou = args.valendo and len(rodada.todos) > len(fila)
    return rodada.encerrar("limite_atingido" if sobrou else "concluido")


if __name__ == "__main__":
    sys.exit(main())
