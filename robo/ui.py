# -*- coding: utf-8 -*-
"""
Camada de baixo nivel: conversa com as janelas do i-Manager.

Toda a conversa com a tela passa por aqui. O robo.py so descreve o processo;
quem sabe achar campo, digitar e clicar e este arquivo.

Principio: mirar sempre pelo control_id do Clarion, nunca por posicao de pixel.
"""

from __future__ import annotations

import time
import unicodedata
from pathlib import Path

from pywinauto import Desktop
from pywinauto.findwindows import find_elements

import config
import parada


class ErroDeTela(Exception):
    """
    A tela nao estava no estado esperado, no meio de uma operacao.

    Aborta o cliente E interrompe o lote: o i-Manager pode ter ficado num
    estado intermediario, e insistir so piora.
    """


class ClienteNaoConfere(ErroDeTela):
    """
    A busca nao trouxe o cliente pedido.

    E diferente de ErroDeTela porque acontece ANTES de qualquer escrita:
    nada foi alterado, entao da para pular este cliente e seguir o lote.
    Num lote de 250, um contrato problematico nao pode parar o resto.
    """


class SemTela(ErroDeTela):
    """
    Nao existe tela onde clicar: a sessao do Windows caiu ou o botao ficou
    fora da area visivel.

    Separada de ErroDeTela porque insistir nao resolve - quem tem de agir e o
    operador (reconectar, maximizar o acesso remoto). Os pontos do robo que
    repetem a tentativa deixam esta passar direto.
    """


def normalizar(texto) -> str:
    """Compara texto ignorando acento, maiuscula e espaco sobrando."""
    if texto is None:
        return ""
    sem_acento = unicodedata.normalize("NFKD", str(texto))
    sem_acento = "".join(c for c in sem_acento if not unicodedata.combining(c))
    return " ".join(sem_acento.upper().split())


# ---------------------------------------------------------------------------
# Janelas
# ---------------------------------------------------------------------------

def sessoes_abertas() -> int:
    """Quantas sessoes do i-Manager estao rodando (conta as janelas [Principal])."""
    total = 0
    for elemento in find_elements(backend=config.BACKEND, top_level_only=True, visible_only=True):
        if elemento.name and "[Principal]" in elemento.name:
            total += 1
    return total


def exigir_sessao_unica() -> None:
    """
    Aborta se houver mais de uma sessao aberta.

    Com duas sessoes existem janelas de titulo identico, e o robo poderia
    digitar na janela errada sem ninguem perceber.
    """
    quantidade = sessoes_abertas()
    if quantidade == 0:
        raise ErroDeTela("O i-Manager nao esta aberto.")
    if quantidade > 1:
        raise ErroDeTela(
            f"Ha {quantidade} sessoes do i-Manager abertas. Feche todas menos uma "
            "antes de rodar - o robo nao tem como saber em qual deve digitar."
        )


def mapa_de_campos(handle: int) -> dict[int, str]:
    """
    Devolve {control_id: texto} de todos os controles de uma janela.

    Feito direto pela API do Windows porque e instantaneo. A alternativa
    (child_window().exists() campo a campo) gasta um timeout por campo que
    nao existe, e com varias janelas abertas isso trava o robo.
    """
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    encontrados: dict[int, str] = {}

    # Precisa ser WM_GETTEXT, nao GetWindowTextW: entre processos diferentes o
    # GetWindowText devolve so o titulo em cache, e volta VAZIO para os
    # controles desenhados pelo Clarion (botoes, por exemplo). Com timeout,
    # para uma tela travada nao pendurar o robo.
    WM_GETTEXT, WM_GETTEXTLENGTH, SMTO_ABORTIFHUNG = 0x000D, 0x000E, 0x0002

    def texto_de(janela_filha) -> str:
        resposta = ctypes.c_ulong()
        if not user32.SendMessageTimeoutW(
            janela_filha, WM_GETTEXTLENGTH, 0, 0, SMTO_ABORTIFHUNG, 300,
            ctypes.byref(resposta)
        ):
            return ""
        tamanho = resposta.value + 1
        if tamanho <= 1:
            return ""
        buffer = ctypes.create_unicode_buffer(tamanho)
        if not user32.SendMessageTimeoutW(
            janela_filha, WM_GETTEXT, tamanho, ctypes.byref(buffer),
            SMTO_ABORTIFHUNG, 300, ctypes.byref(resposta)
        ):
            return ""
        return buffer.value

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visitar(filho, _lparam):
        try:
            control_id = user32.GetDlgCtrlID(filho)
            if control_id and control_id not in encontrados:
                encontrados[control_id] = texto_de(filho)
        except Exception:
            pass
        return True

    try:
        user32.EnumChildWindows(handle, visitar, 0)
    except Exception:
        pass
    return encontrados


def _bate_digital(jan, digital: dict[int, str]) -> bool:
    """A janela tem todos os campos da impressao digital, com o texto certo?"""
    try:
        campos = mapa_de_campos(jan.handle)
    except Exception:
        return False

    for control_id, texto_esperado in digital.items():
        if control_id not in campos:
            return False
        if normalizar(campos[control_id]) != normalizar(texto_esperado):
            return False
    return True


