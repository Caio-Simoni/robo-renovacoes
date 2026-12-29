# -*- coding: utf-8 -*-
"""
A planilha para continuar de onde o robo parou.

Quando a rodada acaba antes da lista, sai "<planilha> - CONTINUAR.xlsx" ao lado
da original: as mesmas colunas, so com quem ainda falta. A atendente escolhe
essa e segue, sem ter de descobrir onde parou.

A original nunca e alterada. E a planilha nova so vale depois de reaberta pelo
mesmo leitor do robo e conferida contrato por contrato: se nao bater, ela e
apagada e quem chamou fica sabendo.
"""

from __future__ import annotations

import datetime as dt
import io
import re
from pathlib import Path

import planilha as pl
import registro

SUFIXO = " - CONTINUAR"
TENTATIVAS = 50


class NaoDeu(Exception):
    """Nao foi possivel montar a planilha de continuacao."""


def _candidatos(origem: Path):
    """Os nomes possiveis, em ordem. CONTINUAR de uma CONTINUAR nao empilha."""
    base = re.sub(rf"(?:{re.escape(SUFIXO)}(?: \d+)?)+$", "", origem.stem, flags=re.I)
    for numero in range(1, TENTATIVAS + 1):
        final = "" if numero == 1 else f" {numero}"
        yield origem.with_name(f"{base}{SUFIXO}{final}.xlsx")


def _montar(titulo_da_aba: str, titulos: list, linhas: list[list]) -> bytes:
    from openpyxl import Workbook
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter

    livro = Workbook()
    aba = livro.active
    aba.title = titulo_da_aba
    larguras: dict[int, int] = {}
    for numero, valores in enumerate([titulos, *linhas], start=1):
        for coluna, valor in enumerate(valores, start=1):
            if valor is None or valor == "":
                continue
            celula = aba.cell(row=numero, column=coluna)
            if isinstance(valor, str):
                celula.value = ILLEGAL_CHARACTERS_RE.sub("", valor)
                celula.data_type = "s"  # texto que comeca com "=" continua texto
            else:
                celula.value = valor
                if isinstance(valor, (dt.datetime, dt.date)):
                    celula.number_format = "DD/MM/YYYY"
            tamanho = 10 if isinstance(valor, (dt.datetime, dt.date)) else len(str(valor))
            larguras[coluna] = max(larguras.get(coluna, 8), min(tamanho, 45))
            if numero == 1:
                celula.font = Font(bold=True)
    for coluna, largura in larguras.items():
        aba.column_dimensions[get_column_letter(coluna)].width = largura + 2
    aba.freeze_panes = "A2"
    memoria = io.BytesIO()
    livro.save(memoria)
    return memoria.getvalue()


def _criar(origem: Path, conteudo: bytes) -> Path:
    """
    Grava num nome que ainda nao existe.

    O "x" do open cria ou falha, nunca sobrescreve: uma CONTINUAR antiga, aberta
    ou nao no LibreOffice, fica como esta e a nova sai com numero.
    """
    ultimo: Exception | None = None
    for destino in _candidatos(origem):
        try:
            saida = open(destino, "xb")
        except FileExistsError:
            continue
        except OSError as erro:
            if destino.exists():
                continue  # presa por outro programa: tenta o proximo numero
            ultimo = erro
            break
        try:
            with saida:
                saida.write(conteudo)
            return destino
        except OSError as erro:
            destino.unlink(missing_ok=True)
            ultimo = erro
            break
    motivo = type(ultimo).__name__ if ultimo else "todos os nomes ocupados"
    raise NaoDeu(f"nao consegui gravar ao lado da original ({motivo})")


def gerar(origem: str | Path, faltam: list[pl.Renovacao]) -> tuple[Path, int]:
    """
    Cria a planilha com as linhas de `faltam`, na ordem pedida.

    Devolve (arquivo, quantos). Levanta NaoDeu, sem deixar nada para tras.
    """
    origem = Path(origem)
    try:
        linhas = pl.ler_linhas(origem)
        escolhidas = [linhas[item.linha - 1] for item in faltam]
        conteudo = _montar("Continuar", linhas[0], escolhidas)
    except Exception as erro:
        raise NaoDeu(f"{type(erro).__name__}: {erro}") from erro

    destino = _criar(origem, conteudo)
    try:
        lidos, _, _ = pl.carregar(destino)
        processar, _ = pl.filtrar(lidos)
        esperado = [registro.chave(item.contrato) for item in faltam]
        if [registro.chave(i.contrato) for i in processar] != esperado or len(lidos) != len(esperado):
            raise NaoDeu("a planilha criada nao ficou com os contratos esperados")
    except Exception as erro:
        destino.unlink(missing_ok=True)
        raise erro if isinstance(erro, NaoDeu) else NaoDeu(f"{type(erro).__name__}: {erro}") from erro
    return destino, len(faltam)
