# -*- coding: utf-8 -*-
"""
A janela nova: paginas locais mostradas pelo Edge em modo aplicativo.

Por que Edge e nao Tkinter: a tela da Ana tem animacao, chat e arquivo
arrastado, e nada disso pede biblioteca nova. O Edge ja vem no Windows. Se ele
faltar, ou a pagina nao conectar, `main()` devolve NAO_ABRIU e quem chamou abre
a janela antiga (interface.py).

A planilha tem dado de cliente, entao o servidor:
  - so atende em 127.0.0.1, em porta sorteada, e so este usuario do Windows;
  - exige uma chave que nasce a cada abertura (codigo de uso unico na URL, que
    vira cookie que a pagina nao consegue ler);
  - confere Host e Origin, contra pagina de internet tentando falar com ele;
  - proibe a pagina de carregar ou mandar qualquer coisa para fora.

A rodada nao depende da janela: fechar o Edge com o robo trabalhando deixa este
processo vivo ate ele parar, e o aviso no canto da tela traz a janela de volta.
"""

from __future__ import annotations

import ctypes
import hmac
import http.cookies
import json
import os
import secrets
import socket
import socketserver
import subprocess
import threading
import time
import urllib.parse
import urllib.request
from ctypes import wintypes as w
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PASTA = Path(__file__).resolve().parent
WEB = PASTA / "web"
DADOS = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "PratanetRenovacoes"
TRAVA = "PratanetRenovacoes.Janela"

NAO_ABRIU = -1            # sem Edge, ou a pagina nao conectou: use a janela antiga
ESPERA_DA_PAGINA = 20     # segundos ate desistir do Edge
CARENCIA = 6              # segundos sem pagina ligada ate considerar fechada (recarregar leva 1)

LIMITE_ARQUIVO = 50 * 1024 * 1024
TIPOS = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
         ".js": "text/javascript; charset=utf-8", ".webp": "image/webp", ".png": "image/png",
         ".woff2": "font/woff2"}


# ---------------------------------------------------------------------------
# Pasta das planilhas
# ---------------------------------------------------------------------------

def pasta_das_planilhas() -> Path:
    """Documentos/Renovações, onde quer que o Windows guarde os Documentos."""
    try:
        import winreg

        chave = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, chave) as k:
            documentos = Path(os.path.expandvars(winreg.QueryValueEx(k, "Personal")[0]))
        if not documentos.is_dir():
            raise OSError
    except OSError:
        documentos = Path.home() / "Documents"
    return documentos / "Renovações"


def guardar_arquivo(pasta: Path, nome: str, dados: bytes) -> Path:
    """
    Grava o que a atendente mandou. Nunca sobrescreve: se ja houver outro com o
    mesmo nome e conteudo diferente, entra um numero.
    """
    pasta.mkdir(parents=True, exist_ok=True)
    base, extensao = os.path.splitext(nome)
    for numero in range(1, 1000):
        destino = pasta / (nome if numero == 1 else f"{base} ({numero}){extensao}")
        try:
            with open(destino, "xb") as saida:
                saida.write(dados)
            return destino
        except FileExistsError:
            try:
                if destino.read_bytes() == dados:
                    return destino
            except OSError:
                pass  # aberta em outro programa: tenta o proximo nome
    raise OSError("nomes esgotados")


def nome_limpo(nome: str) -> str:
    nome = Path(nome.replace("\\", "/")).name
    nome = "".join(c for c in nome if c.isprintable() and c not in '<>:"/\\|?*').strip(" .")
    base, extensao = os.path.splitext(nome)
    if base.split(".")[0].upper() in {"CON", "PRN", "AUX", "NUL", *(f"{p}{n}" for p in ("COM", "LPT") for n in range(1, 10))}:
        base = f"planilha {base}"
    return (base[:100] or "planilha") + extensao[:10]


# ---------------------------------------------------------------------------
# Servidor
# ---------------------------------------------------------------------------

class _Servidor(ThreadingHTTPServer):
    daemon_threads = True
    # No Windows, SO_REUSEADDR deixaria OUTRO programa ocupar a mesma porta.
    allow_reuse_address = False

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        # Pula o getfqdn() do HTTPServer, que pode esperar o DNS da rede.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

    def handle_error(self, request, client_address):
        pass  # debaixo do pythonw nao ha stderr