def tela(nome: str, espera: float | None = None, obrigatoria: bool = True):
    """
    Devolve uma das telas conhecidas do i-Manager, pelo apelido em config.JANELAS.

    Acha pela IMPRESSAO DIGITAL da tela - os control_id cujo texto so bate
    naquela tela. Nem o titulo nem a classe da janela servem: varias telas
    dividem o mesmo titulo, e o sufixo da classe muda a cada sessao.
    """
    limite = time.time() + (config.ESPERA_PADRAO if espera is None else espera)

    while True:
        candidatas = telas(nome)

        if len(candidatas) == 1:
            return candidatas[0]
        if len(candidatas) > 1:
            raise ErroDeTela(
                f"Achei {len(candidatas)} telas de {nome!r} abertas ao mesmo tempo. "
                "Feche as sobrando - o robo nao tem como adivinhar em qual digitar."
            )
        if time.time() >= limite:
            break
        time.sleep(0.3)

    if obrigatoria:
        raise ErroDeTela(f"A tela {nome!r} nao apareceu a tempo.")
    return None


def telas(nome: str) -> list:
    """Todas as janelas abertas que batem com a impressao digital de `nome`."""
    digital = config.JANELAS[nome]
    encontradas = []
    for elemento in find_elements(
        backend=config.BACKEND, top_level_only=True, visible_only=True
    ):
        jan = Desktop(backend=config.BACKEND).window(handle=elemento.handle)
        if _bate_digital(jan, digital):
            encontradas.append(jan)
    return encontradas


def janela(titulo: str, espera: float | None = None, obrigatoria: bool = True):
    """
    Devolve a janela cujo titulo contem `titulo`. Espera ate ela aparecer.

    obrigatoria=False devolve None em vez de levantar erro (util para telas
    que podem ou nao aparecer, como a Recorrencia de Historico).
    """
    limite = time.time() + (config.ESPERA_PADRAO if espera is None else espera)
    alvo = normalizar(titulo)

    while time.time() < limite:
        encontradas = [
            elemento
            for elemento in find_elements(
                backend=config.BACKEND, top_level_only=True, visible_only=True
            )
            if elemento.name and alvo in normalizar(elemento.name)
        ]
        if len(encontradas) == 1:
            return Desktop(backend=config.BACKEND).window(handle=encontradas[0].handle)
        if len(encontradas) > 1:
            raise ErroDeTela(
                f"Achei {len(encontradas)} janelas com o titulo {titulo!r}. "
                "O robo nao tem como escolher - feche as sobrando."
            )
        time.sleep(0.3)

    if obrigatoria:
        raise ErroDeTela(f"A janela {titulo!r} nao apareceu em {config.ESPERA_PADRAO}s.")
    return None


def dispensar_erro_nettalk(espera: float = 0.8) -> bool:
    """
    Da OK no "NetTalk Object Error", se ele estiver na tela.

    E um erro de rede do proprio i-Manager (porta TCP em uso). Conforme
    orientacao do Caio, so dar OK e seguir. Devolve se dispensou algum.
    """
    dispensou = False
    limite = time.time() + espera
    while time.time() < limite:
        caixa = janela(config.JANELA_NETTALK, espera=0.2, obrigatoria=False)
        if caixa is None:
            break
        try:
            caixa.child_window(title="OK").wrapper_object().click()
        except Exception:
            try:
                caixa.type_keys("{ENTER}")
            except Exception:
                break
        dispensou = True
        time.sleep(0.3)
    return dispensou


def fechar_se_aparecer(titulo: str, espera: float = 1.5) -> bool:
    """Fecha uma janela intrusa, se ela estiver aberta. Devolve se fechou."""
    intrusa = janela(titulo, espera=espera, obrigatoria=False)
    if intrusa is None:
        return False
    try:
        intrusa.close()
    except Exception:
        intrusa.type_keys("{ESC}")
    return True


# ---------------------------------------------------------------------------
# Campos
# ---------------------------------------------------------------------------

def _pid_da_janela(handle: int) -> int:
    """PID do processo dono de uma janela (0 se ela ja nao existe)."""
    import ctypes

    pid = ctypes.c_ulong()
    ctypes.windll.user32.GetWindowThreadProcessId(handle, ctypes.byref(pid))
    return pid.value


def _pid_da_janela_em_foco() -> int:
    """PID do dono da janela que esta em primeiro plano no Windows."""
    import ctypes

    return _pid_da_janela(ctypes.windll.user32.GetForegroundWindow())


