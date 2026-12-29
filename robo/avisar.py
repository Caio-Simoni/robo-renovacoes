# -*- coding: utf-8 -*-
"""
Aviso no canto da tela, sem biblioteca nova (ctypes + Pillow).

    from avisar import avisar
    avisar("O robô parou", "A tela Histórico não abriu.", ao_clicar=trazer_a_janela)

E uma janela NOSSA, e nao uma notificacao do Windows. Motivo, medido em
29/12/2026: com as notificacoes desligadas, Shell_NotifyIcon devolve sucesso e
ate avisa "mostrei", sem mostrar nada. Este cartao aparece sempre, nunca toma o
foco de quem esta digitando, e o clique chama quem pediu o aviso.

SO com o robo parado: durante a rodada ele poderia cobrir um botao do i-Manager.
"""
from __future__ import annotations
import ctypes, threading, time
from ctypes import wintypes as w
from pathlib import Path

FONTES = Path(__file__).resolve().parent / "fontes"
_LRESULT = ctypes.c_ssize_t
_NA_TELA: set[int] = set()
_WNDPROC = ctypes.WINFUNCTYPE(_LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)


class _CLASSE(ctypes.Structure):
    _fields_ = [("estilo", w.UINT), ("proc", _WNDPROC), ("a", ctypes.c_int), ("b", ctypes.c_int),
                ("inst", w.HINSTANCE), ("icone", w.HICON), ("cursor", w.HANDLE), ("fundo", w.HBRUSH),
                ("menu", w.LPCWSTR), ("nome", w.LPCWSTR)]


class _BMI(ctypes.Structure):
    _fields_ = [("tam", w.DWORD), ("larg", w.LONG), ("alt", w.LONG), ("planos", w.WORD), ("bits", w.WORD),
                ("comp", w.DWORD), ("img", w.DWORD), ("x", w.LONG), ("y", w.LONG), ("us", w.DWORD), ("imp", w.DWORD)]


def _api():
    u, g = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("gdi32", use_last_error=True)
    P = ctypes.POINTER
    for dll, nome, volta, pede in (
        (u, "DefWindowProcW", _LRESULT, [w.HWND, w.UINT, w.WPARAM, w.LPARAM]),
        (u, "RegisterClassW", w.ATOM, [P(_CLASSE)]),
        (u, "CreateWindowExW", w.HWND, [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD] + [ctypes.c_int] * 4
            + [w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID]),
        (u, "UpdateLayeredWindow", w.BOOL, [w.HWND, w.HDC, P(w.POINT), P(w.SIZE), w.HDC, P(w.POINT),
            w.COLORREF, P(w.DWORD), w.DWORD]),
        (u, "ShowWindow", w.BOOL, [w.HWND, ctypes.c_int]), (u, "DestroyWindow", w.BOOL, [w.HWND]),
        (u, "IsWindow", w.BOOL, [w.HWND]), (u, "IsIconic", w.BOOL, [w.HWND]),
        (u, "SetForegroundWindow", w.BOOL, [w.HWND]),
        (u, "SetTimer", ctypes.c_size_t, [w.HWND, ctypes.c_size_t, w.UINT, w.LPVOID]),
        (u, "GetDC", w.HDC, [w.HWND]), (u, "ReleaseDC", ctypes.c_int, [w.HWND, w.HDC]),
        (u, "LoadCursorW", w.HANDLE, [w.HINSTANCE, w.LPVOID]),
        (u, "GetMessageW", ctypes.c_int, [P(w.MSG), w.HWND, w.UINT, w.UINT]),
        (g, "CreateCompatibleDC", w.HDC, [w.HDC]), (g, "DeleteDC", w.BOOL, [w.HDC]),
        (g, "SelectObject", w.HGDIOBJ, [w.HDC, w.HGDIOBJ]), (g, "DeleteObject", w.BOOL, [w.HGDIOBJ]),
        (g, "CreateDIBSection", w.HBITMAP, [w.HDC, P(_BMI), w.UINT, P(ctypes.c_void_p), w.HANDLE, w.DWORD]),
    ):
        f = getattr(dll, nome)
        f.restype, f.argtypes = volta, pede
    return u, g


