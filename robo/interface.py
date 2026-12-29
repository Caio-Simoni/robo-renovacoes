# -*- coding: utf-8 -*-
"""
Interface da abertura de renovacoes.

Janela simples para quem nao vai mexer em terminal: escolhe o atendente e a
planilha, confere o ambiente e roda. O robo em si nao muda - a interface so o
chama por baixo e mostra o andamento.

Uso:
    python interface.py
"""

from __future__ import annotations

import datetime as dt
import json
import math
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

PASTA = Path(__file__).resolve().parent

# As preferencias ficam na maquina de cada um, nao na pasta de rede - senao um
# atendente sobrescreveria o nome do outro.
ARQUIVO_PREFERENCIAS = (
    Path(os.environ.get("LOCALAPPDATA", Path.home())) / "PratanetRenovacoes" / "preferencias.json"
)

# ---------------------------------------------------------------------------
# Identidade visual
# ---------------------------------------------------------------------------
# Desde a v1.20 a janela segue a AGENDA da Pratanet, por decisao do Caio em
# 02/10/2026: as duas ferramentas internas tem de parecer da mesma casa. Da
# agenda vem a barra lateral vinho com a marca e o passo a passo, o topo claro
# com a data em rotulo e o titulo grande, o papel quente com a textura de
# hexagonos, os cartoes brancos de canto redondo e o selo do passo.
#
# Da ficha (design-system/pratanet/DESIGN.md) vem o resto: Montserrat como
# familia unica, nenhuma sombra, botao em pilula, e o orcamento de vermelho -
# no maximo DOIS lugares na tela: o passo ativo da barra lateral e o botao que
# abre as renovacoes. O rotulo da data, que na agenda e vermelho, aqui e
# neutro por isso.
PAPEL = "#F7F1EF"           # fundo da area de trabalho
PAPEL_ALTO = "#FCF8F7"      # topo e caixas dentro do cartao
SUPERFICIE = "#FFFFFF"      # cartao
GRAFITE = "#2A2422"         # titulos e texto forte
GRAFITE_SUAVE = "#4B423E"   # texto do andamento
NEUTRA = "#6E625E"          # texto de apoio
FRACA = "#9C8F8A"           # o mais leve que ainda se le
LINHA = "#EBE3DF"           # fio de contorno do cartao
LINHA_FORTE = "#DBD0CA"     # fio de botao secundario e tecla
PRATA = "#C7BCB6"           # aneis e barra de rolagem
PRATA_CLARO = "#EFE7E4"     # selo de passo pendente, realce
CAMPO = "#F4EEEC"           # fundo de campo
TEXTURA = "#EEE4E1"         # fio dos hexagonos do fundo
VERMELHO = "#C60000"        # acao
VERMELHO_FUNDO = "#9A0000"  # acao com o mouse em cima
OK = "#0E7350"
OK_SUAVE = "#EAF6F1"
RUIM = "#8E3031"            # erro: vinho apagado, nunca o vermelho da acao
RUIM_SUAVE = "#FBEFEE"
AVISO = "#8A5200"
AVISO_SUAVE = "#FBF2E4"
VINHO = "#4E161C"           # barra lateral
VINHO_FIO = "#5C292E"       # fio sobre o vinho (branco a 8%)
VINHO_REALCE = "#62262C"    # item da barra com o mouse em cima
LADO_TEXTO = "#EADDDB"
LADO_ROTULO = "#A9878A"
LADO_FRACO = "#C9AEB0"
LADO_VIVO = "#4ADE9F"       # luz de "robo trabalhando" sobre o vinho

# ---------------------------------------------------------------------------
# Fontes
# ---------------------------------------------------------------------------
# A Montserrat vem DENTRO da pasta (fontes/Montserrat.ttf, licenca OFL) e e
# carregada so para este processo, sem instalar nada no Windows. O arquivo e o
# variavel do Google Fonts: o Windows expoe cada peso nomeado como uma familia
# propria ("Montserrat SemiBold", "Montserrat ExtraBold"), e e por esse nome
# que o Tk pede o peso. Sem o arquivo, cai para a Segoe UI.
ARQUIVO_FONTE = PASTA / "fontes" / "Montserrat.ttf"

_PESOS: dict[str, tuple[str, str]] = {
    "texto": ("Segoe UI", "normal"),
    "media": ("Segoe UI", "normal"),
    "semi": ("Segoe UI Semibold", "normal"),
    "forte": ("Segoe UI", "bold"),
    "extra": ("Segoe UI Black", "normal"),
}
FONTE_MONO = "Consolas"


def registrar_fontes() -> bool:
    """Carrega a Montserrat da pasta para este processo (FR_PRIVATE)."""
    if not ARQUIVO_FONTE.exists():
        return False
    try:
        import ctypes

        return ctypes.windll.gdi32.AddFontResourceExW(str(ARQUIVO_FONTE), 0x10, 0) > 0
    except Exception:
        return False


def definir_fontes() -> None:
    """Escolhe as familias uma vez, depois que o Tk existe."""
    global FONTE_MONO
    try:
        familias = set(tkfont.families())
    except Exception:
        familias = set()
    if "Montserrat" in familias:
        _PESOS.update(
            texto=("Montserrat", "normal"),
            media=("Montserrat Medium", "normal") if "Montserrat Medium" in familias
            else ("Montserrat", "normal"),
            semi=("Montserrat SemiBold", "normal") if "Montserrat SemiBold" in familias
            else ("Montserrat", "bold"),
            forte=("Montserrat", "bold"),
            extra=("Montserrat ExtraBold", "normal") if "Montserrat ExtraBold" in familias
            else ("Montserrat", "bold"),
        )
    for nome in ("Cascadia Mono", "Consolas", "Courier New"):
        if nome in familias:
            FONTE_MONO = nome
            break


def fonte(peso: str, tamanho: int) -> tuple:
    """Fonte da marca no peso pedido: texto, media, semi, forte ou extra."""
    familia, espessura = _PESOS[peso]
    return (familia, tamanho, espessura) if espessura == "bold" else (familia, tamanho)


# ---------------------------------------------------------------------------
# Letras
# ---------------------------------------------------------------------------
# O Tk escreve pelo GDI do Windows. Com a suavizacao "Padrao" (e nao
# ClearType), que e a desta maquina, o GDI encaixa cada traco no pixel e as
# letras pequenas saem serrilhadas e falhadas - o "craquelado" que o Caio viu.
# Comparado lado a lado em 02/10/2026: o mesmo texto pelo FreeType (o motor
# do Pillow) sai com traco inteiro e peso uniforme.
#
# Por isso todo texto fixo da janela - rotulos, botoes, selos, barra lateral -
# e desenhado pelo FreeType numa imagem. Ficam no GDI so o que o Tk nao deixa
# trocar: o campo onde se digita e o andamento do robo.
PX_POR_PONTO = 96 / 72  # acertado pela janela, conforme o DPI do monitor

_VARIACOES = {
    "texto": b"Regular", "media": b"Medium", "semi": b"SemiBold",
    "forte": b"Bold", "extra": b"ExtraBold",
}
_PASTA_FONTES_WINDOWS = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
_ARQUIVOS_EXTRAS = {
    "simbolo": _PASTA_FONTES_WINDOWS / "seguisym.ttf",
    "mono": _PASTA_FONTES_WINDOWS / "consolab.ttf",
}
_FONTES_FT: dict[tuple[str, int], object] = {}
_TEXTOS: dict[tuple, object] = {}


def _fonte_ft(peso: str, tamanho_px: int):
    """A fonte do FreeType no peso e tamanho pedidos. None se nao der."""
    chave = (peso, tamanho_px)
    if chave in _FONTES_FT:
        return _FONTES_FT[chave]
    try:
        from PIL import ImageFont

        if peso in _ARQUIVOS_EXTRAS:
            fonte_ft = ImageFont.truetype(str(_ARQUIVOS_EXTRAS[peso]), tamanho_px)
        else:
            fonte_ft = ImageFont.truetype(str(ARQUIVO_FONTE), tamanho_px)
            fonte_ft.set_variation_by_name(_VARIACOES[peso])
    except Exception:
        fonte_ft = None
    _FONTES_FT[chave] = fonte_ft
    return fonte_ft


def _quebrar(texto: str, medir, largura_max: int | None) -> list[str]:
    """Quebra por palavra na largura pedida, respeitando as quebras do texto."""
    linhas: list[str] = []
    for paragrafo in texto.split("\n"):
        if not largura_max or medir(paragrafo) <= largura_max:
            linhas.append(paragrafo)
            continue
        atual = ""
        for palavra in paragrafo.split(" "):
            tentativa = f"{atual} {palavra}" if atual else palavra
            if atual and medir(tentativa) > largura_max:
                linhas.append(atual)
                atual = palavra
            else:
                atual = tentativa
        linhas.append(atual)
    return linhas


def texto_imagem(texto: str, peso: str, tamanho: int, cor: str, *,
                 fundo: str | None = None, largura_max: int | None = None,
                 alinhar: str = "left", espaco: float = 0.0):
    """
    O texto desenhado pelo FreeType, como PhotoImage. None sem Pillow ou fonte.

    `tamanho` em pontos, como as fontes do Tk. `espaco` e o respiro entre
    letras em fracao do tamanho (o letter-spacing do CSS), para os rotulos em
    caixa alta. Sem `fundo`, a imagem e transparente e se compoe no Canvas.
    """
    if _pil() is None:
        return None
    px = max(6, round(tamanho * PX_POR_PONTO))
    fonte_ft = _fonte_ft(peso, px)
    if fonte_ft is None:
        return None
    chave = (texto, peso, px, cor, fundo, largura_max, alinhar, espaco)
    if chave in _TEXTOS:
        return _TEXTOS[chave]
    from PIL import Image, ImageDraw, ImageTk

    folga_letra = espaco * px

    def medir(trecho: str) -> float:
        return fonte_ft.getlength(trecho) + folga_letra * max(0, len(trecho) - 1)

    linhas = _quebrar(texto, medir, largura_max)
    sobe, desce = fonte_ft.getmetrics()
    alto_linha = sobe + desce
    passo = round(alto_linha * 1.22)
    largura = max(1, math.ceil(max(medir(linha) for linha in linhas)) + 2)
    altura = alto_linha + passo * (len(linhas) - 1)

    # Transparente na PROPRIA cor do texto: a borda suavizada ganha so alfa,
    # sem escurecer para o preto do fundo vazio.
    base = _rgba(fundo) if fundo else _rgba(cor, 0)
    imagem = Image.new("RGBA", (largura, altura), base)
    lapis = ImageDraw.Draw(imagem)
    tinta = _rgba(cor)
    for indice, linha in enumerate(linhas):
        sobra = largura - 2 - medir(linha)
        x = 1 + (sobra if alinhar == "right" else sobra / 2 if alinhar == "center" else 0)
        y = indice * passo
        if folga_letra:
            for letra in linha:
                lapis.text((x, y), letra, font=fonte_ft, fill=tinta)
                x += fonte_ft.getlength(letra) + folga_letra
        else:
            lapis.text((x, y), linha, font=fonte_ft, fill=tinta)

    foto = ImageTk.PhotoImage(imagem)
    if len(_TEXTOS) > 600:
        _TEXTOS.clear()
    _TEXTOS[chave] = foto
    return foto


