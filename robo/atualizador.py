# -*- coding: utf-8 -*-
"""
Atualizacao automatica do robo, a partir do GitHub.

Roda ANTES de a janela abrir, chamado pelo abrir_janela.py. Pergunta ao
repositorio publico qual e a versao que vale; se for diferente da instalada,
baixa, confere, troca os arquivos e reabre o programa ja na versao nova.

As regras, em ordem de importancia:

  1. NUNCA impede o robo de abrir. Sem internet, GitHub fora do ar, arquivo
     corrompido: anota no _atualizacao/atualizacao.log e abre a versao que ja
     estava no computador.
  2. NUNCA troca arquivo com o robo em uso (janela aberta ou rodada andando).
  3. NUNCA toca no registro.csv, que e a memoria do que ja foi aberto.
  4. So troca depois de testar: a versao nova e montada inteira numa pasta a
     parte e tem de carregar ali. Se nao carregar, a instalacao fica como esta.
  5. Troca tudo ou nada: se a copia falhar no meio, os arquivos antigos voltam.

Vale a versao publicada, e nao "a maior": e assim que se volta atras. Se a
1.22 sair ruim, basta publicar a 1.21 de novo e todas as maquinas retornam.

Dois canais. As maquinas usam o "oficial". Quem tiver um arquivo canal.txt
escrito "teste" na pasta do programa recebe antes, para experimentar.

So biblioteca padrao: este arquivo roda quando nada mais foi conferido ainda.
"""

from __future__ import annotations

import ctypes
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path, PurePosixPath

PASTA = Path(__file__).resolve().parent
TRABALHO = PASTA / "_atualizacao"
ENDERECO = "https://raw.githubusercontent.com/Caio-Simoni/robo-renovacoes/"

ESPERA_CONSULTA = 4   # segundos; e o maximo que a abertura atrasa sem internet
ESPERA_ARQUIVO = 15
TAMANHO_MAXIMO = 5_000_000

NADA, ATUALIZADO, SAIR = "nada", "atualizado", "sair"

# O que nasce na maquina e e dela. O pacote nunca traz estes arquivos; se um dia
# trouxer por engano, a atualizacao inteira e recusada.
PROTEGIDOS = {
    "registro.csv", "canal.txt", "parar.txt", "erro.txt",
    "diagnostico-instalacao.txt",
}
EXTENSOES = {".py", ".pyw", ".bat", ".ps1", ".txt", ".md", ".png", ".ttf"}

# Tem de carregar na versao nova antes de ela valer.
TESTE_DE_CARGA = (
    "import sys; sys.path.insert(0, sys.argv[1]); "
    "import config, parada, planilha, ui, robo, resultado, interface, "
    "atualizador, abrir_janela"
)


class Recusada(Exception):
    """A versao publicada nao passou na conferencia."""


# ---------------------------------------------------------------------------
# Robo em uso?
# ---------------------------------------------------------------------------
# Um mutex do Windows, e nao um arquivo de trava: se o programa morrer, o
# Windows solta sozinho. Arquivo de trava orfao impediria atualizar para sempre.
_EM_USO = "PratanetRenovacoes.EmUso"
_ATUALIZANDO = "PratanetRenovacoes.Atualizando"
_guardados: list = []


def _kernel():
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateMutexW.restype = k.OpenMutexW.restype = ctypes.c_void_p
    k.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
    k.OpenMutexW.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_wchar_p]
    k.CloseHandle.argtypes = [ctypes.c_void_p]
    return k


def _segurar(nome: str) -> bool:
    """Segura o nome ate o processo acabar. False se outro ja o segurava."""
    ctypes.set_last_error(0)
    _guardados.append(_kernel().CreateMutexW(None, 0, nome))
    return ctypes.get_last_error() != 183  # ERROR_ALREADY_EXISTS


def marcar_em_uso() -> None:
    """Chamado pela janela e pelo robo: enquanto viverem, nada e trocado."""
    try:
        _segurar(_EM_USO)
    except Exception:
        pass


def em_uso() -> bool:
    k = _kernel()
    alca = k.OpenMutexW(0x00100000, 0, _EM_USO)  # SYNCHRONIZE
    if alca:
        k.CloseHandle(alca)
    return bool(alca)


# ---------------------------------------------------------------------------
# Apoio
# ---------------------------------------------------------------------------