def desenhar(titulo: str, texto: str, rodape: str, e: float):
    """Cartao com sombra e canto redondo. Devolve (imagem RGBA, margem, retangulo do X)."""
    from PIL import Image, ImageDraw, ImageFilter, ImageFont

    def fonte(peso, reserva, tam):
        try:
            f = ImageFont.truetype(str(FONTES / "Montserrat.ttf"), round(tam * e))
            f.set_variation_by_axes([peso])
            return f
        except Exception:
            pass
        try:
            return ImageFont.truetype(reserva, round(tam * e))
        except OSError:
            return ImageFont.load_default(round(tam * e))

    negrito = fonte(700, "segoeuib.ttf", 15)
    normal = fonte(500, "segoeui.ttf", 13)
    miudo = fonte(500, "segoeui.ttf", 11)
    p = lambda n: round(n * e)
    larg, margem, dentro = p(380), p(18), p(22)

    def quebrar(frase, f, limite, maximo):
        linhas = []
        for bloco in frase.splitlines() or [""]:
            atual = ""
            for palavra in bloco.split():
                teste = f"{atual} {palavra}".strip()
                if atual and f.getlength(teste) > limite:
                    linhas.append(atual)
                    atual = palavra
                else:
                    atual = teste
            linhas.append(atual)
        if len(linhas) > maximo:
            linhas = linhas[:maximo - 1] + [linhas[maximo - 1].rstrip(" .,") + "..."]
        return linhas

    lt = quebrar(titulo, negrito, larg - dentro - p(44), 2)
    lx = quebrar(texto, normal, larg - dentro * 2, 5)
    alt = p(16) + p(20) * len(lt) + p(4) + p(18) * len(lx) + p(10) + p(14) + p(14)
    total = (larg + margem * 2, alt + margem * 2)
    caixa = (margem, margem, margem + larg - 1, margem + alt - 1)

    img = Image.new("RGBA", total, (0, 0, 0, 0))
    ImageDraw.Draw(img).rounded_rectangle((caixa[0], caixa[1] + p(4), caixa[2], caixa[3] + p(4)), p(14), fill=(60, 0, 6, 90))
    img = img.filter(ImageFilter.GaussianBlur(p(7)))
    grande = Image.new("L", (total[0] * 4, total[1] * 4), 0)
    ImageDraw.Draw(grande).rounded_rectangle([v * 4 for v in caixa], p(14) * 4, fill=255)
    mascara = grande.resize(total, Image.LANCZOS)
    corpo = Image.new("RGBA", total, (255, 255, 255, 255))
    d = ImageDraw.Draw(corpo)
    d.rectangle((margem, margem, margem + p(6), margem + alt), fill=(224, 18, 32, 255))
    x, y = margem + dentro, margem + p(16)
    for linha in lt:
        d.text((x, y), linha, font=negrito, fill=(179, 15, 26, 255)); y += p(20)
    y += p(4)
    for linha in lx:
        d.text((x, y), linha, font=normal, fill=(43, 43, 46, 255)); y += p(18)
    d.text((x, y + p(10)), rodape, font=miudo, fill=(125, 125, 132, 255))
    cx, cy, r = margem + larg - p(22), margem + p(22), p(5)
    for a, b in ((-1, 1), (1, 1)):
        d.line((cx - r * a, cy - r * b, cx + r * a, cy + r * b), fill=(125, 125, 132, 255), width=max(1, p(1.6)))
    img.paste(corpo, (0, 0), mascara)
    return img, margem, (cx - p(16), cy - p(16), cx + p(16), cy + p(16))