def _programa_do_pid(pid: int) -> str:
    """Nome do executavel do processo, em minusculas. Vazio se nao der para saber."""
    import ctypes
    from ctypes import wintypes

    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    try:
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel.QueryFullProcessImageNameW.argtypes = [
            wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD),
        ]
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        alca = kernel.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not alca:
            return ""
        try:
            tamanho = wintypes.DWORD(1024)
            caminho = ctypes.create_unicode_buffer(tamanho.value)
            if not kernel.QueryFullProcessImageNameW(alca, 0, caminho, ctypes.byref(tamanho)):
                return ""
            return Path(caminho.value).name.lower()
        finally:
            kernel.CloseHandle(alca)
    except Exception:
        return ""


def alca_de(jan) -> int:
    """
    O numero da janela, para perguntar depois se ela ainda existe.

    Tem de ser guardado ANTES do clique: com a janela ja fechada, o pywinauto
    gasta o tempo de espera inteiro procurando e levanta erro.
    """
    try:
        return int(jan.handle or 0)
    except Exception:
        return 0


def fechou(alca: int) -> bool:
    """
    A janela deixou de existir? So diz sim com certeza.

    "Nao achei a tela" pode ser tela lenta; aqui e o Windows afirmando que
    aquela janela acabou.
    """
    import ctypes

    return bool(alca) and not ctypes.windll.user32.IsWindow(alca)


def garantir_foco(jan) -> None:
    """
    Traz a janela do i-Manager para a frente e CONFIRMA que ela esta em foco.

    Sem isso, digitacao por teclado vai parar em qualquer aplicativo que
    estiver na frente - ja aconteceu de as teclas irem para outra janela.
    Nenhuma tecla e enviada sem passar por aqui.

    Como TUDO que escreve na tela passa por aqui, e tambem o lugar certo para
    conferir o pedido de parada de emergencia: e o ultimo instante antes de o
    robo tomar o foco de volta do operador.
    """
    parada.conferir()
    exigir_sessao_conectada()
    try:
        jan.set_focus()
    except Exception:
        pass
    time.sleep(0.25)

    try:
        esperado = jan.wrapper_object().process_id()
    except Exception as erro:
        raise ErroDeTela(f"Nao consegui identificar a janela alvo: {erro}") from erro

    for _ in range(10):
        if _pid_da_janela_em_foco() == esperado:
            return
        time.sleep(0.2)
        try:
            jan.set_focus()
        except Exception:
            pass

    raise ErroDeTela(
        "Nao consegui trazer o i-Manager para a frente. Abortei antes de digitar, "
        "para as teclas nao irem parar em outro programa."
    )


def campo(jan, control_id: int):
    """Pega um controle pelo control_id do Clarion."""
    try:
        return jan.child_window(control_id=control_id).wrapper_object()
    except Exception as erro:
        raise ErroDeTela(f"Nao achei o campo de id {control_id}: {erro}") from erro


def ler(jan, control_id: int) -> str:
    """Le o texto de um campo."""
    try:
        return (campo(jan, control_id).window_text() or "").strip()
    except ErroDeTela:
        raise
    except Exception as erro:
        raise ErroDeTela(f"Nao consegui ler o campo {control_id}: {erro}") from erro


# Preenchido pelo robo na partida (ui.DESTRAVAR = tratar_dialogos).
#
# Caixa de dialogo aberta DESABILITA A JANELA INTEIRA do i-Manager: enquanto
# ela esta ali, campo nenhum aceita valor. Sem este gancho, escrever() gastava
# as tres tentativas batendo numa janela morta e o cliente caia com
# "escrevi 3x e ficou diferente" - um erro que descreve o sintoma e esconde a
# causa, e que ja custou tres rodadas.
#
# Vive aqui, e nao no robo, porque o instante em que a caixa nasce e
# imprevisivel: a advertencia de inadimplencia aparece DEPOIS que o campo
# Servico ja foi aceito, no meio da escrita do campo seguinte. Tentar
# adivinhar o momento certo de chamar o tratador e uma corrida que se perde
# de vez em quando; conferir na hora em que o campo recusa nao e.
DESTRAVAR = None


def _destravar_se_preciso() -> bool:
    """Responde caixa conhecida que esteja travando a janela. Diz se mexeu."""
    if DESTRAVAR is None:
        return False
    try:
        if not dialogos_abertos():
            return False
        return bool(DESTRAVAR())
    except Exception:
        return False


# So desta maquina: serve para descobrir onde o tempo vai embora.
ARQUIVO_TEMPOS = Path(__file__).parent / "tempos.csv"


def cronometrar(onde: str, inicio: float, detalhe: str = "") -> None:
    """Anota quanto durou um passo. So nomes fixos: nunca contrato nem nome."""
    try:
        with open(ARQUIVO_TEMPOS, "a", encoding="utf-8") as saida:
            saida.write(f"{onde};{detalhe};{time.time() - inicio:.2f}\n")
    except OSError:
        pass