def anotar(texto: str) -> None:
    try:
        TRABALHO.mkdir(exist_ok=True)
        arquivo = TRABALHO / "atualizacao.log"
        if arquivo.exists() and arquivo.stat().st_size > 200_000:
            arquivo.unlink()
        with arquivo.open("a", encoding="utf-8") as saida:
            saida.write(f"{dt.datetime.now():%d/%m/%Y %H:%M:%S}  {texto}\n")
    except Exception:
        pass


def versao_instalada() -> str:
    # Lida como texto: importar o config prenderia a versao velha na memoria.
    texto = (PASTA / "config.py").read_text(encoding="utf-8")
    achado = re.search(r'^VERSAO = "([^"]+)"', texto, re.M)
    return achado.group(1) if achado else "?"


def canal() -> str:
    try:
        escrito = (PASTA / "canal.txt").read_text(encoding="utf-8-sig").strip().lower()
    except OSError:
        return "oficial"
    return "teste" if escrito == "teste" else "oficial"


def _baixar(caminho: str, espera: int) -> bytes:
    pedido = urllib.request.Request(
        ENDERECO + urllib.parse.quote(caminho), headers={"User-Agent": "robo-renovacoes"}
    )
    with urllib.request.urlopen(pedido, timeout=espera) as resposta:
        dados = resposta.read(TAMANHO_MAXIMO + 1)
    if len(dados) > TAMANHO_MAXIMO:
        raise Recusada(f"{caminho}: arquivo grande demais")
    return dados


def _conferir_lista(ficha: dict) -> None:
    """A lista so pode trazer arquivo de programa, e so para dentro da pasta."""
    if not re.fullmatch(r"[0-9a-f]{40}", ficha["commit"]):
        raise Recusada("codigo da publicacao invalido")
    for nome in ficha["arquivos"]:
        caminho = PurePosixPath(nome)
        if (
            caminho.is_absolute()
            or ".." in caminho.parts
            or "\\" in nome
            or ":" in nome
            or caminho.name.lower() in PROTEGIDOS
            or caminho.suffix.lower() not in EXTENSOES
        ):
            raise Recusada(f"arquivo nao permitido no pacote: {nome}")
    for nome in ("config.py", "interface.py", "robo.py", "abrir_janela.py", "atualizador.py"):
        if nome not in ficha["arquivos"]:
            raise Recusada(f"pacote incompleto, falta {nome}")


def _montar(ficha: dict, destino: Path) -> list[str]:
    """Monta a versao nova inteira em `destino`. Devolve os nomes que mudaram."""

    def um(nome: str) -> str | None:
        esperado = ficha["arquivos"][nome]
        atual = PASTA / nome
        dados = atual.read_bytes() if atual.is_file() else None
        mudou = dados is None or hashlib.sha256(dados).hexdigest() != esperado
        if mudou:
            dados = _baixar(f"{ficha['commit']}/robo/{nome}", ESPERA_ARQUIVO)
            if hashlib.sha256(dados).hexdigest() != esperado:
                raise Recusada(f"{nome}: chegou diferente do publicado")
        alvo = destino / nome
        alvo.parent.mkdir(parents=True, exist_ok=True)
        alvo.write_bytes(dados)
        return nome if mudou else None

    with ThreadPoolExecutor(8) as varios:
        return [n for n in varios.map(um, ficha["arquivos"]) if n]