def _mostrar(titulo, texto, ao_clicar, segundos, ao_mostrar, posicao):
    u, g = _api()
    try:  # so esta linha de execucao fica ciente do DPI
        u.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        u.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
        escala = u.GetDpiForSystem() / 96
    except AttributeError:
        escala = 1.0
    img, margem, xis = desenhar(titulo, texto, "Clique para abrir o robô" if ao_clicar else "Clique para fechar", escala)

    @_WNDPROC
    def proc(h, msg, wp, lp):
        if msg == 0x0021:            # WM_MOUSEACTIVATE -> MA_NOACTIVATE
            return 3
        if msg == 0x0202:            # WM_LBUTTONUP
            px, py = lp & 0xFFFF, (lp >> 16) & 0xFFFF
            no_x = xis[0] <= px <= xis[2] and xis[1] <= py <= xis[3]
            if ao_clicar and not no_x:
                try:
                    ao_clicar()              # pode trazer a janela: o clique foi neste processo
                except Exception:
                    pass
            u.DestroyWindow(h)
            return 0
        if msg == 0x0113:            # WM_TIMER
            u.DestroyWindow(h)
            return 0
        if msg == 0x0002:
            u.PostQuitMessage(0)
            return 0
        return u.DefWindowProcW(h, msg, wp, lp)

    nome = f"RoboAviso{threading.get_ident()}_{time.monotonic_ns()}"
    classe = _CLASSE(proc=proc, nome=nome, cursor=u.LoadCursorW(None, ctypes.c_void_p(32649)))
    u.RegisterClassW(ctypes.byref(classe))
    area = w.RECT()
    u.SystemParametersInfoW(0x30, 0, ctypes.byref(area), 0)      # area util, sem a barra de tarefas
    larg, alt = img.size
    x, y = posicao or (area.right - larg, area.bottom - alt)
    # LAYERED | TOPMOST | TOOLWINDOW | NOACTIVATE, WS_POPUP
    h = u.CreateWindowExW(0x80000 | 0x8 | 0x80 | 0x08000000, nome, titulo, 0x80000000,
                          x, y, larg, alt, None, None, None, None)
    if not h:
        return

    tela = u.GetDC(None)
    dc = g.CreateCompatibleDC(tela)
    pontos = ctypes.c_void_p()
    bmi = _BMI(tam=ctypes.sizeof(_BMI), larg=larg, alt=-alt, planos=1, bits=32)
    bmp = g.CreateDIBSection(dc, ctypes.byref(bmi), 0, ctypes.byref(pontos), None, 0)
    velho = g.SelectObject(dc, bmp)
    dados = img.convert("RGBa").tobytes("raw", "BGRa")           # alfa ja multiplicado
    ctypes.memmove(pontos, dados, len(dados))
    mistura = w.DWORD(0x01FF0000)                                 # AC_SRC_OVER, 255, AC_SRC_ALPHA
    u.UpdateLayeredWindow(h, tela, ctypes.byref(w.POINT(x, y)), ctypes.byref(w.SIZE(larg, alt)), dc,
                          ctypes.byref(w.POINT(0, 0)), 0, ctypes.byref(mistura), 2)
    g.SelectObject(dc, velho); g.DeleteObject(bmp); g.DeleteDC(dc); u.ReleaseDC(None, tela)

    u.ShowWindow(h, 4)                                            # SW_SHOWNOACTIVATE
    if segundos:
        u.SetTimer(h, 1, int(segundos * 1000), None)
    _NA_TELA.add(h)
    if ao_mostrar:
        ao_mostrar(h)
    msg = w.MSG()
    while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        u.DispatchMessageW(ctypes.byref(msg))
    _NA_TELA.discard(h)
    u.UnregisterClassW(nome, None)


def fechar_todos() -> None:
    """Tira os avisos da tela. Obrigatorio antes de ligar o robo."""
    for h in list(_NA_TELA):
        try:
            ctypes.windll.user32.PostMessageW(w.HWND(h), 0x0010, 0, 0)   # WM_CLOSE
        except Exception:
            pass


def avisar(titulo: str, texto: str, ao_clicar=None, segundos: float = 0, *, ao_mostrar=None, posicao=None):
    """segundos=0: fica ate a pessoa clicar. Volta na hora e nunca levanta erro."""
    def rodar():
        try:
            _mostrar(str(titulo)[:120], str(texto)[:400], ao_clicar, segundos, ao_mostrar, posicao)
        except Exception:
            try:
                ctypes.windll.user32.MessageBeep(0x30)
            except Exception:
                pass
    linha = threading.Thread(target=rodar, daemon=True, name="aviso")
    linha.start()
    return linha