def escrever(jan, control_id: int, texto: str) -> None:
    """
    Escreve num campo e confere se o valor entrou.

    Medido na pratica nesta tela:
      - set_edit_text FUNCIONA, mas o Clarion leva um instante para refletir o
        valor; conferir na hora da falso negativo. Por isso a espera.
      - type_keys com set_foreground=False NAO funciona: as teclas nao chegam.
      - clique + teclado global funciona, e por isso e o plano B.
    """
    from pywinauto import keyboard

    inicio = time.time()
    controle = campo(jan, control_id)

    # Tres rodadas: o Clarion as vezes ignora a escrita em silencio, e uma
    # tentativa unica ja fez o robo parar no meio de um cliente por causa de
    # um campo de data que simplesmente nao aceitou o valor da primeira vez.
    for tentativa in range(1, 4):
        try:
            controle.set_edit_text(texto)
            if _esperar_valor(controle, texto):
                cronometrar(f"campo {control_id}", inicio, f"mensagem, tentativa {tentativa}")
                return
        except Exception:
            pass

        # O campo recusou. Antes do plano B: ha caixa travando a janela?
        # Se houver e for conhecida, ela e respondida aqui e a proxima
        # tentativa encontra a tela viva de novo.
        _destravar_se_preciso()

        # Plano B: digitar pelo teclado - so depois de garantir que o
        # i-Manager esta mesmo em primeiro plano, senao as teclas vazam.
        try:
            garantir_foco(jan)
            clique_de_mouse(controle)
            time.sleep(0.2)
            garantir_foco(jan)  # o clique pode ter mudado o foco
            keyboard.send_keys("{HOME}+{END}")
            keyboard.send_keys(_escapar(texto), with_spaces=True, with_newlines=True)
        except ErroDeTela:
            raise
        except Exception:
            pass

        if _esperar_valor(controle, texto):
            cronometrar(f"campo {control_id}", inicio, f"teclado, tentativa {tentativa}")
            return
        time.sleep(0.4)

    atual = (controle.window_text() or "").strip()
    raise ErroDeTela(
        f"Escrevi no campo {control_id} 3x e ficou diferente. "
        f"Esperado {texto!r}, ficou {atual!r}."
    )


def _escapar(texto: str) -> str:
    """Protege os caracteres que o send_keys trataria como comando."""
    for caractere in "{}()+^%~[]":
        texto = texto.replace(caractere, "{" + caractere + "}")
    return texto


def _esperar_valor(controle, esperado: str, prazo: float = 2.0) -> bool:
    """Espera o campo refletir o valor. O Clarion nao atualiza na hora."""
    limite = time.time() + prazo
    while time.time() < limite:
        if _conferiu(controle, esperado):
            return True
        time.sleep(0.15)
    return _conferiu(controle, esperado)


def _conferiu(controle, esperado: str) -> bool:
    """
    O campo ficou com o valor que queriamos?

    O i-Manager reformata numero com ponto de milhar: digitamos 1234 e ele
    mostra 1.234. Por isso, quando os dois lados sao numericos, a comparacao
    e feita so pelos digitos.
    """
    try:
        atual = controle.window_text() or ""
    except Exception:
        return False

    if normalizar(atual) == normalizar(esperado):
        return True
    return _mesmo_numero(atual, esperado)


def _mesmo_numero(a: str, b: str) -> bool:
    """Compara dois valores numericos ignorando a formatacao de milhar."""
    def digitos(valor: str) -> str | None:
        limpo = valor.strip().replace(".", "").replace(" ", "")
        return limpo.lstrip("0") or "0" if limpo.isdigit() else None

    da, db = digitos(a), digitos(b)
    return da is not None and da == db


def digitar_e_buscar(jan, control_id: int, valor: str) -> None:
    """
    Digita no campo de busca de um jeito que o Clarion reconheca como busca.

    set_edit_text preenche o campo mas NAO dispara o evento do localizador -
    o valor aparece na tela e a lista nao filtra. Por isso aqui a digitacao e
    sempre por teclado de verdade, seguida de ENTER.
    """
    from pywinauto import keyboard

    controle = campo(jan, control_id)

    # NAO tentar esvaziar o campo antes: ele e numerico e recusa ficar vazio
    # (nem set_edit_text('') nem backspace dao conta - o Clarion repoe o
    # valor, com espacos de preenchimento na frente).
    #
    # O que funciona e SELECIONAR TUDO E SOBRESCREVER: {HOME} + Shift+End
    # marca o conteudo, e o que for digitado em seguida substitui. Sem isso o
    # contrato novo gruda no anterior (1234 + 5678 = 12.345.678).
    #
    # E tem de ser teclado de verdade: set_edit_text preenche o campo mas nao
    # dispara o localizador do Clarion, e a lista nunca filtra.
    # Como em quase tudo nesta tela, uma tentativa so nao basta: o Clarion
    # ignora a digitacao em silencio quando a janela acabou de mudar de
    # estado. Insistimos ate o campo mostrar o valor pedido.
    for tentativa in range(1, 4):
        garantir_foco(jan)
        clique_de_mouse(controle)
        time.sleep(0.3)
        garantir_foco(jan)
        keyboard.send_keys("{HOME}+{END}" + _escapar(valor) + "{ENTER}")
        time.sleep(1.0)

        if _esperar_valor(controle, valor):
            return
        time.sleep(0.5)

    # Nao e ErroDeTela: nada foi escrito no sistema, e a conferencia que vale
    # e a do contrato na tela de historico, feita logo adiante. Um contrato
    # que nao entra na busca vira um cliente pulado, nao um lote interrompido.
    atual = (controle.window_text() or "").strip()
    raise ClienteNaoConfere(
        f"o campo de busca nao aceitou {valor!r} em 3 tentativas (ficou {atual!r})"
    )