def _testar_carga(pasta: Path) -> None:
    fim = subprocess.run(
        [sys.executable, "-B", "-c", TESTE_DE_CARGA, str(pasta)],
        cwd=str(pasta), stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=60,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if fim.returncode:
        linhas = fim.stderr.decode("utf-8", "replace").strip().splitlines()
        raise Recusada(f"nao carrega nesta maquina: {linhas[-1] if linhas else 'sem detalhe'}")


def _trocar_um(origem: Path, alvo: Path) -> None:
    # O antivirus costuma segurar arquivo recem-criado por um instante.
    for tentativa in range(10):
        try:
            os.replace(origem, alvo)
            return
        except PermissionError:
            if tentativa == 9:
                raise
            time.sleep(0.2)


def _trocar(nova: Path, mudaram: list[str]) -> None:
    anterior = TRABALHO / "anterior"
    shutil.rmtree(anterior, ignore_errors=True)
    anterior.mkdir(parents=True)
    # O config.py vai por ultimo: e ele que diz a versao. Se faltar luz no meio,
    # a versao antiga continua escrita e a proxima abertura refaz tudo.
    mudaram = sorted(mudaram, key=lambda n: n == "config.py")
    for nome in mudaram:
        if (PASTA / nome).is_file():
            (anterior / nome).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(PASTA / nome, anterior / nome)
    if (PASTA / "registro.csv").is_file():
        shutil.copy2(PASTA / "registro.csv", TRABALHO / "registro-copia.csv")

    feitos: list[str] = []
    try:
        for nome in mudaram:
            (PASTA / nome).parent.mkdir(parents=True, exist_ok=True)
            _trocar_um(nova / nome, PASTA / nome)
            feitos.append(nome)
    except BaseException:
        for nome in feitos:
            if (anterior / nome).is_file():
                _trocar_um(anterior / nome, PASTA / nome)
            else:
                (PASTA / nome).unlink(missing_ok=True)
        raise


def _avisar_na_tela(versao: str):
    """Janelinha de espera. Se nao der para mostrar, atualiza sem ela."""
    try:
        import tkinter as tk

        janela = tk.Tk()
        janela.overrideredirect(True)
        janela.attributes("-topmost", True)
        janela.configure(bg="#4E161C")
        tk.Label(
            janela, text="Atualizando o robô das renovações", bg="#4E161C", fg="#FFFFFF",
            font=("Segoe UI", 14, "bold"),
        ).pack(padx=36, pady=(24, 4))
        tk.Label(
            janela, text=f"Versão {versao}. A janela abre sozinha em instantes.",
            bg="#4E161C", fg="#EADDDB", font=("Segoe UI", 10),
        ).pack(padx=36, pady=(0, 24))
        janela.update_idletasks()
        x = (janela.winfo_screenwidth() - janela.winfo_reqwidth()) // 2
        y = (janela.winfo_screenheight() - janela.winfo_reqheight()) // 2
        janela.geometry(f"+{x}+{y}")
        janela.update()
        return janela
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Entrada
# ---------------------------------------------------------------------------

def atualizar() -> str:
    """
    NADA: siga e abra a janela. ATUALIZADO: reabra o programa.
    SAIR: outra abertura ja esta atualizando, e e ela que vai abrir a janela.
    """
    aviso = None
    ficha: dict = {}
    recusadas = TRABALHO / "recusada.txt"
    try:
        # Pasta de desenvolvimento: ali o codigo e a fonte, nao a copia.
        if (PASTA.parent / ".git").exists():
            return NADA
        if em_uso():
            return NADA

        ficha = json.loads(_baixar(f"main/{canal()}.json", ESPERA_CONSULTA))
        instalada = versao_instalada()
        if ficha["versao"] == instalada:
            return NADA
        if recusadas.is_file() and recusadas.read_text(encoding="utf-8") == ficha["commit"]:
            return NADA

        if not _segurar(_ATUALIZANDO):
            return SAIR
        _conferir_lista(ficha)
        aviso = _avisar_na_tela(ficha["versao"])

        TRABALHO.mkdir(exist_ok=True)
        nova = TRABALHO / "nova"
        shutil.rmtree(nova, ignore_errors=True)
        mudaram = _montar(ficha, nova)
        _testar_carga(nova)
        if em_uso():  # abriram uma rodada enquanto baixava
            return NADA
        _trocar(nova, mudaram)
        shutil.rmtree(nova, ignore_errors=True)
        anotar(f"{instalada} -> {ficha['versao']} ({canal()}), {len(mudaram)} arquivo(s)")
        return ATUALIZADO
    except Recusada as motivo:
        anotar(f"versao {ficha.get('versao')} RECUSADA: {motivo}")
        try:
            TRABALHO.mkdir(exist_ok=True)
            recusadas.write_text(str(ficha.get("commit")), encoding="utf-8")
        except Exception:
            pass
        return NADA
    except urllib.error.URLError as erro:
        anotar(f"sem resposta do GitHub: {erro}")
        return NADA
    except Exception as erro:
        anotar(f"nao atualizei: {type(erro).__name__}: {erro}")
        return NADA
    finally:
        if aviso is not None:
            try:
                aviso.destroy()
            except Exception:
                pass


def reabrir() -> None:
    subprocess.Popen(
        [sys.executable, str(PASTA / "abrir_janela.py"), "--atualizado"], cwd=str(PASTA)
    )