class Pagina:
    """O servidor local de um Motor (ana.py)."""

    def __init__(self, motor, planilhas: Path, reabrir=None):
        self.motor, self.planilhas = motor, planilhas
        self.reabrir = reabrir or (lambda: None)
        self.codigo = ""                          # vale uma vez, vai na URL
        self.sessao = secrets.token_urlsafe(32)   # vira cookie HttpOnly
        self.ligadas = 0
        self.ja_ligou = False
        self.ultima_vez = time.monotonic()
        self.arquivos = {f"/{p.relative_to(WEB).as_posix()}": p for p in WEB.rglob("*")
                         if p.is_file() and p.suffix in TIPOS}
        self.servidor = _Servidor(("127.0.0.1", 0), self._tratador())
        self.porta = self.servidor.server_port
        self.origem = f"http://127.0.0.1:{self.porta}"
        threading.Thread(target=self.servidor.serve_forever, daemon=True, name="servidor").start()

    def nova_url(self) -> str:
        self.codigo = secrets.token_urlsafe(32)
        return f"{self.origem}/entrar?c={self.codigo}"

    def _tratador(pagina):
        class T(BaseHTTPRequestHandler):
            server_version, sys_version = "Robo", ""
            timeout = 30

            def log_message(self, *a):
                pass  # pythonw: sys.stderr e None, e o padrao estouraria aqui

            def _enviar(self, codigo, corpo=b"", tipo="text/plain; charset=utf-8", extra=()):
                self.send_response(codigo)
                self.send_header("Content-Type", tipo)
                self.send_header("Content-Length", str(len(corpo)))
                self._protecao()
                for k, v in extra:
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(corpo)

            def _json(self, dados, codigo=200):
                self._enviar(codigo, json.dumps(dados, ensure_ascii=False).encode(), "application/json")

            def _protecao(self):
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("Cross-Origin-Resource-Policy", "same-origin")
                self.send_header("Content-Security-Policy",
                                 "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                                 "img-src 'self' data:; font-src 'self'; connect-src 'self'; form-action 'none'; "
                                 "base-uri 'none'; frame-ancestors 'none'")

            def _permitido(self, escrita: bool) -> bool:
                # Host exato: derruba site que aponta o proprio nome para 127.0.0.1.
                if self.headers.get("Host") != f"127.0.0.1:{pagina.porta}":
                    return False
                origem = self.headers.get("Origin")
                if origem is not None and origem != pagina.origem:
                    return False
                return not escrita or (origem == pagina.origem and self.headers.get("X-Robo") == "1")

            def _tem_sessao(self) -> bool:
                try:
                    c = http.cookies.SimpleCookie(self.headers.get("Cookie", ""))
                except http.cookies.CookieError:
                    return False
                valor = c["robo"].value if "robo" in c else ""
                return hmac.compare_digest(valor.encode(), pagina.sessao.encode())

            def do_GET(self):
                partes = urllib.parse.urlsplit(self.path)
                if not self._permitido(False):
                    return self._enviar(403)
                if partes.path == "/entrar":
                    dado = urllib.parse.parse_qs(partes.query).get("c", [""])[0]
                    if not pagina.codigo or not hmac.compare_digest(dado.encode(), pagina.codigo.encode()):
                        return self._enviar(403)
                    pagina.codigo = ""  # queimou
                    pagina.motor.janela_aberta()  # uma vez por janela: recarregar a pagina nao passa aqui
                    return self._enviar(303, extra=(("Location", "/"), (
                        "Set-Cookie", f"robo={pagina.sessao}; HttpOnly; SameSite=Strict; Path=/")))
                if not self._tem_sessao():
                    return self._enviar(403)
                if partes.path == "/eventos":
                    return self._eventos()
                arquivo = pagina.arquivos.get("/index.html" if partes.path == "/" else partes.path)
                if arquivo is None:
                    return self._enviar(404)
                self._enviar(200, arquivo.read_bytes(), TIPOS[arquivo.suffix])

            def _eventos(self):
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self._protecao()
                self.end_headers()
                novidade, visto = pagina.motor.novidade, -1
                with novidade:
                    pagina.ligadas += 1
                    pagina.ja_ligou = True
                try:
                    self.wfile.write(b"retry: 800\n\n")
                    while True:
                        with novidade:
                            if pagina.motor.numero == visto:
                                novidade.wait(2)
                            foto = pagina.motor.foto() if pagina.motor.numero != visto else None
                        if foto is None:
                            bloco = ": vivo\n\n"
                        else:
                            visto = foto["n"]
                            bloco = f"data: {json.dumps(foto, ensure_ascii=False)}\n\n"
                        self.wfile.write(bloco.encode())
                        self.wfile.flush()
                except OSError:
                    pass
                finally:
                    with novidade:
                        pagina.ligadas -= 1
                        pagina.ultima_vez = time.monotonic()

            def do_POST(self):
                if not self._permitido(True) or not self._tem_sessao():
                    self.close_connection = True
                    return self._enviar(403)
                try:
                    tamanho = int(self.headers.get("Content-Length", "-1"))
                except ValueError:
                    tamanho = -1
                if self.path == "/arquivo":
                    return self._arquivo(tamanho)
                if not 0 <= tamanho <= 20_000 or self.path not in ("/agir", "/reabrir"):
                    self.close_connection = True
                    return self._enviar(404)
                corpo = self.rfile.read(tamanho)
                if self.path == "/reabrir":
                    pagina.reabrir()
                    return self._json({})
                try:
                    pedido = json.loads(corpo)
                    self._json(pagina.motor.agir(str(pedido["acao"]), pedido.get("valor")))
                except (ValueError, KeyError, TypeError):
                    self._json({"erro": "pedido invalido"}, 400)

            def _arquivo(self, tamanho):
                if not 0 < tamanho <= LIMITE_ARQUIVO:
                    self.close_connection = True
                    return self._json({"erro": "Esse arquivo está vazio ou é grande demais para uma planilha."}, 413)
                dados = b""
                while len(dados) < tamanho:
                    pedaco = self.rfile.read(min(1 << 20, tamanho - len(dados)))
                    if not pedaco:
                        return self._json({"erro": "O arquivo chegou pela metade. Tenta de novo."}, 400)
                    dados += pedaco
                nome = nome_limpo(urllib.parse.unquote(self.headers.get("X-Nome", "")))
                try:
                    destino = guardar_arquivo(pagina.planilhas, nome, dados)
                except OSError:
                    return self._json({"erro": "Não consegui guardar a planilha na pasta Documentos."}, 500)
                pagina.motor.receber(destino)
                self._json({})
        return T