def habilitado(jan, control_id: int) -> bool:
    """O controle esta habilitado? Serve de sinal de estado da tela."""
    try:
        return bool(campo(jan, control_id).is_enabled())
    except Exception:
        return False


def selecionar_no_drop(jan, control_id: int, passos: int = 1) -> None:
    """
    Escolhe um item num ClaDrop puro (lista suspensa sem parte editavel).

    Medido em 2026-08-07, depois de varias tentativas frustradas:
      - foco + setas, sem abrir        -> nao faz nada
      - clicar e so dar ENTER          -> fecha o popup sem escolher
      - clicar, {DOWN} e {ENTER} em
        envios SEPARADOS               -> nao pega
      - clicar e mandar "{DOWN}{ENTER}"
        num unico envio                -> FUNCIONA

    A diferenca entre os dois ultimos e real e ja custou uma rodada do piloto:
    qualquer pausa entre as teclas faz o popup perder o estado. Por isso as
    teclas vao todas juntas, numa chamada so.

    O popup e outro ClaList e tambem nao e legivel, entao a escolha e as
    cegas: `passos` diz quantas linhas descer. Quem confere se deu certo e
    quem chamou - normalmente olhando algum controle que so habilita depois.
    """
    from pywinauto import keyboard

    controle = campo(jan, control_id)
    retangulo = controle.rectangle()

    def popup_aberto() -> bool:
        return any(
            elemento.class_name.startswith("ClaList")
            for elemento in find_elements(
                backend=config.BACKEND, top_level_only=True, visible_only=True
            )
        )

    # Abrir o popup de verdade antes de mandar tecla. Mandar as cegas falha em
    # silencio quando o clique nao abriu (por exemplo, vindo de outro campo
    # que estava com o foco).
    aberto = False
    for tentativa in range(3):
        garantir_foco(jan)
        clique_de_mouse(controle, coords=(retangulo.width() - 8, retangulo.height() // 2))
        limite = time.time() + 2.5
        while time.time() < limite:
            if popup_aberto():
                aberto = True
                break
            time.sleep(0.15)
        if aberto:
            break
        time.sleep(0.5)

    if not aberto:
        raise ErroDeTela(
            f"O dropdown do campo {control_id} nao abriu depois de 3 cliques."
        )

    # {HOME} ancora no topo da lista. Sem isso, "descer N linhas" conta a
    # partir de onde a selecao estava, que muda a cada tentativa - o robo
    # ficava girando em torno do mesmo item e nunca alcancava os outros.
    #
    # Todas as teclas num envio so: qualquer pausa faz o popup perder o estado.
    keyboard.send_keys("{HOME}" + "{DOWN}" * max(0, passos) + "{ENTER}")
    time.sleep(1.2)


def escolher_na_lista(jan, control_id: int, valor: str) -> None:
    """
    Preenche um campo com lista suspensa (ClaEdit + ClaDrop).

    No Clarion esses campos aceitam o texto digitado direto, entao tratamos
    igual a um campo comum - mas conferindo o resultado.
    """
    escrever(jan, control_id, valor)


# ---------------------------------------------------------------------------
# Mouse
# ---------------------------------------------------------------------------
# O clique de mouse de verdade (click_input) vai para uma POSICAO da tela, nao
# para o botao. Se o botao estiver fora da area visivel, o Windows prende o
# cursor na borda e o clique cai em outra coisa - sem erro nenhum.
#
# Foi o que parou o lote de 01/10/2026: rodando por Area de Trabalho Remota,
# a janela da conexao foi diminuida e a tela remota encolheu de 1470x923 para
# 980x606. O botao Historico, em y=772, ficou abaixo da borda. A busca (que e
# teclado) funcionou; o clique no Historico nao, e o erro saiu como "a tela
# 'historico_lista' nao apareceu a tempo" - que nao dizia nada da causa.
#
# Por isso todo clique de mouse passa por clique_de_mouse(): se o ponto estiver
# fora, a janela do i-Manager e arrastada para dentro; se nem assim couber, o
# robo para e diz o que fazer.

def _user32():
    """user32 proprio, para declarar tipos sem mexer no que o pywinauto usa."""
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
    user32.MonitorFromPoint.restype = wintypes.HMONITOR
    user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
    user32.MonitorFromWindow.restype = wintypes.HMONITOR
    user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.c_void_p]
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.SetWindowPos.argtypes = [
        wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
        ctypes.c_int, ctypes.c_int, wintypes.UINT,
    ]
    return user32


def _area_util(user32, monitor) -> tuple[int, int, int, int] | None:
    """Area util (sem a barra de tarefas) de um monitor: (esq, topo, dir, base)."""
    import ctypes
    from ctypes import wintypes

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                    ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]

    if not monitor:
        return None
    info = MONITORINFO()
    info.cbSize = ctypes.sizeof(MONITORINFO)
    if not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
        return None
    r = info.rcWork
    return r.left, r.top, r.right, r.bottom


