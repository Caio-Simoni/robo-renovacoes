# -*- coding: utf-8 -*-
"""
Parada do robo por TECLA GLOBAL.

Por que isto existe: enquanto o robo roda ele fica com o foco e mexe o mouse.
O botao "Parar" da janela vira enfeite - o clique chega no i-Manager, nao na
janela do robo. Quem esta vendo algo dar errado nao tem como interromper.

A saida e uma tecla que o WINDOWS entrega ao robo mesmo com ele fora de foco.
E isso que o RegisterHotKey faz: a combinacao e reservada no sistema, entao
nao importa qual janela esta na frente.

    Ctrl+Alt+P            para depois de TERMINAR o cliente atual.
                          Ninguem fica pela metade.  -> 1 bipe
    Ctrl+Alt+P de novo    escala para emergencia (mesmo efeito do X).
    Ctrl+Alt+X            aborta AGORA, no meio do cliente.  -> 3 bipes

Os bipes nao sao enfeite: a tela esta tomada pelo i-Manager, o operador nao
consegue ler o console para saber se a tecla pegou. O som e a unica resposta
que atravessa.

O pedido tambem chega pelo arquivo parar.txt - e assim que o botao da janela
avisa. Os dois caminhos caem no mesmo lugar; o arquivo com a palavra "agora"
dentro vale como emergencia.
"""

from __future__ import annotations

import ctypes
import threading
from ctypes import wintypes
from pathlib import Path

# O mesmo arquivo que a interface escreve quando alguem clica em "Parar".
ARQUIVO = Path(__file__).parent / "parar.txt"

NENHUM = 0
SUAVE = 1
EMERGENCIA = 2

TECLA_SUAVE = "Ctrl+Alt+P"
TECLA_EMERGENCIA = "Ctrl+Alt+X"


class ParadaDeEmergencia(BaseException):
    """
    Levantada no proximo passo do robo quando o operador pede parada imediata.

    Herda de BaseException, e nao de Exception, DE PROPOSITO: o ui.py esta
    cheio de `except Exception` (o Clarion falha de tudo quanto e jeito), e um
    pedido de parada que fosse engolido por um deles nao pararia nada. Mesmo
    motivo pelo qual o Ctrl+C do Python e um BaseException.
    """


_trava = threading.Lock()
_nivel = NENHUM

# ---------------------------------------------------------------------------
# Registro do pedido
# ---------------------------------------------------------------------------


def _bipar(notas: tuple[tuple[int, int], ...]) -> None:
    """Toca os bipes em outra linha de execucao, para nao atrasar o robo."""

    def tocar() -> None:
        for frequencia, duracao in notas:
            try:
                ctypes.windll.kernel32.Beep(frequencia, duracao)
            except Exception:
                return

    threading.Thread(target=tocar, daemon=True).start()


def _pedir(novo: int) -> None:
    """Sobe o nivel de parada. Nunca desce - so `limpar()` zera."""
    global _nivel
    with _trava:
        if novo <= _nivel:
            return
        _nivel = novo

    if novo == SUAVE:
        _bipar(((880, 130),))
        print(
            f"\n>>> PARADA PEDIDA ({TECLA_SUAVE}). Encerro quando este cliente terminar.\n"
            f">>> Se precisar abortar AGORA, no meio: {TECLA_SUAVE} de novo, "
            f"ou {TECLA_EMERGENCIA}.\n",
            flush=True,
        )
    else:
        _bipar(((1200, 90), (1200, 90), (1200, 90)))
        print(
            f"\n>>> PARADA DE EMERGENCIA ({TECLA_EMERGENCIA}). Solto o teclado e o "
            f"mouse no proximo passo.\n",
            flush=True,
        )


def _pedido_pela_tecla_suave() -> None:
    """Ctrl+Alt+P: primeira vez para no fim do cliente; a segunda, aborta."""
    with _trava:
        ja_pedido = _nivel >= SUAVE
    _pedir(EMERGENCIA if ja_pedido else SUAVE)


# ---------------------------------------------------------------------------
# Consulta - e o que o robo chama
# ---------------------------------------------------------------------------


def nivel() -> int:
    """Nivel de parada agora, juntando a tecla e o arquivo parar.txt."""
    with _trava:
        atual = _nivel

    if atual < EMERGENCIA and ARQUIVO.exists():
        try:
            conteudo = ARQUIVO.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            conteudo = ""
        atual = max(atual, EMERGENCIA if "agora" in conteudo.lower() else SUAVE)
    return atual