# ---------------------------------------------------------------------------
# Edge
# ---------------------------------------------------------------------------

def achar_edge() -> Path | None:
    """Pelo registro do Windows e depois pelas pastas padrao. Nunca pelo PATH."""
    import winreg

    candidatos: list[str] = []
    chave = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe"
    for raiz in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        for visao in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            try:
                with winreg.OpenKey(raiz, chave, 0, winreg.KEY_READ | visao) as k:
                    candidatos.append(winreg.QueryValueEx(k, "")[0])
            except OSError:
                pass
    for variavel in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        if os.environ.get(variavel):
            candidatos.append(os.path.join(os.environ[variavel], r"Microsoft\Edge\Application\msedge.exe"))
    for c in candidatos:
        p = Path(os.path.expandvars(c.strip().strip('"')))
        if p.is_absolute() and p.name.lower() == "msedge.exe" and p.is_file():
            return p
    return None


def comando_edge(edge: Path, url: str, perfil: Path) -> list[str]:
    return [
        str(edge), f"--app={url}", f"--user-data-dir={perfil}",
        "--no-first-run", "--no-default-browser-check", "--disable-extensions", "--disable-sync",
        "--disable-background-mode", "--hide-crash-restore-bubble",
        # A janela passa a rodada atras do i-Manager. Sem isto o Edge a trata
        # como escondida e atrasa tudo; e sem o msImplicitSignin o perfil novo
        # entrava sozinho na conta Microsoft da pessoa.
        "--disable-features=CalculateNativeWinOcclusion,msEdgeSidebarV2,msImplicitSignin",
        "--disable-backgrounding-occluded-windows", "--disable-background-timer-throttling",
        "--disable-renderer-backgrounding", "--window-size=1240,820",
    ]


def _user32():
    u = ctypes.WinDLL("user32")
    u.FindWindowExW.restype = w.HWND
    u.FindWindowExW.argtypes = [w.HWND, w.HWND, w.LPCWSTR, w.LPCWSTR]
    u.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
    for nome in ("IsWindowVisible", "IsIconic", "SetForegroundWindow"):
        getattr(u, nome).argtypes = [w.HWND]
    u.ShowWindow.argtypes = [w.HWND, ctypes.c_int]
    return u


def trazer_para_frente(pid_do_edge: int) -> bool:
    """So funciona vindo de um clique da pessoa; o Windows nega o resto."""
    u, h = _user32(), None
    while h := u.FindWindowExW(None, h, "Chrome_WidgetWin_1", None):
        pid = w.DWORD()
        u.GetWindowThreadProcessId(h, ctypes.byref(pid))
        if pid.value == pid_do_edge and u.IsWindowVisible(h):
            if u.IsIconic(h):
                u.ShowWindow(h, 9)
            u.SetForegroundWindow(h)
            return True
    return False