def _ponto_na_tela(user32, x: int, y: int) -> bool:
    """O ponto cai dentro da area util de algum monitor?"""
    from ctypes import wintypes

    MONITOR_DEFAULTTONULL = 0
    area = _area_util(user32, user32.MonitorFromPoint(wintypes.POINT(x, y), MONITOR_DEFAULTTONULL))
    if area is None:
        return False
    esq, topo, dir_, base = area
    return esq <= x < dir_ and topo <= y < base


def deslocamento_para_caber(janela, alvo, area) -> tuple[int, int] | None:
    """
    Quanto mover a janela (dx, dy) para o `alvo` ficar dentro da `area`.

    Retangulos como (esq, topo, dir, base). Se a janela inteira cabe na area,
    ela entra inteira; se e maior que a area (tela remota pequena), basta o
    alvo entrar. Em ambos os casos, o menor movimento possivel. Devolve None
    quando nem o alvo sozinho cabe.
    """
    def eixo(j0, j1, a0, a1, z0, z1):
        if j1 - j0 <= z1 - z0:
            minimo, maximo = z0 - j0, z1 - j1
        else:
            minimo, maximo = z0 - a0, z1 - a1
        if minimo > maximo:
            return None
        return min(max(0, minimo), maximo)

    dx = eixo(janela[0], janela[2], alvo[0], alvo[2], area[0], area[2])
    dy = eixo(janela[1], janela[3], alvo[1], alvo[3], area[1], area[3])
    if dx is None or dy is None:
        return None
    return dx, dy


def sessao_desconectada() -> bool:
    """
    A sessao do Windows em que o robo roda esta desconectada?

    Acontece quando a Area de Trabalho Remota e fechada (ou cai) no meio da
    rodada. Sem sessao ativa nao existe tela: todo clique e toda tecla somem.
    Na duvida (consulta falhou), responde False e deixa o robo seguir.
    """
    import ctypes
    from ctypes import wintypes

    WTS_CURRENT_SESSION = 0xFFFFFFFF
    WTS_CONNECT_STATE = 8
    WTS_ACTIVE = 0

    try:
        wtsapi32 = ctypes.WinDLL("wtsapi32")
        buffer = ctypes.c_void_p()
        tamanho = wintypes.DWORD()
        if not wtsapi32.WTSQuerySessionInformationW(
            None, wintypes.DWORD(WTS_CURRENT_SESSION), WTS_CONNECT_STATE,
            ctypes.byref(buffer), ctypes.byref(tamanho)
        ):
            return False
        try:
            estado = ctypes.cast(buffer, ctypes.POINTER(ctypes.c_int)).contents.value
        finally:
            wtsapi32.WTSFreeMemory(buffer)
    except Exception:
        return False
    return estado != WTS_ACTIVE


def exigir_sessao_conectada() -> None:
    if sessao_desconectada():
        raise SemTela(
            "A sessao do Windows esta desconectada (a Area de Trabalho Remota "
            "foi fechada ou caiu). Sem sessao ativa nao existe tela para o robo "
            "clicar. Reconecte e rode de novo - e nao feche o acesso remoto com "
            "o robo rodando."
        )


def clique_de_mouse(controle, coords: tuple[int, int] | None = None) -> None:
    """
    click_input que confere antes se o ponto do clique esta na tela.

    `coords` e relativo ao canto do controle, como no click_input; sem ele,
    clica no centro. Se o ponto estiver fora da area visivel, arrasta a janela
    do i-Manager para dentro e confere de novo.
    """
    import ctypes
    from ctypes import wintypes

    exigir_sessao_conectada()
    user32 = _user32()

    def ponto() -> tuple[int, int]:
        r = controle.rectangle()
        if coords is None:
            return (r.left + r.right) // 2, (r.top + r.bottom) // 2
        return r.left + coords[0], r.top + coords[1]

    x, y = ponto()
    if not _ponto_na_tela(user32, x, y):
        GA_ROOT = 2
        MONITOR_DEFAULTTONEAREST = 2
        SWP_NOSIZE, SWP_NOZORDER, SWP_NOACTIVATE = 0x0001, 0x0004, 0x0010

        raiz = user32.GetAncestor(controle.handle, GA_ROOT) or controle.handle
        caixa = wintypes.RECT()
        user32.GetWindowRect(raiz, ctypes.byref(caixa))
        janela = (caixa.left, caixa.top, caixa.right, caixa.bottom)
        area = _area_util(user32, user32.MonitorFromWindow(raiz, MONITOR_DEFAULTTONEAREST))

        # O botao inteiro a vista, com folga; o ponto basta se o controle for
        # grande demais (uma lista, por exemplo).
        r = controle.rectangle()
        alvo = (r.left - 4, r.top - 4, r.right + 4, r.bottom + 4)
        movimento = None
        if area is not None:
            movimento = deslocamento_para_caber(janela, alvo, area)
            if movimento is None:
                movimento = deslocamento_para_caber(janela, (x - 4, y - 4, x + 5, y + 5), area)

        if movimento is not None:
            dx, dy = movimento
            user32.SetWindowPos(
                raiz, None, janela[0] + dx, janela[1] + dy, 0, 0,
                SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE,
            )
            time.sleep(0.4)
            x, y = ponto()

        if not _ponto_na_tela(user32, x, y):
            largura = (area[2] - area[0]) if area else 0
            altura = (area[3] - area[1]) if area else 0
            raise SemTela(
                f"O botao do i-Manager ficou fora da tela e nao consegui traze-lo "
                f"para dentro (area visivel de {largura}x{altura}). Se estiver na "
                "Area de Trabalho Remota, MAXIMIZE a janela da conexao e nao a "
                "diminua nem minimize enquanto o robo roda."
            )

    if coords is None:
        controle.click_input()
    else:
        controle.click_input(coords=coords)