def pediu_parada() -> bool:
    """Verdadeiro se alguem pediu para parar, de qualquer jeito."""
    return nivel() >= SUAVE


def conferir() -> None:
    """
    Ponto de checagem no meio de um cliente.

    Chamada a cada passo do robo e antes de cada digitacao. So interrompe na
    emergencia - a parada suave espera o cliente terminar.
    """
    if nivel() >= EMERGENCIA:
        raise ParadaDeEmergencia(
            f"parada de emergencia pedida pelo operador ({TECLA_EMERGENCIA})"
        )


def inicio_do_processo() -> float:
    """Quando este programa comecou, no mesmo relogio da data dos arquivos."""
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.GetCurrentProcess.restype = wintypes.HANDLE
    k.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
    inicio, *outros = (wintypes.FILETIME() for _ in range(4))
    if not k.GetProcessTimes(k.GetCurrentProcess(), ctypes.byref(inicio), *map(ctypes.byref, outros)):
        return 0.0  # sem saber, nao apaga pedido nenhum
    return ((inicio.dwHighDateTime << 32) + inicio.dwLowDateTime) / 1e7 - 11644473600


def limpar() -> None:
    """
    Apaga o pedido que sobrou da rodada ANTERIOR, e so ele.

    O robo leva alguns segundos para carregar. Quem clicar em Parar nesse
    intervalo escreve o parar.txt depois de este processo nascer: esse pedido
    e desta rodada e tem de valer.
    """
    try:
        if ARQUIVO.stat().st_mtime < inicio_do_processo():
            ARQUIVO.unlink(missing_ok=True)
    except OSError:
        pass


# ---------------------------------------------------------------------------
# A tecla global
# ---------------------------------------------------------------------------

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_NOREPEAT = 0x4000  # segurar a tecla nao repete o pedido
WM_HOTKEY = 0x0312
VK_P = 0x50
VK_X = 0x58
ID_SUAVE = 0xB0A1
ID_EMERGENCIA = 0xB0A2

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_user32.RegisterHotKey.argtypes = (wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT)
_user32.RegisterHotKey.restype = wintypes.BOOL
_user32.GetMessageW.argtypes = (
    ctypes.POINTER(wintypes.MSG),
    wintypes.HWND,
    wintypes.UINT,
    wintypes.UINT,
)
_user32.GetMessageW.restype = ctypes.c_int

_pronto = threading.Event()
_registradas: list[str] = []


def _laco() -> None:
    """
    Reserva as teclas e fica ouvindo.

    O RegisterHotKey entrega o WM_HOTKEY na FILA DA LINHA DE EXECUCAO que
    registrou - por isso esta funcao precisa do seu proprio laco de mensagens,
    e por isso ela nao pode simplesmente dormir.
    """
    modificadores = MOD_CONTROL | MOD_ALT | MOD_NOREPEAT
    try:
        if _user32.RegisterHotKey(None, ID_SUAVE, modificadores, VK_P):
            _registradas.append(TECLA_SUAVE)
        if _user32.RegisterHotKey(None, ID_EMERGENCIA, modificadores, VK_X):
            _registradas.append(TECLA_EMERGENCIA)
    finally:
        # Avisa o iniciar() do resultado, tenha dado certo ou nao - senao ele
        # fica esperando o tempo todo do timeout por nada.
        _pronto.set()

    if not _registradas:
        return

    mensagem = wintypes.MSG()
    while True:
        resultado = _user32.GetMessageW(ctypes.byref(mensagem), None, 0, 0)
        if resultado in (0, -1):  # WM_QUIT ou erro
            break
        if mensagem.message != WM_HOTKEY:
            continue
        if mensagem.wParam == ID_SUAVE:
            _pedido_pela_tecla_suave()
        elif mensagem.wParam == ID_EMERGENCIA:
            _pedir(EMERGENCIA)


def iniciar() -> list[str]:
    """
    Liga as teclas de parada. Devolve as que o Windows aceitou.

    Lista vazia significa que outro programa ja tinha reservado as duas
    combinacoes - quem chama precisa avisar o operador, porque nesse caso o
    unico jeito de parar e o arquivo parar.txt ou fechar a janela preta.
    """
    if not _pronto.is_set():
        threading.Thread(target=_laco, daemon=True, name="parada").start()
        _pronto.wait(timeout=3)
    return list(_registradas)