def medir_texto(texto: str, peso: str, tamanho: int) -> int:
    """Largura do texto em pixel, pelo mesmo motor que vai desenha-lo."""
    fonte_ft = _fonte_ft(peso, max(6, round(tamanho * PX_POR_PONTO)))
    if fonte_ft is not None and _pil() is not None:
        return math.ceil(fonte_ft.getlength(texto)) + 2
    return tkfont.Font(font=_fonte_tk(peso, tamanho)).measure(texto)


def _fonte_tk(peso: str, tamanho: int) -> tuple:
    """A fonte equivalente no Tk, para quando o FreeType nao estiver disponivel."""
    if peso == "simbolo":
        return ("Segoe UI Symbol", tamanho, "bold")
    if peso == "mono":
        return (FONTE_MONO, tamanho, "bold")
    return fonte(peso, tamanho)


def texto_no_canvas(canvas: tk.Canvas, x: int, y: int, texto: str, peso: str,
                    tamanho: int, cor: str, anchor: str = "center", tags: tuple = ()):
    """Escreve no Canvas pelo FreeType. Devolve a imagem, para guardar a referencia."""
    imagem = texto_imagem(texto, peso, tamanho, cor)
    if imagem is None:
        canvas.create_text(x, y, text=texto, fill=cor, font=_fonte_tk(peso, tamanho),
                           anchor=anchor, tags=tags)
        return None
    canvas.create_image(x, y, image=imagem, anchor=anchor, tags=tags)
    return imagem


class Rotulo(tk.Label):
    """
    Um tk.Label que escreve pelo FreeType.

    Aceita configure(text=, fg=, foreground=, wraplength=, peso=, tamanho=)
    como um Label comum, que e como o resto da janela ja conversa com ele.
    """

    _VAZIO = None
    _CHAVES = {"text": "texto", "fg": "cor", "foreground": "cor",
               "wraplength": "largura_max", "peso": "peso", "tamanho": "tamanho"}

    def __init__(self, pai, texto: str = "", *, peso: str = "texto", tamanho: int = 9,
                 cor: str = GRAFITE, fundo: str = SUPERFICIE, largura_max: int | None = None,
                 alinhar: str = "left", espaco: float = 0.0) -> None:
        super().__init__(pai, bg=fundo, bd=0, highlightthickness=0, padx=0, pady=0)
        self._opcoes = {
            "texto": texto, "peso": peso, "tamanho": tamanho, "cor": cor,
            "largura_max": largura_max, "alinhar": alinhar, "espaco": espaco,
        }
        self._fundo = fundo
        self._desenhar()

    def _desenhar(self) -> None:
        o = self._opcoes
        if not o["texto"]:
            if Rotulo._VAZIO is None:
                Rotulo._VAZIO = tk.PhotoImage(width=1, height=1)
            super().configure(image=Rotulo._VAZIO, text="")
            return
        imagem = texto_imagem(
            o["texto"], o["peso"], o["tamanho"], o["cor"], fundo=self._fundo,
            largura_max=o["largura_max"], alinhar=o["alinhar"], espaco=o["espaco"],
        )
        if imagem is None:
            super().configure(
                image="", text=o["texto"], fg=o["cor"], font=_fonte_tk(o["peso"], o["tamanho"]),
                wraplength=o["largura_max"] or 0, justify=o["alinhar"],
            )
            return
        self._imagem = imagem
        super().configure(image=imagem, text="")

    def configure(self, cnf=None, **opcoes):
        mudou = False
        for chave, nome in self._CHAVES.items():
            if chave in opcoes:
                valor = opcoes.pop(chave)
                if self._opcoes[nome] != valor:
                    self._opcoes[nome] = valor
                    mudou = True
        if cnf or opcoes:
            super().configure(cnf, **opcoes)
        if mudou:
            self._desenhar()

    config = configure


DIAS = ("SEGUNDA-FEIRA", "TERÇA-FEIRA", "QUARTA-FEIRA", "QUINTA-FEIRA",
        "SEXTA-FEIRA", "SÁBADO", "DOMINGO")
MESES = ("JANEIRO", "FEVEREIRO", "MARÇO", "ABRIL", "MAIO", "JUNHO", "JULHO",
         "AGOSTO", "SETEMBRO", "OUTUBRO", "NOVEMBRO", "DEZEMBRO")


def data_por_extenso(hoje: dt.date | None = None) -> str:
    """'SEXTA-FEIRA, 02 DE OUTUBRO DE 2026' - sem depender do locale da maquina."""
    hoje = hoje or dt.date.today()
    return f"{DIAS[hoje.weekday()]}, {hoje.day:02d} DE {MESES[hoje.month - 1]} DE {hoje.year}"


# ---------------------------------------------------------------------------
# Desenho
# ---------------------------------------------------------------------------
# Widget do Tk e retangulo: nao arredonda canto. Cartao, botao, campo e selo
# sao desenhados com o Pillow em resolucao tripla e reduzidos, que e o que da
# borda lisa - o Canvas do Tk no Windows nao suaviza curva nenhuma. Sem o
# Pillow tudo continua funcionando, so que de canto reto.

def _pil():
    try:
        from PIL import Image, ImageDraw, ImageTk

        return Image, ImageDraw, ImageTk
    except Exception:
        return None


def _rgba(cor: str, alfa: int = 255) -> tuple[int, int, int, int]:
    cor = cor.lstrip("#")
    return int(cor[0:2], 16), int(cor[2:4], 16), int(cor[4:6], 16), alfa


_FORMAS: dict[tuple, object] = {}