def clicar(jan, control_id: int) -> None:
    """
    Clica num botao, com o mouse de verdade.

    Medido em 2026-08-07: o clique por mensagem (BM_CLICK, o `.click()` do
    pywinauto) **nao e confiavel** nos botoes do Clarion - as vezes funciona,
    as vezes o botao simplesmente ignora, sem erro nenhum. Foi a causa de
    fundo de varias falhas intermitentes (o Gravar que precisava de duas
    tentativas, o botao Historico que nao abria nada).

    Clique de mouse de verdade, com a janela em primeiro plano, funciona.
    O `.click()` fica so como ultimo recurso.
    """
    controle = campo(jan, control_id)
    try:
        garantir_foco(jan)
        clique_de_mouse(controle)
        return
    except ErroDeTela:
        raise
    except Exception:
        pass

    try:
        controle.click()
    except Exception as erro:
        raise ErroDeTela(f"Nao consegui clicar no botao {control_id}: {erro}") from erro


def linhas_da_lista(jan, control_id: int) -> list[str]:
    """
    NAO FUNCIONA - mantida so para deixar o motivo registrado.

    As listas do i-Manager sao ClaList_01000000H: controles desenhados pelo
    Clarion, que nao publicam o texto das linhas. Medido em 2026-08-06:
        texts()      -> ['']
        items()      -> nao existe
        backend uia  -> so devolve a barra de rolagem

    O perigo: uma versao anterior desta funcao devolvia lista vazia em silencio,
    e a regra de exclusao entendia "nenhum historico impeditivo" para TODO
    cliente. Levantar erro e melhor do que liberar geral por engano.
    """
    raise ErroDeTela(
        f"A lista {control_id} e um ClaList do Clarion e nao expoe o texto das "
        "linhas. Nao da para conferir por aqui."
    )


# Caixas de dialogo do Windows (#32770). Os ids sao os padrao: IDYES/IDNO.
CLASSE_DIALOGO = "#32770"
BOTAO_SIM, BOTAO_NAO, BOTAO_OK = 6, 7, 1
TEXTO_DIALOGO = 65535


def dialogos_abertos() -> list[tuple[object, str]]:
    """
    Lista as caixas de dialogo do i-Manager, com o texto de cada uma.

    SO as do i-Manager. A classe #32770 e a de qualquer caixa do Windows: sem
    olhar o dono, o robo respondia "Sim" para o Excel, para o antivirus e para
    o aviso da propria janela dele.

    O dono certo e o processo da janela "[Principal]". Se ela nao estiver na
    tela (o i-Manager abrindo, fechando ou travado), valem as caixas do
    tvcontrol.exe, que e quem sustenta as janelas dele: devolver nenhuma faria
    o exigir_tela_livre() dizer "tela livre" com um aviso aberto bem ali.
    """
    janelas = find_elements(backend=config.BACKEND, top_level_only=True, visible_only=True)
    suspeitas = [e for e in janelas if e.class_name == CLASSE_DIALOGO]
    if not suspeitas:
        return []  # o caso normal: nem chega a perguntar de quem e

    donos = {_pid_da_janela(e.handle) for e in janelas if e.name and "[Principal]" in e.name}
    donos.discard(0)

    caixas = []
    for elemento in suspeitas:
        pid = _pid_da_janela(elemento.handle)
        if donos:
            if pid not in donos:
                continue
        elif _programa_do_pid(pid) != config.PROCESSO:
            continue
        campos = mapa_de_campos(elemento.handle)
        texto = campos.get(TEXTO_DIALOGO, "") or (elemento.name or "")
        caixas.append((Desktop(backend=config.BACKEND).window(handle=elemento.handle), texto))
    return caixas