class Programa:
    """Uma janela so; a rodada sobrevive a janela; nada fica orfao."""

    def __init__(self, motor, edge: Path, dados: Path = DADOS, planilhas: Path | None = None, extras=()):
        self.edge, self.dados, self.extras = edge, dados, list(extras)
        self.recado = dados / "janela.json"
        self.navegador: subprocess.Popen | None = None
        self.motor = motor
        self.pagina = Pagina(motor, planilhas or pasta_das_planilhas(), self.abrir_janela)

    def abrir_janela(self) -> None:
        self.dados.mkdir(parents=True, exist_ok=True)
        self.navegador = subprocess.Popen(
            comando_edge(self.edge, self.pagina.nova_url(), self.dados / "edge") + self.extras,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.pagina.ultima_vez = time.monotonic()
        # Em %LOCALAPPDATA%, que so o proprio usuario le.
        self.recado.write_text(json.dumps({"porta": self.pagina.porta, "edge": self.navegador.pid,
                                           "chave": self.pagina.sessao}), encoding="utf-8")

    def mostrar(self) -> None:
        """Do clique no aviso: traz a janela, ou abre outra se foi fechada."""
        if self.pagina.ligadas and self.navegador and trazer_para_frente(self.navegador.pid):
            return
        self.abrir_janela()

    def aberta(self) -> bool:
        parada = time.monotonic() - self.pagina.ultima_vez
        if self.pagina.ligadas:
            return True
        if self.navegador.poll() is None:  # Edge abrindo, ou pagina recarregando
            return parada < ESPERA_DA_PAGINA
        return parada < CARENCIA

    def viver(self, avisos=None) -> int:
        """Fica aqui ate nao haver janela, rodada nem aviso na tela."""
        avisos = avisos if avisos is not None else (lambda: False)
        self.abrir_janela()
        while self.motor.rodando or self.aberta() or avisos():
            time.sleep(0.3)
        self.encerrar()
        return 0 if self.pagina.ja_ligou else NAO_ABRIU

    def encerrar(self) -> None:
        if self.navegador and self.navegador.poll() is None:  # o do NOSSO perfil, nunca o da pessoa
            self.navegador.terminate()
        self.recado.unlink(missing_ok=True)
        self.pagina.servidor.shutdown()


# ---------------------------------------------------------------------------
# Entrada
# ---------------------------------------------------------------------------

_trava = None


def _primeira() -> bool:
    global _trava
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateMutexW.restype, k.CreateMutexW.argtypes = w.HANDLE, [w.LPVOID, w.BOOL, w.LPCWSTR]
    ctypes.set_last_error(0)
    _trava = k.CreateMutexW(None, False, TRAVA)  # o Windows solta se o processo morrer
    return ctypes.get_last_error() != 183


def chamar_a_primeira(dados: Path = DADOS) -> bool:
    """Segunda abertura: traz a janela que ja existe em vez de abrir outra."""
    for _ in range(20):  # a primeira pode estar nascendo
        try:
            d = json.loads((dados / "janela.json").read_text(encoding="utf-8"))
            if trazer_para_frente(d["edge"]):
                return True
            origem = f"http://127.0.0.1:{d['porta']}"
            pedido = urllib.request.Request(f"{origem}/reabrir", data=b"{}", headers={
                "Origin": origem, "X-Robo": "1", "Cookie": f"robo={d['chave']}"})
            # Sem proxy: proxy de empresa nao pode receber endereco daqui.
            urllib.request.build_opener(urllib.request.ProxyHandler({})).open(pedido, timeout=5).read()
            return True
        except (OSError, ValueError, KeyError):
            time.sleep(0.5)
    return False


def main() -> int:
    edge = achar_edge()
    if edge is None or not (WEB / "index.html").is_file():
        return NAO_ABRIU
    if not _primeira():
        return 0 if chamar_a_primeira() else NAO_ABRIU

    import ana
    import avisar

    programa: Programa | None = None
    linhas: list[threading.Thread] = []

    def ao_parar(titulo: str, texto: str) -> None:
        linhas.append(avisar.avisar(titulo, texto, ao_clicar=programa.mostrar))

    motor = ana.Motor(ao_parar=ao_parar, ao_ligar=avisar.fechar_todos)
    programa = Programa(motor, edge)
    motor.retomar()
    return programa.viver(lambda: any(l.is_alive() for l in linhas))