def forma(largura: int, altura: int, raio: int, fundo: str,
          borda: str | None = None, espessura: int = 1):
    """Retangulo de canto redondo, liso, como PhotoImage. None sem Pillow."""
    pil = _pil()
    if pil is None or largura < 2 or altura < 2:
        return None
    chave = (largura, altura, raio, fundo, borda, espessura)
    if chave in _FORMAS:
        return _FORMAS[chave]
    Image, ImageDraw, ImageTk = pil

    k = 3
    grande = Image.new("RGBA", (largura * k, altura * k), (0, 0, 0, 0))
    lapis = ImageDraw.Draw(grande)
    raio = max(0, min(raio, altura // 2, largura // 2)) * k
    caixa = (0, 0, largura * k - 1, altura * k - 1)
    if borda:
        lapis.rounded_rectangle(caixa, radius=raio, fill=_rgba(borda))
        e = espessura * k
        lapis.rounded_rectangle(
            (e, e, largura * k - 1 - e, altura * k - 1 - e),
            radius=max(0, raio - e), fill=_rgba(fundo),
        )
    else:
        lapis.rounded_rectangle(caixa, radius=raio, fill=_rgba(fundo))
    imagem = ImageTk.PhotoImage(grande.resize((largura, altura), Image.LANCZOS))

    # Arrastar a borda da janela gera um tamanho novo a cada pixel. Quem
    # desenha guarda a propria referencia, entao esvaziar o cache aqui nao
    # apaga nada que esteja na tela.
    if len(_FORMAS) > 240:
        _FORMAS.clear()
    _FORMAS[chave] = imagem
    return imagem


def desenhar(canvas: tk.Canvas, x: int, y: int, largura: int, altura: int,
             raio: int, fundo: str, borda: str | None = None, espessura: int = 1,
             tags: tuple = ()):
    """Poe uma forma no canvas e devolve a imagem (para guardar a referencia)."""
    imagem = forma(largura, altura, raio, fundo, borda, espessura)
    if imagem is not None:
        canvas.create_image(x, y, image=imagem, anchor="nw", tags=tags)
    else:
        canvas.create_rectangle(
            x, y, x + largura - 1, y + altura - 1, fill=fundo,
            outline=borda or fundo, width=espessura, tags=tags,
        )
    return imagem


def textura_hexagonal(largura: int, altura: int, lado: int, traco: int):
    """
    O fundo da agenda: favo de hexagonos em fio quase da cor do papel.

    Gerado uma vez, no tamanho da tela. Fica PARADO enquanto os cartoes rolam
    por cima, como o background-attachment fixo da agenda.
    """
    pil = _pil()
    if pil is None:
        return None
    Image, ImageDraw, ImageTk = pil
    imagem = Image.new("RGB", (largura, altura), PAPEL)
    lapis = ImageDraw.Draw(imagem)
    passo_x = math.sqrt(3) * lado
    passo_y = 1.5 * lado
    for linha in range(-1, int(altura / passo_y) + 2):
        for coluna in range(-1, int(largura / passo_x) + 2):
            cx = coluna * passo_x + (passo_x / 2 if linha % 2 else 0)
            cy = linha * passo_y
            pontos = [
                (cx + lado * math.cos(math.radians(60 * i - 30)),
                 cy + lado * math.sin(math.radians(60 * i - 30)))
                for i in range(6)
            ]
            lapis.line(pontos + [pontos[0]], fill=TEXTURA, width=traco)
    return ImageTk.PhotoImage(imagem)


def carregar_imagem(nome: str, altura: int, opacidade: float = 1.0):
    """Imagem da pasta, na altura pedida, com o alfa multiplicado. None se faltar."""
    caminho = PASTA / nome
    if not caminho.exists():
        return None
    try:
        from PIL import Image, ImageTk

        imagem = Image.open(caminho).convert("RGBA")
        largura = max(1, int(imagem.width * (altura / imagem.height)))
        imagem = imagem.resize((largura, altura), Image.LANCZOS)
        if opacidade < 1:
            imagem.putalpha(imagem.getchannel("A").point(lambda v: int(v * opacidade)))
        return ImageTk.PhotoImage(imagem)
    except Exception:
        pass
    if opacidade < 1:
        return None
    try:
        original = tk.PhotoImage(file=str(caminho))
        fator = max(1, original.height() // altura)
        return original.subsample(fator, fator)
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Pecas
# ---------------------------------------------------------------------------

class Pilula(tk.Canvas):
    """
    Botao em pilula. O tk.Button e retangulo e nao arredonda.

    Principal: vermelho, um por tela. Secundario: branco com fio, o resto.
    Aceita configure(state=..., text=...) como um botao comum, que e como o
    resto da janela ja fala com ele.
    """

    def __init__(self, pai, app, texto: str, comando, *, principal: bool = False,
                 fundo_pai: str = SUPERFICIE) -> None:
        self._app = app
        self._texto = texto
        self._comando = comando
        self._principal = principal
        self._estado = "normal"
        self._sobre = False
        self._apertado = False
        self._peso = "forte" if principal else "semi"
        self._altura = app.px(44 if principal else 40)
        self._folga = app.px(28 if principal else 20)
        super().__init__(
            pai, width=self._largura(), height=self._altura, bg=fundo_pai,
            highlightthickness=0, bd=0, takefocus=0, cursor="hand2",
        )
        self.bind("<Enter>", lambda _e: self._marcar(sobre=True))
        self.bind("<Leave>", lambda _e: self._marcar(sobre=False, apertado=False))
        self.bind("<ButtonPress-1>", lambda _e: self._marcar(apertado=True))
        self.bind("<ButtonRelease-1>", self._soltar)
        self._desenhar()

    def _largura(self) -> int:
        return medir_texto(self._texto, self._peso, 10) + 2 * self._folga

    def _marcar(self, **mudancas) -> None:
        if "sobre" in mudancas:
            self._sobre = mudancas["sobre"]
        if "apertado" in mudancas:
            self._apertado = mudancas["apertado"]
        self._desenhar()

    def _soltar(self, _evento) -> None:
        disparar = self._apertado and self._sobre and self._estado != "disabled"
        self._apertado = False
        self._desenhar()
        if disparar and self._comando:
            self._comando()

    def _desenhar(self) -> None:
        self.delete("all")
        largura, altura = int(self["width"]), self._altura
        aceso = self._sobre or self._apertado
        if self._estado == "disabled":
            fundo, borda, tinta = (PRATA_CLARO, None, FRACA) if self._principal \
                else (SUPERFICIE, LINHA, FRACA)
        elif self._principal:
            fundo, borda, tinta = (VERMELHO_FUNDO if aceso else VERMELHO), None, "#FFFFFF"
        else:
            fundo, borda, tinta = (PRATA_CLARO if aceso else SUPERFICIE), LINHA_FORTE, GRAFITE
        self._imagem = desenhar(self, 0, 0, largura, altura, altura // 2, fundo, borda)
        self._letra = texto_no_canvas(
            self, largura // 2, altura // 2, self._texto, self._peso, 10, tinta,
        )

    def configure(self, cnf=None, **opcoes):
        estado = opcoes.pop("state", None)
        texto = opcoes.pop("text", None)
        if cnf or opcoes:
            super().configure(cnf, **opcoes)
        if estado is not None:
            self._estado = estado
            super().configure(cursor="" if estado == "disabled" else "hand2")
        if texto is not None and texto != self._texto:
            self._texto = texto
            super().configure(width=self._largura())
        if estado is not None or texto is not None:
            self._desenhar()

    config = configure


class Campo(tk.Canvas):
    """Campo de texto de canto redondo. Foco: fio de 2px em grafite, nunca vermelho."""

    def __init__(self, pai, app, largura: int, *, textvariable=None, justify: str = "left",
                 recuo: int | None = None, fundo_pai: str = SUPERFICIE) -> None:
        self._app = app
        altura = app.px(44)
        super().__init__(
            pai, width=largura, height=altura, bg=fundo_pai,
            highlightthickness=0, bd=0, takefocus=0, cursor="xterm",
        )
        recuo = app.px(16) if recuo is None else recuo
        self.entrada = tk.Entry(
            self, relief="flat", bd=0, bg=CAMPO, fg=GRAFITE,
            insertbackground=GRAFITE, font=fonte("media", 11), highlightthickness=0,
            justify=justify, textvariable=textvariable, selectbackground=PRATA,
            selectforeground=GRAFITE,
        )
        self.create_window(
            largura // 2, altura // 2, window=self.entrada, anchor="center",
            width=largura - 2 * recuo, tags=("entrada",),
        )
        self._foco = False
        self.entrada.bind("<FocusIn>", lambda _e: self._focar(True), add="+")
        self.entrada.bind("<FocusOut>", lambda _e: self._focar(False), add="+")
        self.bind("<Button-1>", lambda _e: self.entrada.focus_set())
        self._desenhar()

    def _focar(self, foco: bool) -> None:
        self._foco = foco
        self._desenhar()

    def _desenhar(self) -> None:
        self.delete("fundo")
        largura, altura = int(self["width"]), int(self["height"])
        self._imagem = desenhar(
            self, 0, 0, largura, altura, self._app.px(8), CAMPO,
            GRAFITE if self._foco else None, self._app.px(2) if self._foco else 1,
            tags=("fundo",),
        )
        self.tag_lower("fundo")


class Contador(Campo):
    """O campo da quantidade, com menos e mais nas pontas."""

    def __init__(self, pai, app, variavel: tk.StringVar, minimo: int = 1,
                 maximo: int = 500) -> None:
        self._variavel = variavel
        self._limites = (minimo, maximo)
        super().__init__(
            pai, app, app.px(156), textvariable=variavel, justify="center",
            recuo=app.px(44),
        )
        self.entrada.configure(font=fonte("forte", 11))
        meio = int(self["height"]) // 2
        self._sinais = []
        for sinal, x, delta in (("−", app.px(22), -1), ("+", int(self["width"]) - app.px(22), 1)):
            marca = f"sinal{delta}"
            self._sinais.append(texto_no_canvas(
                self, x, meio, sinal, "forte", 13, GRAFITE_SUAVE, tags=(marca, "sinal"),
            ))
            self.tag_bind(marca, "<Button-1>", lambda _e, d=delta: self._somar(d))
            self.tag_bind(marca, "<Enter>", lambda _e: self.configure(cursor="hand2"))
            self.tag_bind(marca, "<Leave>", lambda _e: self.configure(cursor="xterm"))

    def _somar(self, delta: int) -> str:
        minimo, maximo = self._limites
        try:
            valor = int(self._variavel.get())
        except ValueError:
            valor = minimo
        self._variavel.set(str(max(minimo, min(maximo, valor + delta))))
        return "break"


class Selo(tk.Canvas):
    """
    O quadradinho do passo, como o selo de servico da agenda.

    Pendente em prata, o da vez em grafite, feito em verde com o tique. O da
    vez NAO e vermelho: o vermelho da tela ja esta no botao e na barra lateral.
    """

    def __init__(self, pai, app, numero: int) -> None:
        self._app = app
        self._numero = numero
        lado = app.px(42)
        super().__init__(pai, width=lado, height=lado, bg=SUPERFICIE,
                         highlightthickness=0, bd=0, takefocus=0)
        self.estado("pendente")

    def estado(self, estado: str) -> None:
        self.delete("all")
        lado = int(self["width"])
        if estado == "feito":
            fundo, tinta, texto, peso = OK_SUAVE, OK, "✓", "simbolo"
        elif estado == "agora":
            fundo, tinta, texto, peso = GRAFITE, "#FFFFFF", str(self._numero), "extra"
        else:
            fundo, tinta, texto, peso = PRATA_CLARO, NEUTRA, str(self._numero), "extra"
        self._imagem = desenhar(self, 0, 0, lado, lado, self._app.px(12), fundo)
        self._letra = texto_no_canvas(self, lado // 2, lado // 2, texto, peso, 13, tinta)


class Tecla(tk.Canvas):
    """Uma tecla desenhada, para os atalhos de parada."""

    def __init__(self, pai, app, texto: str, fundo_pai: str) -> None:
        largura = medir_texto(texto, "mono", 9) + app.px(18)
        altura = app.px(26)
        super().__init__(pai, width=largura, height=altura, bg=fundo_pai,
                         highlightthickness=0, bd=0, takefocus=0)
        self._imagem = desenhar(self, 0, 0, largura, altura, app.px(6), SUPERFICIE, LINHA_FORTE)
        self._letra = texto_no_canvas(self, largura // 2, altura // 2, texto, "mono", 9, GRAFITE)


class Caixa(tk.Canvas):
    """
    Caixa de canto redondo DENTRO do cartao: segue a largura de quem a contem
    e a altura do que vai dentro. Conteudo vai em `.interior`.
    """

    def __init__(self, pai, app, fundo: str, borda: str | None = None,
                 folga: tuple[int, int] = (16, 12), fundo_pai: str = SUPERFICIE) -> None:
        super().__init__(pai, bg=fundo_pai, highlightthickness=0, bd=0, takefocus=0, height=1)
        self._app = app
        self._fundo, self._borda = fundo, borda
        self._fx, self._fy = app.px(folga[0]), app.px(folga[1])
        self.interior = tk.Frame(self, bg=fundo)
        self._janela = self.create_window(self._fx, self._fy, window=self.interior, anchor="nw")
        self.interior.bind("<Configure>", self._seguir_conteudo, add="+")
        self.bind("<Configure>", self._redesenhar, add="+")
        # O <Configure> do interior chega antes dos filhos serem empacotados,
        # com altura 1, e nem sempre volta depois. Quem arruma a tela chama
        # seguir_conteudo() de novo; esta lista diz a ela quem sao as caixas.
        Caixa.todas.append(self)

    todas: list["Caixa"] = []

    def _seguir_conteudo(self, _evento=None) -> None:
        self.interior.update_idletasks()
        altura = self.interior.winfo_reqheight() + 2 * self._fy
        if int(self["height"]) != altura:
            self.configure(height=altura)

    seguir_conteudo = _seguir_conteudo

    def _redesenhar(self, evento) -> None:
        self.itemconfigure(self._janela, width=max(1, evento.width - 2 * self._fx))
        self.delete("fundo")
        self._imagem = desenhar(
            self, 0, 0, evento.width, evento.height, self._app.px(10),
            self._fundo, self._borda, tags=("fundo",),
        )
        self.tag_lower("fundo")


class ItemLateral(tk.Canvas):
    """
    Um passo na barra vinho. O da vez fica em pilula vermelha, como o item
    ativo da agenda; os feitos ganham o tique; clicar leva ao cartao.
    """

    def __init__(self, pai, app, numero: int, titulo: str, comando) -> None:
        self._app = app
        self._numero = numero
        self._titulo = titulo
        self._estado = "pendente"
        self._sobre = False
        super().__init__(pai, height=app.px(46), bg=VINHO, highlightthickness=0,
                         bd=0, takefocus=0, cursor="hand2")
        self.bind("<Configure>", lambda _e: self._desenhar())
        self.bind("<Enter>", lambda _e: self._marcar(True))
        self.bind("<Leave>", lambda _e: self._marcar(False))
        self.bind("<Button-1>", lambda _e: comando(numero))

    def _marcar(self, sobre: bool) -> None:
        self._sobre = sobre
        self._desenhar()

    def estado(self, estado: str) -> None:
        if estado != self._estado:
            self._estado = estado
            self._desenhar()

    def _desenhar(self) -> None:
        largura, altura = self.winfo_width(), int(self["height"])
        if largura < 20:
            return
        px = self._app.px
        self.delete("all")
        ativo = self._estado == "agora"
        fundo = VERMELHO if ativo else (VINHO_REALCE if self._sobre else VINHO)
        self._imagens = []
        if fundo != VINHO:
            self._imagens.append(desenhar(self, 0, 0, largura, altura, px(9), fundo))

        raio, cx, cy = px(12), px(26), altura // 2
        if self._estado == "feito":
            self._imagens.append(desenhar(
                self, cx - raio, cy - raio, 2 * raio, 2 * raio, raio, "#E9C3C0",
            ))
            self._imagens.append(texto_no_canvas(self, cx, cy, "✓", "simbolo", 9, VINHO))
            tinta = LADO_TEXTO
        elif ativo:
            self._imagens.append(desenhar(
                self, cx - raio, cy - raio, 2 * raio, 2 * raio, raio, "#FFFFFF",
            ))
            self._imagens.append(
                texto_no_canvas(self, cx, cy, str(self._numero), "extra", 9, VERMELHO))
            tinta = "#FFFFFF"
        else:
            self._imagens.append(desenhar(
                self, cx - raio, cy - raio, 2 * raio, 2 * raio, raio, fundo, LADO_ROTULO,
            ))
            self._imagens.append(
                texto_no_canvas(self, cx, cy, str(self._numero), "semi", 9, LADO_FRACO))
            tinta = LADO_FRACO
        self._imagens.append(texto_no_canvas(
            self, px(50), cy, self._titulo, "semi" if ativo else "media", 10, tinta, anchor="w",
        ))


def python_do_sistema() -> str:
    """O executavel que roda os scripts. Funciona empacotado ou nao."""
    return sys.executable


def versao_do_robo() -> tuple[str, str]:
    """Numero e data da versao, lidos do config.py que estiver nesta pasta."""
    try:
        sys.path.insert(0, str(PASTA))
        import config as cfg

        return cfg.VERSAO, cfg.DATA_VERSAO
    except Exception:
        return "?", ""


# ---------------------------------------------------------------------------
# Janela
# ---------------------------------------------------------------------------

class Aplicacao(tk.Tk):
    TITULOS_DOS_PASSOS = (
        "Quem está abrindo",
        "Planilha do mês",
        "Conferir o i-Manager",
        "Abrir renovações",
    )

    def __init__(self) -> None:
        super().__init__()
        self.title("Abertura de Renovações  •  Pratanet")
        # Escala do monitor (1.0 a 96 dpi, 1.25 a 120). Com o processo ja
        # ciente do DPI, tamanho em pixel virou pixel de verdade: sem
        # multiplicar, a janela nasceria 20% menor num monitor com escala.
        self.escala = max(1.0, self.winfo_fpixels("1i") / 96.0)
        # Ensina ao Tk quantos pixels tem um ponto. As fontes desta janela
        # sao todas declaradas em PONTOS, entao daqui elas escalam sozinhas.
        self.tk.call("tk", "scaling", self.winfo_fpixels("1i") / 72.0)
        # E ensina o mesmo ao motor que desenha as letras pelo FreeType.
        global PX_POR_PONTO
        PX_POR_PONTO = self.winfo_fpixels("1i") / 72.0

        self.geometry(
            f"{self.px(1240)}x"
            f"{min(self.px(900), self.winfo_screenheight() - self.px(90))}"
        )
        self.minsize(self.px(1000), self.px(680))
        try:
            self.state("zoomed")
        except tk.TclError:  # so existe no Windows
            pass
        self.configure(bg=PAPEL)

        self.planilha: Path | None = None
        self.fila_saida: queue.Queue[str] = queue.Queue()
        self.rodando = False
        self.ambiente_ok = False
        self._log_vazio = True
        self._arrumar_agendado = None
        self._passos_agendados = None

        self._montar()
        self._carregar_preferencias()
        self.after(100, self._drenar_saida)
        self.protocol("WM_DELETE_WINDOW", self._ao_fechar)

    def px(self, medida: float) -> int:
        """Converte uma medida pensada em 96 dpi para o pixel deste monitor."""
        return int(round(medida * self.escala))

    # ------------------------------------------------------------------ UI

    def _montar(self) -> None:
        definir_fontes()
        estilo = ttk.Style(self)
        try:
            estilo.theme_use("clam")
        except tk.TclError:
            pass
        # Barra de rolagem fina, sem setas: o corpo rola, mas a barra nao e
        # assunto. O mesmo desenho serve o corpo (sobre papel) e o andamento.
        for nome, calha in (("Lona", PAPEL), ("Fino", SUPERFICIE)):
            estilo.layout(f"{nome}.Vertical.TScrollbar", [(
                "Vertical.Scrollbar.trough",
                {"sticky": "ns", "children": [
                    ("Vertical.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"}),
                ]},
            )])
            estilo.configure(
                f"{nome}.Vertical.TScrollbar", troughcolor=calha, background=PRATA,
                bordercolor=calha, lightcolor=PRATA, darkcolor=PRATA,
                arrowsize=self.px(8), gripcount=0,
            )
            estilo.map(f"{nome}.Vertical.TScrollbar", background=[("active", NEUTRA)])

        icone = carregar_imagem("logo.png", self.px(64))
        if icone is not None:
            self._icone = icone
            try:
                self.iconphoto(True, icone)
            except tk.TclError:
                pass

        self._montar_lateral()
        principal = tk.Frame(self, bg=PAPEL)
        principal.pack(side="left", fill="both", expand=True)
        self._montar_topo(principal)
        self._montar_area(principal)

    # ---- barra lateral

    def _montar_lateral(self) -> None:
        px = self.px
        lado = tk.Frame(self, bg=VINHO, width=px(262))
        lado.pack(side="left", fill="y")
        lado.pack_propagate(False)

        # A marca na mesma altura do topo da area de trabalho: o fio de baixo
        # das duas corre na mesma linha, como na agenda.
        marca = tk.Frame(lado, bg=VINHO, height=px(92))
        marca.pack(fill="x")
        marca.pack_propagate(False)
        dentro = tk.Frame(marca, bg=VINHO)
        dentro.pack(side="left", padx=px(20))
        self._simbolo = carregar_imagem("logo.png", px(46))
        self._nome = carregar_imagem("marca-nome.png", px(27))
        if self._simbolo is not None:
            tk.Label(dentro, image=self._simbolo, bg=VINHO, bd=0).pack(side="left")
        if self._nome is not None:
            tk.Label(dentro, image=self._nome, bg=VINHO, bd=0).pack(side="left", padx=(px(10), 0))
        else:
            Rotulo(dentro, "pratanet", peso="extra", tamanho=18, cor="#FFFFFF",
                   fundo=VINHO).pack(side="left", padx=(px(10), 0))
        tk.Frame(lado, bg=VINHO_FIO, height=1).pack(fill="x")

        Rotulo(
            lado, "RENOVAÇÕES", peso="semi", tamanho=8, cor=LADO_ROTULO, fundo=VINHO,
            espaco=0.18,
        ).pack(anchor="w", padx=px(24), pady=(px(26), px(12)))

        self._itens_lado: list[ItemLateral] = []
        for numero, titulo in enumerate(self.TITULOS_DOS_PASSOS, start=1):
            item = ItemLateral(lado, self, numero, titulo, self._ir_para_passo)
            item.pack(fill="x", padx=px(12), pady=(0, px(4)))
            self._itens_lado.append(item)

        # ---- pe da barra: o estado das coisas e a versao
        pe = tk.Frame(lado, bg=VINHO)
        pe.pack(side="bottom", fill="x")
        tk.Frame(pe, bg=VINHO_FIO, height=1).pack(fill="x")

        estados = tk.Frame(pe, bg=VINHO)
        estados.pack(fill="x", padx=px(22), pady=(px(16), px(4)))
        self._luzes: dict[str, tuple[tk.Canvas, tk.Label]] = {}
        for chave in ("robo", "imanager"):
            linha = tk.Frame(estados, bg=VINHO)
            linha.pack(fill="x", pady=(0, px(6)))
            luz = tk.Canvas(linha, width=px(10), height=px(10), bg=VINHO,
                            highlightthickness=0, bd=0)
            luz.pack(side="left", padx=(0, px(10)))
            texto = Rotulo(linha, "", peso="media", tamanho=9, cor=LADO_TEXTO, fundo=VINHO)
            texto.pack(side="left")
            self._luzes[chave] = (luz, texto)

        # A versao permite descobrir, so olhando a tela, se alguma maquina
        # ficou com copia antiga depois de uma atualizacao.
        numero, data = versao_do_robo()
        Rotulo(
            pe, f"v{numero}  ·  {data}", peso="mono", tamanho=9, cor=LADO_ROTULO, fundo=VINHO,
        ).pack(anchor="w", padx=px(22), pady=(px(10), px(20)))

    def _acender(self, chave: str, cor: str, texto: str) -> None:
        luz, rotulo = self._luzes[chave]
        luz.delete("all")
        lado = int(luz["width"])
        self._luz_imagens = getattr(self, "_luz_imagens", {})
        self._luz_imagens[chave] = desenhar(luz, 0, 0, lado, lado, lado // 2, cor)
        rotulo.configure(text=texto)

    # Como cada condicao do passo 3 aparece: (fundo, fio, sinal, cor do sinal).
    APARENCIA_DO_ITEM = {
        None: (SUPERFICIE, PRATA, "", GRAFITE_SUAVE),
        "ok": (OK_SUAVE, None, "✓", OK),
        "ruim": (RUIM_SUAVE, None, "✕", RUIM),
        "aviso": (AVISO_SUAVE, None, "!", AVISO),
    }

    def _marcar_item(self, indice: int, estado: str | None) -> None:
        """Pinta o aro de uma condicao do passo 3: sem conferir, ok, ruim ou aviso."""
        aro, rotulo = self._itens_ambiente[indice]
        fundo, fio, sinal, tinta = self.APARENCIA_DO_ITEM[estado]
        lado = int(aro["width"])
        aro.delete("all")
        aro.imagem = desenhar(aro, 0, 0, lado, lado, lado // 2, fundo, fio, self.px(2))
        if sinal:
            aro.letra = texto_no_canvas(aro, lado // 2, lado // 2, sinal, "simbolo", 8, tinta)
        rotulo.configure(fg=GRAFITE_SUAVE if estado in (None, "ok") else tinta)

    # ---- topo da area de trabalho

    def _montar_topo(self, principal: tk.Frame) -> None:
        px = self.px
        topo = tk.Frame(principal, bg=PAPEL_ALTO, height=px(92))
        topo.pack(fill="x")
        topo.pack_propagate(False)

        esquerda = tk.Frame(topo, bg=PAPEL_ALTO)
        esquerda.pack(side="left", fill="y", padx=(px(36), 0))
        bloco = tk.Frame(esquerda, bg=PAPEL_ALTO)
        bloco.pack(expand=True)
        Rotulo(
            bloco, data_por_extenso(), peso="semi", tamanho=8, cor=FRACA, fundo=PAPEL_ALTO,
            espaco=0.16,
        ).pack(anchor="w")
        Rotulo(
            bloco, "Abertura de renovações", peso="extra", tamanho=20, cor=GRAFITE,
            fundo=PAPEL_ALTO,
        ).pack(anchor="w", pady=(px(4), 0))

        self._apoio_topo = Rotulo(
            topo, "O robô abre o histórico e a ordem de serviço\n"
                  "de cada cliente da planilha, um por vez.",
            peso="texto", tamanho=9, cor=NEUTRA, fundo=PAPEL_ALTO, alinhar="right",
        )
        self._apoio_topo.pack(side="right", padx=px(36))
        tk.Frame(principal, bg=LINHA, height=1).pack(fill="x")

    # ---- area de trabalho: cartoes sobre o favo, andamento embaixo

    def _montar_area(self, principal: tk.Frame) -> None:
        px = self.px
        area = tk.Frame(principal, bg=PAPEL)
        area.pack(fill="both", expand=True)

        # Os cartoes moram num Canvas, e nao num Frame: so assim o favo de
        # hexagonos e a marca d'agua aparecem ENTRE eles. Frame e retangulo
        # opaco e cobriria tudo.
        self.pe = tk.Canvas(area, bg=PAPEL, height=px(256), highlightthickness=0, takefocus=0)
        self.pe.pack(side="bottom", fill="x")
        topo_area = tk.Frame(area, bg=PAPEL)
        topo_area.pack(side="top", fill="both", expand=True)
        self.lona = tk.Canvas(topo_area, bg=PAPEL, highlightthickness=0, takefocus=0)
        self.rolagem = ttk.Scrollbar(
            topo_area, orient="vertical", command=self.lona.yview,
            style="Lona.Vertical.TScrollbar",
        )
        self.lona.configure(yscrollcommand=self._ao_rolar)
        self.lona.pack(side="left", fill="both", expand=True)

        self._textura = textura_hexagonal(
            self.winfo_screenwidth(), self.winfo_screenheight(), px(64), max(1, px(1.6)),
        )
        # A marca d'agua da agenda: o simbolo grande e quase apagado no canto
        # de baixo, sangrando para fora. Cortada pela borda, parece parte do
        # papel; inteira e centrada, pareceria adesivo.
        self._marca_dagua = carregar_imagem("logo.png", px(540), 0.07)
        for tela in (self.lona, self.pe):
            if self._textura is not None:
                tela.create_image(0, 0, image=self._textura, anchor="nw", tags=("textura",))
            if self._marca_dagua is not None:
                tela.create_image(0, 0, image=self._marca_dagua, anchor="se", tags=("marca",))

        self._montar_cartoes()
        self._montar_andamento()

        self.lona.bind("<Configure>", lambda _e: self._agendar_arrumar())
        self.pe.bind("<Configure>", lambda _e: self._agendar_arrumar())
        # A roda rola o corpo quando o ponteiro esta sobre ele, e o andamento
        # quando esta sobre o andamento. Um bind por widget nao serve: o cartao
        # e outro widget por cima da lona, e roubaria a roda.
        self.bind_all("<MouseWheel>", self._rolar_corpo)
        self.after(150, self._arrumar)

    def _novo_cartao(self, numero: int, titulo: str, descricao: str) -> tk.Frame:
        """Um cartao: selo, titulo, uma linha de apoio e o espaco do conteudo."""
        px = self.px
        interior = tk.Frame(self.lona, bg=SUPERFICIE)
        interior.columnconfigure(1, weight=1)
        selo = Selo(interior, self, numero)
        selo.grid(row=0, column=0, rowspan=2, sticky="nw", padx=(0, px(16)))
        Rotulo(
            interior, titulo, peso="forte", tamanho=12, cor=GRAFITE,
        ).grid(row=0, column=1, sticky="w")
        Rotulo(
            interior, descricao, peso="texto", tamanho=9, cor=NEUTRA,
        ).grid(row=1, column=1, sticky="w", pady=(px(4), 0))
        conteudo = tk.Frame(interior, bg=SUPERFICIE)
        conteudo.grid(row=2, column=1, sticky="we", pady=(px(14), 0))

        janela = self.lona.create_window(0, 0, window=interior, anchor="nw")
        self._cartoes.append({
            "interior": interior, "janela": janela, "selo": selo,
            "tag": f"cartao{numero}", "y": 0,
            # Textos que quebram linha na largura do cartao, em vez de serem
            # cortados quando a janela fica estreita.
            "quebrar": [interior.grid_slaves(row=1, column=1)[0]],
        })
        interior.bind("<Configure>", lambda _e: self._agendar_arrumar(), add="+")
        return conteudo

    def _montar_cartoes(self) -> None:
        px = self.px
        self._cartoes: list[dict] = []

        # 1 - atendente
        c = self._novo_cartao(
            1, "Quem está abrindo", "Como aparece na coluna Responsável da planilha.",
        )
        campo = Campo(c, self, px(330))
        campo.pack(anchor="w")
        self.campo_atendente = campo.entrada
        Rotulo(c, "Exemplo: CAIO", peso="texto", tamanho=9, cor=FRACA).pack(
            anchor="w", pady=(px(8), 0))

        # 2 - planilha
        c = self._novo_cartao(
            2, "Planilha do mês", "A planilha baixada do Google Sheets, em .xlsx.",
        )
        linha = tk.Frame(c, bg=SUPERFICIE)
        linha.pack(anchor="w", fill="x")
        Pilula(linha, self, "Escolher planilha", self._escolher).pack(side="left")
        self.rotulo_planilha = Rotulo(
            linha, "nenhuma escolhida", peso="media", tamanho=9, cor=FRACA,
        )
        self.rotulo_planilha.pack(side="left", padx=(px(14), 0))
        caminho = Rotulo(
            c, "No Sheets:  Arquivo  ›  Fazer download  ›  Microsoft Excel",
            peso="texto", tamanho=9, cor=FRACA,
        )
        caminho.pack(anchor="w", pady=(px(10), 0))
        self._cartoes[-1]["quebrar"].append(caminho)

        # 3 - ambiente
        c = self._novo_cartao(
            3, "Conferir o i-Manager", "O robô só olha a tela. Não clica nem grava nada.",
        )
        # As mesmas quatro condicoes de sempre, em grade de dois por dois. Antes
        # de conferir, cada uma tem o aro prata do simbolo; depois, o proprio
        # aro vira a resposta (tique, X ou aviso). A lista E o resultado, entao
        # o cartao nao cresce e o botao de abrir continua na tela.
        grade = tk.Frame(c, bg=SUPERFICIE)
        grade.pack(anchor="w", fill="x")
        self._itens_ambiente: list[tuple[tk.Canvas, tk.Label]] = []
        for indice, texto in enumerate((
            "Uma sessão só do i-Manager",
            "Tela de Atendimento aberta",
            "Campo Filtro em Contrato",
            "Nenhuma janela de aviso pendente",
        )):
            celula = tk.Frame(grade, bg=SUPERFICIE)
            celula.grid(row=indice // 2, column=indice % 2, sticky="w",
                        padx=(0, px(36)), pady=(0, px(8)))
            aro = tk.Canvas(celula, width=px(18), height=px(18), bg=SUPERFICIE,
                            highlightthickness=0, bd=0)
            aro.pack(side="left", padx=(0, px(10)))
            rotulo = Rotulo(celula, texto, peso="media", tamanho=9, cor=GRAFITE_SUAVE)
            rotulo.pack(side="left")
            self._itens_ambiente.append((aro, rotulo))
            self._marcar_item(indice, None)

        linha = tk.Frame(c, bg=SUPERFICIE)
        linha.pack(anchor="w", fill="x", pady=(px(8), 0))
        self.botao_conferir = Pilula(linha, self, "Conferir agora", self._conferir)
        self.botao_conferir.pack(side="left")
        self.rotulo_ambiente = Rotulo(
            linha, "ainda não conferido", peso="semi", tamanho=9, cor=FRACA,
        )
        self.rotulo_ambiente.pack(side="left", padx=(px(14), 0))

        # O detalhe por escrito so aparece quando ha algo a corrigir. Com tudo
        # certo, os tiques ja disseram tudo. Uma linha de Rotulo por item, e
        # nao um tk.Text, para sair pelo FreeType como o resto.
        self.caixa_ambiente = Caixa(c, self, PAPEL_ALTO, LINHA)
        self.painel_ambiente = tk.Frame(self.caixa_ambiente.interior, bg=PAPEL_ALTO)
        self.painel_ambiente.pack(fill="x")

        # 4 - rodar
        c = self._novo_cartao(
            4, "Abrir renovações", "Histórico e ordem de serviço de verdade, um cliente por vez.",
        )
        linha = tk.Frame(c, bg=SUPERFICIE)
        linha.pack(anchor="w", fill="x")
        Rotulo(linha, "Quantos clientes", peso="semi", tamanho=9, cor=GRAFITE_SUAVE).pack(
            side="left", padx=(0, px(12)))
        self.quantidade = tk.StringVar(value="20")
        Contador(linha, self, self.quantidade).pack(side="left", padx=(0, px(24)))
        self.botao_abrir = Pilula(linha, self, "Abrir renovações", self._abrir, principal=True)
        self.botao_abrir.pack(side="left")
        self.botao_parar = Pilula(linha, self, "Parar", self._parar)
        self.botao_parar.pack(side="left", padx=(px(10), 0))
        self.botao_parar.configure(state="disabled")

        # O botao Parar so serve para quem conseguir clicar nele - e durante a
        # rodada ninguem consegue: o robo esta com o foco e mexendo o mouse.
        # As teclas ficam escritas aqui, desenhadas como tecla, porque e nelas
        # que o operador vai precisar confiar.
        teclas = Caixa(c, self, PAPEL_ALTO, LINHA, folga=(16, 10))
        teclas.pack(fill="x", pady=(px(18), 0))
        Rotulo(
            teclas.interior, "Com o robô rodando, pare pelo teclado", peso="semi", tamanho=9,
            cor=GRAFITE_SUAVE, fundo=PAPEL_ALTO,
        ).pack(side="left", padx=(0, px(18)))
        for tecla, texto in (
            ("Ctrl+Alt+P", "termina o cliente e para"),
            ("Ctrl+Alt+X", "para agora, no meio"),
        ):
            Tecla(teclas.interior, self, tecla, PAPEL_ALTO).pack(side="left")
            Rotulo(
                teclas.interior, texto, peso="texto", tamanho=9, cor=NEUTRA, fundo=PAPEL_ALTO,
            ).pack(side="left", padx=(px(8), px(20)))

        self.campo_atendente.bind("<KeyRelease>", lambda _e: self._agendar_passos(), add="+")

    def _montar_andamento(self) -> None:
        px = self.px
        caixa = tk.Frame(self.pe, bg=SUPERFICIE)
        cabeca = tk.Frame(caixa, bg=SUPERFICIE)
        cabeca.pack(fill="x", pady=(0, px(10)))
        Rotulo(
            cabeca, "ANDAMENTO", peso="semi", tamanho=8, cor=FRACA, espaco=0.18,
        ).pack(side="left")
        # Barra de status: so tem texto enquanto algo esta acontecendo.
        self.barra = Rotulo(cabeca, "", peso="media", tamanho=9, cor=NEUTRA)
        self.barra.pack(side="right")

        corpo = tk.Frame(caixa, bg=SUPERFICIE)
        corpo.pack(fill="both", expand=True)
        # A fala do robo e saida de maquina: monoespacada. O que separa as
        # partes e o titulo de secao, e o desfecho de cada cliente ganha cor.
        self.log = tk.Text(
            corpo, font=(FONTE_MONO, 9), bg=SUPERFICIE, fg=GRAFITE_SUAVE,
            insertbackground=GRAFITE, relief="flat", bd=0, wrap="word",
            highlightthickness=0, padx=0, pady=0, cursor="arrow",
        )
        barra_log = ttk.Scrollbar(corpo, orient="vertical", command=self.log.yview,
                                  style="Fino.Vertical.TScrollbar")
        self.log.configure(yscrollcommand=lambda a, b: self._rolagem_do_log(barra_log, a, b))
        self.log.pack(side="left", fill="both", expand=True)
        # O andamento e um tk.Text e fica no GDI. Nele vai a Segoe UI, que foi
        # desenhada para o GDI e sai limpa; a Montserrat ali sairia falhada.
        self.log.tag_configure(
            "secao", font=("Segoe UI Semibold", 9), foreground=GRAFITE,
            spacing1=px(8), spacing3=px(4),
        )
        self.log.tag_configure("fio", foreground=PRATA)
        self.log.tag_configure("ok", foreground=OK)
        self.log.tag_configure("ruim", foreground=RUIM)
        self.log.tag_configure("aviso", foreground=NEUTRA)
        self.log.tag_configure("vazio", foreground=FRACA, font=("Segoe UI", 9))
        self.log.insert("end", "O que o robô fizer aparece aqui, cliente por cliente.", "vazio")
        self.log.configure(state="disabled")

        self._janela_andamento = self.pe.create_window(0, 0, window=caixa, anchor="nw")

    # ------------------------------------------------------- arranjo

    def _agendar_arrumar(self) -> None:
        """
        Junta os <Configure> de um arrasto num arranjo so.

        Cada cartao, a lona e o andamento disparam o seu durante um unico
        redimensionamento. Sem adiar, os cartoes seriam redesenhados dezenas de
        vezes por arrasto e a janela engasgaria.
        """
        if self._arrumar_agendado:
            return
        self._arrumar_agendado = self.after(40, self._arrumar)

    def _medidas(self) -> tuple[int, int]:
        """Margem e largura util dos cartoes - a mesma na lona e no andamento."""
        largura = max(self.lona.winfo_width(), 1)
        margem = self.px(36)
        return margem, max(self.px(300), min(largura - 2 * margem, self.px(1180)))

    def _arrumar(self) -> None:
        self._arrumar_agendado = None
        lona = self.lona
        largura, altura = lona.winfo_width(), lona.winfo_height()
        if largura < 50 or not self._cartoes:
            return
        px = self.px
        margem, util = self._medidas()
        vao, folga = px(16), px(22)

        c = self._cartoes
        # Os dois primeiros passos sao curtos: lado a lado, eles cabem numa
        # linha e o botao de abrir sobe para dentro da tela sem rolar.
        linhas = [[c[0], c[1]], [c[2]], [c[3]]] if util >= px(860) else [[x] for x in c]

        for caixa in Caixa.todas:
            try:
                caixa.seguir_conteudo()
            except tk.TclError:
                pass

        # O texto do topo a direita termina onde terminam os cartoes.
        self._apoio_topo.pack_configure(padx=(0, max(margem, largura - margem - util)))

        y = px(22)
        for linha in linhas:
            largura_cartao = (util - vao * (len(linha) - 1)) // len(linha)
            # O texto do cartao comeca depois do selo (42) e do vao (16).
            texto_cabe = largura_cartao - 2 * folga - px(58)
            for cartao in linha:
                lona.itemconfigure(cartao["janela"], width=largura_cartao - 2 * folga)
                cartao["texto_cabe"] = texto_cabe
                for rotulo in cartao["quebrar"]:
                    rotulo.configure(wraplength=max(px(120), texto_cabe))
            lona.update_idletasks()
            alto = max(cartao["interior"].winfo_reqheight() for cartao in linha) + 2 * folga
            x = margem
            for cartao in linha:
                lona.coords(cartao["janela"], x + folga, y + folga)
                lona.delete(cartao["tag"])
                cartao["imagem"] = desenhar(
                    lona, x, y, largura_cartao, alto, px(14), SUPERFICIE, LINHA,
                    tags=(cartao["tag"],),
                )
                cartao["y"] = y
                x += largura_cartao + vao
            y += alto + vao

        # Termina no pe do ultimo cartao: o vao dele ja separa do andamento.
        # Folga a mais aqui fazia a barra de rolagem aparecer sem ter o que rolar.
        self._altura_conteudo = y - vao + px(2)
        lona.configure(scrollregion=(0, 0, largura, max(self._altura_conteudo, altura)))
        # Ordem das camadas: favo, marca d'agua, cartoes. Os cartoes cobrem a
        # marca d'agua onde passam por cima dela, como na agenda.
        lona.tag_lower("marca")
        lona.tag_lower("textura")
        self._fixar_fundo()
        self._arrumar_andamento()
        self._agendar_passos()

    def _ao_rolar(self, primeiro: str, ultimo: str) -> None:
        """Barra de rolagem so quando ha o que rolar; o fundo fica parado."""
        self.rolagem.set(primeiro, ultimo)
        precisa = float(primeiro) > 0.0 or float(ultimo) < 1.0
        if precisa and not self.rolagem.winfo_ismapped():
            self.rolagem.pack(side="right", fill="y", before=self.lona)
        elif not precisa and self.rolagem.winfo_ismapped():
            self.rolagem.pack_forget()
        self._fixar_fundo()

    def _fixar_fundo(self) -> None:
        """
        Favo e marca d'agua presos a JANELA, nao ao conteudo que rola.

        A lona e o andamento sao dois canvas, um em cima do outro, e cada um
        desenha o mesmo favo e a mesma marca deslocados pela altura da lona:
        o fundo atravessa a emenda sem degrau.
        """
        lona, pe = self.lona, self.pe
        topo = lona.canvasy(0)
        largura = lona.winfo_width()
        alto_lona, alto_pe = lona.winfo_height(), pe.winfo_height()
        canto_x = largura + self.px(90)
        canto_y = alto_lona + alto_pe + self.px(70)
        lona.coords("textura", 0, topo)
        lona.coords("marca", canto_x, topo + canto_y)
        pe.coords("textura", 0, -alto_lona)
        pe.coords("marca", canto_x, canto_y - alto_lona)

    def _rolagem_do_log(self, barra: ttk.Scrollbar, primeiro: str, ultimo: str) -> None:
        """A barra do andamento so aparece quando o texto passa da caixa."""
        barra.set(primeiro, ultimo)
        precisa = float(primeiro) > 0.0 or float(ultimo) < 1.0
        if precisa and not barra.winfo_ismapped():
            barra.pack(side="right", fill="y", padx=(self.px(8), 0), before=self.log)
        elif not precisa and barra.winfo_ismapped():
            barra.pack_forget()

    def _arrumar_andamento(self) -> None:
        px = self.px
        pe = self.pe
        largura, altura = pe.winfo_width(), pe.winfo_height()
        if largura < 50:
            return
        margem, util = self._medidas()
        y, alto = px(2), altura - px(2) - px(20)
        folga_x, folga_y = px(22), px(16)
        pe.delete("caixa")
        self._imagem_andamento = desenhar(
            pe, margem, y, util, alto, px(14), SUPERFICIE, LINHA, tags=("caixa",),
        )
        pe.tag_lower("caixa")
        pe.tag_lower("marca")
        pe.tag_lower("textura")
        pe.coords(self._janela_andamento, margem + folga_x, y + folga_y)
        pe.itemconfigure(
            self._janela_andamento, width=util - 2 * folga_x, height=alto - 2 * folga_y,
        )

    # ------------------------------------------------------- passos

    def _rolar_corpo(self, evento) -> None:
        """Roda do mouse. Sobre o andamento, ele mesmo rola; no resto, o corpo."""
        alvo = self.winfo_containing(evento.x_root, evento.y_root)
        if alvo is None:
            return
        caminho = str(alvo)
        if caminho.startswith(str(self.pe)):
            return  # o Text do andamento ja rolou pela propria classe
        if not caminho.startswith(str(self.lona)):
            return
        if not self.rolagem.winfo_ismapped():
            return
        try:
            self.lona.yview_scroll(int(-evento.delta / 120), "units")
        except tk.TclError:
            pass

    def _agendar_passos(self) -> None:
        """Adia o redesenho dos passos para o proximo respiro do Tk."""
        if self._passos_agendados:
            return
        self._passos_agendados = self.after(60, self._atualizar_passos)

    def _estado_dos_passos(self) -> list[str]:
        """
        Em que pe esta cada passo: feito, agora ou pendente.

        "agora" e sempre o PRIMEIRO passo em aberto - so um por vez. E o que
        responde a pergunta de quem abre a janela no meio do expediente: "e
        daqui, o que falta?".
        """
        feitos = [
            bool(self.campo_atendente.get().strip()),
            self.planilha is not None,
            bool(self.ambiente_ok),
            bool(self.rodando),
        ]
        estados: list[str] = []
        ja_marcou_o_agora = False
        for feito in feitos:
            if feito:
                estados.append("feito")
            elif not ja_marcou_o_agora:
                estados.append("agora")
                ja_marcou_o_agora = True
            else:
                estados.append("pendente")
        return estados

    def _atualizar_passos(self) -> None:
        self._passos_agendados = None
        try:
            estados = self._estado_dos_passos()
            for item, cartao, estado in zip(self._itens_lado, self._cartoes, estados):
                item.estado(estado)
                cartao["selo"].estado(estado)
            if self.rodando:
                self._acender("robo", LADO_VIVO, "Robô trabalhando")
            else:
                self._acender("robo", LADO_ROTULO, "Robô parado")
            if self.ambiente_ok:
                self._acender("imanager", LADO_VIVO, "i-Manager conferido")
            else:
                self._acender("imanager", LADO_ROTULO, "i-Manager não conferido")
        except tk.TclError:
            pass

    def _ir_para_passo(self, numero: int) -> None:
        """Rola ate o cartao do passo. A barra lateral tambem serve de atalho."""
        try:
            cartao = self._cartoes[numero - 1]
            total = max(getattr(self, "_altura_conteudo", 1), self.lona.winfo_height())
            self.lona.yview_moveto(max(0.0, cartao["y"] - self.px(20)) / total)
            if numero == 1:
                self.campo_atendente.focus_set()
        except (tk.TclError, IndexError, ZeroDivisionError):
            pass

    # -------------------------------------------------------- preferencias

    def _carregar_preferencias(self) -> None:
        try:
            dados = json.loads(ARQUIVO_PREFERENCIAS.read_text(encoding="utf-8"))
        except Exception:
            self._agendar_passos()
            return
        self.campo_atendente.insert(0, dados.get("atendente", ""))
        self.quantidade.set(str(dados.get("quantidade", 20)))
        self._agendar_passos()

    def _salvar_preferencias(self) -> None:
        try:
            ARQUIVO_PREFERENCIAS.parent.mkdir(parents=True, exist_ok=True)
            ARQUIVO_PREFERENCIAS.write_text(
                json.dumps(
                    {
                        "atendente": self.campo_atendente.get().strip(),
                        "quantidade": self.quantidade.get(),
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
        except Exception:
            pass

    # ---------------------------------------------------------------- acoes

    def _escolher(self) -> None:
        caminho = filedialog.askopenfilename(
            title="Escolha a planilha do mes",
            filetypes=[("Planilhas", "*.xlsx *.xlsm *.csv"), ("Todos", "*.*")],
        )
        if not caminho:
            return
        self.planilha = Path(caminho)
        self.rotulo_planilha.configure(text=self.planilha.name, foreground=GRAFITE, peso="semi")
        self._agendar_passos()
        self._escrever_log(f"Planilha escolhida: {self.planilha}\n")
        # Tudo que a outra linha de execucao precisa vai por argumento: a
        # atendente pode trocar a planilha ou o nome enquanto ela trabalha.
        threading.Thread(
            target=self._conferir_planilha,
            args=(self.planilha, self.campo_atendente.get().strip()), daemon=True,
        ).start()

    def _conferir_planilha(self, planilha: Path, atendente: str) -> None:
        """Le a planilha e mostra quantos entram - sem tocar no i-Manager."""
        self._barra("conferindo a planilha...")
        self._rodar_script(
            ["conferir.py", str(planilha), "--amostra", "1", "--atendente", atendente],
            titulo="Conferindo a planilha", saida="conferencia.log",
        )
        self._barra("")

    def _conferir(self) -> None:
        self.botao_conferir.configure(state="disabled")
        threading.Thread(target=self._conferir_ambiente, daemon=True).start()

    def _conferir_ambiente(self) -> None:
        """Confere o i-Manager e diz, em portugues claro, o que corrigir."""
        self._barra("conferindo o i-Manager...")
        problemas: list[str] = []
        avisos: list[str] = []
        # Um estado por condicao da lista do passo 3, na mesma ordem: sessao,
        # Atendimento, Filtro, janela de aviso. None = nao deu para saber.
        itens: list[str | None] = [None, None, None, None]
        try:
            sys.path.insert(0, str(PASTA))
            import importlib

            import config as cfg
            import ui as iu

            importlib.reload(iu)

            sessoes = iu.sessoes_abertas()
            if sessoes == 0:
                problemas.append("O i-Manager não está aberto. Abra o sistema.")
                itens[0] = "ruim"
            elif sessoes > 1:
                problemas.append(
                    f"Há {sessoes} sessões do i-Manager abertas. Feche todas menos uma."
                )
                itens[0] = "ruim"

            caixas = iu.dialogos_abertos()
            if caixas:
                problemas.append(
                    "Há uma janela de aviso aberta no i-Manager: "
                    f'"{caixas[0][1][:70]}". Responda antes de rodar.'
                )
                itens[3] = "ruim"
            elif sessoes:
                itens[3] = "ok"

            if sessoes == 1 and not caixas:
                repetidas = [n for n in cfg.JANELAS if len(iu.telas(n)) > 1]
                if repetidas:
                    problemas.append(
                        "Há telas repetidas abertas. Feche as sobrando e deixe só uma de cada."
                    )
                itens[0] = "ruim" if repetidas else "ok"

                atendimento = iu.telas("atendimento")
                if not atendimento:
                    avisos.append(
                        "A tela de Atendimento não está aberta. Abra-a antes de rodar."
                    )
                    itens[1] = "aviso"
                else:
                    itens[1] = "ok"
                    filtro = iu.mapa_de_campos(atendimento[0].handle).get(
                        cfg.ATENDIMENTO["filtro_rotulo"], ""
                    ).strip()
                    if cfg.FILTRO_ESPERADO.upper() not in iu.normalizar(filtro):
                        problemas.append(
                            f'O filtro da busca está em "{filtro}". '
                            'Mude para "Contrato" no campo Filtro da tela de Atendimento.'
                        )
                        itens[2] = "ruim"
                    else:
                        itens[2] = "ok"
        except Exception as erro:
            problemas.append(f"Não consegui conferir: {erro}")

        self.after(0, lambda: self._mostrar_ambiente(problemas, avisos, itens))
        self._barra("")

    def _mostrar_ambiente(self, problemas: list[str], avisos: list[str],
                          itens: list[str | None]) -> None:
        self.botao_conferir.configure(state="normal")
        for indice, estado in enumerate(itens):
            self._marcar_item(indice, estado)

        if problemas:
            self.rotulo_ambiente.configure(text="corrija antes de rodar", foreground=RUIM)
        elif avisos:
            self.rotulo_ambiente.configure(text="pode rodar, com um aviso", foreground=AVISO)
        else:
            self.rotulo_ambiente.configure(text="tudo certo", foreground=OK)

        painel = self.painel_ambiente
        for filho in painel.winfo_children():
            filho.destroy()
        cabe = max(self.px(200), self._cartoes[2].get("texto_cabe", self.px(600)) - self.px(40))
        # O sinal vai separado, na Segoe UI Symbol: a Montserrat nao tem o
        # "✕" e o desenharia como um quadradinho vazio.
        for sinal, cor, itens_texto in (("✕", RUIM, problemas), ("!", AVISO, avisos)):
            for item in itens_texto:
                linha = tk.Frame(painel, bg=PAPEL_ALTO)
                linha.pack(anchor="w", fill="x", pady=(0, self.px(4)))
                Rotulo(linha, sinal, peso="simbolo", tamanho=9, cor=cor,
                       fundo=PAPEL_ALTO).pack(side="left", anchor="n", padx=(0, self.px(10)))
                Rotulo(linha, item, peso="media", tamanho=9, cor=cor, fundo=PAPEL_ALTO,
                       largura_max=cabe).pack(side="left", anchor="n")
        linhas = len(problemas) + len(avisos)

        if linhas and not self.caixa_ambiente.winfo_ismapped():
            self.caixa_ambiente.pack(fill="x", pady=(self.px(14), 0))
        elif not linhas and self.caixa_ambiente.winfo_ismapped():
            self.caixa_ambiente.pack_forget()
        self.ambiente_ok = not problemas
        self._agendar_passos()
        self._agendar_arrumar()

    def _abrir(self) -> None:
        atendente = self.campo_atendente.get().strip()
        if not atendente:
            messagebox.showwarning("Falta o atendente", "Preencha quem está abrindo.")
            return
        if not self.planilha:
            messagebox.showwarning("Falta a planilha", "Escolha a planilha do mês.")
            return
        if not self.ambiente_ok:
            if not messagebox.askyesno(
                "Ambiente não conferido",
                "Você ainda não conferiu o i-Manager, ou havia algo a corrigir.\n\n"
                "Quer rodar assim mesmo?",
            ):
                return

        try:
            import registro

            ja_rodando = registro.ocupado()
        except Exception:
            ja_rodando = False
        if ja_rodando:
            messagebox.showwarning(
                "Já tem um robô rodando",
                "Já tem um robô abrindo renovações neste computador.\n\n"
                "Espere ele terminar, ou pare com Ctrl+Alt+P.",
            )
            return

        quantos = self.quantidade.get().strip() or "20"
        if not messagebox.askyesno(
            "Confirmar",
            f"Vou abrir histórico e ordem de serviço DE VERDADE,\n"
            f"para até {quantos} cliente(s) de {atendente}.\n\nConfirma?",
        ):
            return

        self._salvar_preferencias()
        for sobra in ("parar.txt", "fim.json"):
            try:
                (PASTA / sobra).unlink(missing_ok=True)
            except OSError:
                pass
        self.rodando = True
        self._agendar_passos()
        self.parada_pedida = False
        self.botao_abrir.configure(state="disabled")
        self.botao_parar.configure(state="normal", text="Parar")
        self._escrever_log(
            "\n>>> Enquanto o robô roda, a tela é dele. Para interromper:\n"
            ">>>   Ctrl+Alt+P  termina o cliente atual e para   (1 bipe)\n"
            ">>>   Ctrl+Alt+X  para agora, no meio              (3 bipes)\n\n"
        )
        threading.Thread(
            target=self._executar_robo, args=(self.planilha, atendente, quantos), daemon=True
        ).start()

    def _executar_robo(self, planilha: Path, atendente: str, quantos: str) -> None:
        fim: dict = {}
        saiu = None
        try:
            self._barra("abrindo renovações...")
            self._rodar_script(
                [
                    "robo.py", str(planilha), "--valendo", "--sim",
                    "--detalhado", "--limite", quantos, "--atendente", atendente,
                ],
                titulo="Abrindo as renovações", saida="rodada.log",
            )
            try:
                fim = json.loads((PASTA / "fim.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                fim = {}
            saiu = self._rodar_script(
                ["resultado.py", str(planilha)], titulo="Planilha de resultado",
                saida="resultado.log",
            )
        finally:
            self.after(0, lambda: self._terminou(fim, saiu == 0))

    def _terminou(self, fim: dict, tem_resultado: bool) -> None:
        self.rodando = False
        self._agendar_passos()
        self.parada_pedida = False
        self.botao_abrir.configure(state="normal")
        self.botao_parar.configure(state="disabled", text="Parar")
        (PASTA / "parar.txt").unlink(missing_ok=True)
        self._barra("")
        # O desfecho e o que o robo escreveu no fim.json. Sem ele, o robo morreu
        # sem conseguir dizer nada, e isso tambem tem de aparecer.
        texto = fim.get("mensagem") or (
            "O robô fechou sem dizer o motivo. Confira no i-Manager o último cliente "
            "que aparece no andamento e avise o Caio."
        )
        if fim.get("o_que_fazer"):
            texto += "\n\n" + fim["o_que_fazer"]
        if tem_resultado:
            texto += (
                '\n\nA planilha com "RESULTADO" no nome está na mesma pasta da original.'
            )
        if fim and not fim.get("problema"):
            messagebox.showinfo(
                "Terminou" if fim.get("codigo") == "concluido" else "O robô parou", texto)
        else:
            messagebox.showwarning("O robô parou", texto)

    def _parar(self) -> None:
        # O robo le este arquivo; a palavra "agora" dentro dele vale como
        # emergencia. E o mesmo caminho das teclas Ctrl+Alt+P / Ctrl+Alt+X,
        # para quem conseguir alcancar o botao.
        if getattr(self, "parada_pedida", False):
            (PASTA / "parar.txt").write_text("agora", encoding="utf-8")
            self.botao_parar.configure(state="disabled", text="Parar")
            self._escrever_log(
                "\n>>> PARADA DE EMERGÊNCIA. O robô larga a tela no próximo passo.\n"
                ">>> O cliente atual pode ficar pela metade: confira no sistema.\n\n"
            )
            self._barra("parando agora...")
            return

        (PASTA / "parar.txt").write_text("parar", encoding="utf-8")
        self.parada_pedida = True
        self.botao_parar.configure(text="Parar agora")
        self._escrever_log(
            "\n>>> Parada pedida. O robô termina o cliente atual e encerra.\n"
            ">>> Ninguém fica pela metade.\n"
            ">>> Se precisar abortar no meio: Ctrl+Alt+X, ou clique de novo.\n\n"
        )
        self._barra("parando após o cliente atual...")

    # -------------------------------------------------------------- apoio

    def _rodar_script(self, argumentos: list[str], titulo: str, saida: str) -> int | None:
        """
        Roda um script e mostra a saida dele. Devolve o codigo de saida.

        A saida vai para um ARQUIVO, e nao para um cano ligado a esta janela:
        com cano, fechar a janela fazia o proximo print do robo estourar, no
        meio de um cliente. Aqui a janela so le o arquivo enquanto ele cresce.
        """
        # O "§" no comeco da linha vira titulo de secao no andamento.
        self._escrever_log(f"\n§{titulo}\n")
        comando = [python_do_sistema(), "-u"] + argumentos
        criacao = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        ambiente = {**os.environ, "PYTHONIOENCODING": "utf-8:replace"}
        arquivo = PASTA / saida
        try:
            with arquivo.open("wb") as destino:
                processo = subprocess.Popen(
                    comando, cwd=str(PASTA), stdin=subprocess.DEVNULL, stdout=destino,
                    stderr=subprocess.STDOUT, env=ambiente, creationflags=criacao,
                )
        except Exception as erro:
            self._escrever_log(f"Não consegui iniciar: {erro}\n")
            return None

        resto = b""
        with arquivo.open("rb") as leitura:
            while True:
                acabou = processo.poll() is not None  # antes de ler: nao perde o fim
                *linhas, resto = (resto + leitura.read()).split(b"\n")
                for linha in linhas:
                    self.fila_saida.put(linha.decode("utf-8", "replace").rstrip("\r") + "\n")
                if acabou:
                    break
                time.sleep(0.15)
        if resto:
            self.fila_saida.put(resto.decode("utf-8", "replace") + "\n")
        return processo.returncode

    def _escrever_log(self, texto: str) -> None:
        self.fila_saida.put(texto)

    def _drenar_saida(self) -> None:
        """Leva o que os scripts imprimem para a tela, sem travar a janela."""
        try:
            while True:
                self._inserir_no_log(self.fila_saida.get_nowait())
        except queue.Empty:
            pass
        self.after(120, self._drenar_saida)

    def _inserir_no_log(self, texto: str) -> None:
        """Escreve no andamento, com a cor do desfecho de cada linha."""
        log = self.log
        log.configure(state="normal")
        if self._log_vazio:
            log.delete("1.0", "end")
            self._log_vazio = False
            texto = texto.lstrip("\n")
        for linha in texto.splitlines(keepends=True):
            corpo = linha.rstrip("\n")
            limpo = corpo.strip()
            if limpo.startswith("§"):
                log.insert("end", limpo[1:].strip() + "\n", "secao")
                continue
            marca = limpo.upper()
            if limpo and set(limpo) <= set("=-"):
                tag = ("fio",)
            elif limpo.startswith(">>>"):
                tag = ("aviso",)
            elif "=> ABERTO" in marca or marca.startswith("ABERTO"):
                tag = ("ok",)
            elif any(m in marca for m in ("ERRO", "INTERROMPIDO", "NAO ENCONTRADO", "=> CONFERIR")):
                tag = ("ruim",)
            else:
                tag = ()
            log.insert("end", linha, tag)
        log.see("end")
        log.configure(state="disabled")

    def _barra(self, texto: str) -> None:
        self.after(0, lambda: self.barra.configure(text=texto))

    def _ao_fechar(self) -> None:
        if self.rodando:
            if not messagebox.askyesno(
                "Ainda rodando",
                "O robô está abrindo renovações, e continua mesmo com a janela fechada. "
                "Para parar, use Ctrl+Alt+P.\n\n"
                "Fechando agora, o aviso do fim não aparece e a planilha de resultado "
                "não é montada. Quer mesmo fechar?",
            ):
                return
        else:
            (PASTA / "parar.txt").unlink(missing_ok=True)
        self.destroy()


def ativar_nitidez() -> None:
    """
    Diz ao Windows que esta janela desenha na resolucao real do monitor.

    Sem isto, num monitor com escala (o desta maquina esta em 125%) o Windows
    deixa o Tk desenhar em 900 pixels e depois ESTICA o bitmap pronto para
    1125. Texto esticado por bitmap nao e redesenhado maior - e BORRADO maior,
    e e exatamente esse o aspecto craquelado das letras e dos fios de 1px.

    Marcado como ciente, o Tk desenha direto no pixel do monitor e as letras
    saem nitidas. Em troca, todo tamanho em pixel passa a ser pixel de
    verdade: por isso a janela mede tudo por self.px() daqui para a frente.
    """
    import ctypes

    try:
        # 1 = ciente do DPI do sistema. Serve para a janela inteira e nao
        # exige lidar com troca de monitor no meio da execucao.
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
        return
    except Exception:
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()  # Windows mais antigo
    except Exception:
        pass


# Ligado pelo abrir_janela.py na primeira abertura depois de uma atualizacao: ali
# a falha tem conserto (voltar a versao anterior), entao nao cabe aviso na tela.
EM_PROVA = False


def main() -> int:
    """
    Abre a janela, e se algo estourar na inicializacao, MOSTRA o erro.

    Sem isso a falha e muda: o RENOVACAO.bat chama o pythonw.exe, que roda sem
    console, entao qualquer excecao de partida some sem deixar rastro e o
    usuario so ve "nao abre". O erro vai para a tela e para erro.txt.
    """
    try:
        ativar_nitidez()  # antes de existir qualquer janela
        registrar_fontes()  # antes do Tk listar as familias
        Aplicacao().mainloop()
        return 0
    except Exception:
        import traceback

        detalhe = traceback.format_exc()
        try:
            (PASTA / "erro.txt").write_text(detalhe, encoding="utf-8")
        except Exception:
            pass
        if EM_PROVA:
            raise

        try:
            aviso = tk.Tk()
            aviso.withdraw()
            messagebox.showerror(
                "Não consegui abrir",
                "A janela falhou ao iniciar.\n\n"
                f"{detalhe.strip().splitlines()[-1]}\n\n"
                "O erro completo foi salvo em erro.txt, na mesma pasta.\n"
                "Mande esse arquivo para o Caio.",
            )
            aviso.destroy()
        except Exception:
            print(detalhe)
        return 1


if __name__ == "__main__":
    sys.exit(main())