def responder_pergunta(resposta_sim: bool, espera: float = 5.0) -> str | None:
    """
    Responde Sim/Nao a caixa de dialogo do i-Manager.

    Usada no "deseja finalizar o historico?" (que tem de ser NAO) e no
    "tem certeza de que deseja cancelar?" da limpeza (que e SIM).

    Procura pela CLASSE da caixa (#32770) e clica pelo id padrao do botao -
    a versao anterior filtrava pelo titulo da janela e nao achava caixas como
    "Cancelando operação", deixando um modal aberto que travava a tela inteira.

    Devolve o texto da pergunta respondida, ou None se nao havia nenhuma.
    """
    alvo = BOTAO_SIM if resposta_sim else BOTAO_NAO
    limite = time.time() + espera

    while time.time() < limite:
        for caixa, texto in dialogos_abertos():
            if _id_do_botao(caixa, BOTAO_SIM) is None or _id_do_botao(caixa, BOTAO_NAO) is None:
                continue
            if _clicar_no_dialogo(caixa, alvo):
                return texto
        time.sleep(0.3)
    return None


# Rotulos aceitos para cada resposta. O botao e procurado PELO TEXTO, nao por
# id fixo: os ids mudam de caixa para caixa no i-Manager - a "Atenção" usa
# OK=1 e a "Histórico assumido!" usa OK=256. Mirar num id fixo faz o robo
# achar que respondeu quando nao respondeu nada.
ROTULOS_DO_DIALOGO = {
    BOTAO_SIM: ("SIM", "YES"),
    BOTAO_NAO: ("NAO", "NO"),
    BOTAO_OK: ("OK",),
}


def _id_do_botao(caixa, control_id: int) -> int | None:
    """Descobre o id real do botao de resposta, procurando pelo rotulo."""
    procurados = ROTULOS_DO_DIALOGO.get(control_id, ())
    for cid, texto in mapa_de_campos(caixa.handle).items():
        limpo = normalizar(texto).replace("&", "").strip()
        if limpo in procurados:
            return cid
    return control_id if control_id in mapa_de_campos(caixa.handle) else None


def _clicar_no_dialogo(caixa, control_id: int) -> bool:
    """
    Responde uma caixa de dialogo pelo TECLADO e confirma que ela fechou.

    Por que teclado e nao mouse: clicar com o mouse no OK nao fechava a caixa
    de verdade - ela reaparecia e o robo "respondia" a mesma pergunta oito
    vezes seguidas, achando que tinha resolvido. Com `set_focus` + acelerador
    fecha de primeira.

    A confirmacao e a caixa sumir; o handle pode mudar, entao comparamos pelo
    numero de caixas abertas.
    """
    import ctypes

    antes = len(dialogos_abertos())

    # WM_COMMAND direto na caixa: e o mesmo que o Windows envia quando o botao
    # e acionado, mas sem simular mouse nem teclado.
    #
    # Isso importa muito aqui: simular entrada VAZA. O "Histórico assumido!"
    # virou um laco infinito porque a tecla escapava para a janela de baixo,
    # onde o botao Assumir estava com o foco, e reacionava o assumir - que
    # abria a caixa de novo. Comando direto nao tem esse efeito colateral.
    WM_COMMAND = 0x0111
    alvo = _id_do_botao(caixa, control_id)
    if alvo is None:
        return False
    try:
        ctypes.windll.user32.PostMessageW(caixa.handle, WM_COMMAND, alvo, 0)
    except Exception:
        pass

    limite = time.time() + 2.5
    while time.time() < limite:
        if len(dialogos_abertos()) < antes:
            return True
        time.sleep(0.15)

    # Ultimo recurso: clique por mensagem no proprio botao.
    try:
        caixa.child_window(control_id=alvo).wrapper_object().click()
        time.sleep(0.6)
        return len(dialogos_abertos()) < antes
    except Exception:
        return False


def dar_ok(espera: float = 3.0) -> str | None:
    """
    Da OK numa caixa de aviso (so tem o botao OK) e devolve o texto dela.

    O i-Manager avisa coisas assim depois de acoes: por exemplo, ao assumir um
    historico que ja e seu, ele responde "O usuário logado no sistema já é o
    responsável pelo Histórico!". A caixa fica aberta e trava a janela inteira,
    entao precisa ser dispensada sempre.
    """
    limite = time.time() + espera
    while time.time() < limite:
        for caixa, texto in dialogos_abertos():
            if _id_do_botao(caixa, BOTAO_OK) is None:
                continue
            if _clicar_no_dialogo(caixa, BOTAO_OK):
                return texto
        time.sleep(0.2)
    return None


def exigir_tela_livre() -> None:
    """Aborta se houver caixa de dialogo aberta travando a janela."""
    caixas = dialogos_abertos()
    if caixas:
        textos = " | ".join(t[:90] for _, t in caixas)
        raise ErroDeTela(
            f"Ha caixa de dialogo aberta travando o i-Manager: {textos}. "
            "Responda na tela antes de rodar."
        )
