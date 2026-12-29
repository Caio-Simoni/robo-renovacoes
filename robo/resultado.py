# -*- coding: utf-8 -*-
"""
Gera a planilha de resultado: o que o robo abriu e o que ficou de fora.

Pega a planilha original, cruza com o registro.csv e devolve uma copia com a
coluna "Aberto" preenchida mais tres colunas novas, para conferencia:

    Protocolo       - o numero do historico criado
    Observacao      - CONFERIR quando pode ter ficado algo pela metade

O que ja estava na planilha vale: linha marcada com SIM que o registro nao
conhece (aberta a mao, ou em outro computador) continua SIM, com o protocolo.

Uso:
    python resultado.py "planilha.xlsx"
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import config
import planilha as pl
import registro

REGISTRO = registro.ARQUIVO


def abrir_original(origem: Path):
    """O livro pronto para ser preenchido. CSV vira uma folha nova."""
    if origem.suffix.lower() in (".xlsx", ".xlsm"):
        return pl.abrir_livro(origem)

    from openpyxl import Workbook

    livro = Workbook()
    for linha in pl.ler_linhas(origem):
        livro.active.append(linha)
    return livro


def salvar(livro, destino: Path) -> Path:
    """Salva; se a RESULTADO anterior estiver aberta em outro programa, usa outro nome."""
    for numero in range(1, 21):
        tentativa = destino if numero == 1 else destino.with_name(
            f"{destino.stem} {numero}{destino.suffix}"
        )
        try:
            livro.save(tentativa)
            return tentativa
        except PermissionError:
            continue
    raise PermissionError(destino)


def main() -> int:
    parser = argparse.ArgumentParser(description="Monta a planilha de resultado.")
    parser.add_argument("planilha", help="a planilha original (.xlsx)")
    parser.add_argument("--saida", default=None, help="arquivo de saida")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    origem = Path(args.planilha)
    destino = Path(args.saida) if args.saida else origem.with_name(
        origem.stem + " - RESULTADO.xlsx"
    )

    try:
        situacoes = registro.situacoes(REGISTRO)
        livro = abrir_original(origem)
    except (FileNotFoundError, ValueError, registro.RegistroIlegivel, registro.RegistroTravado) as erro:
        print(f"ERRO: {erro}")
        return 1
    aba = livro.active

    cabecalhos = [str(c.value or "").strip() for c in aba[1]]
    mapa = pl.mapear_colunas(cabecalhos)
    if "contrato" not in mapa:
        print(f"ERRO: nao achei a coluna de contrato. Cabecalhos: {cabecalhos}")
        return 1

    col_contrato = mapa["contrato"] + 1
    col_aberto = (mapa["aberto"] + 1) if "aberto" in mapa else None

    # Preenche as colunas que a planilha ja tem (PROTOCOLO, OBSERVACAO). So
    # cria coluna nova quando ela realmente nao existe - assim o arquivo
    # devolvido tem exatamente o mesmo formato do que foi enviado.
    col_protocolo = (mapa["protocolo"] + 1) if "protocolo" in mapa else None
    col_observacao = (mapa["observacao"] + 1) if "observacao" in mapa else None

    proxima = aba.max_column + 1
    if col_protocolo is None:
        col_protocolo = proxima
        aba.cell(row=1, column=col_protocolo, value="PROTOCOLO")
        proxima += 1
    if col_observacao is None:
        col_observacao = proxima
        aba.cell(row=1, column=col_observacao, value="OBSERVAÇÃO")

    abertos = nao_abertos = conferir = 0

    def celula(linha: int, coluna: int | None) -> str:
        return "" if coluna is None else str(aba.cell(row=linha, column=coluna).value or "").strip()

    for linha in range(2, aba.max_row + 1):
        contrato = registro.chave(aba.cell(row=linha, column=col_contrato).value)
        if not contrato:
            continue

        dados = situacoes.get(contrato)
        ja_era_sim = pl.normalizar(celula(linha, col_aberto)) == pl.normalizar(config.ABERTO_JA_FEITO)
        observacao = None  # None: nao mexe no que ja esta escrito

        if dados and dados.estado == registro.ABERTO:
            aberto = True
            observacao = "CONFERIR: houve ajuste manual no meio" if dados.correcao else ""
        elif dados and dados.estado:
            aberto = ja_era_sim
            observacao = "CONFERIR: a ordem de serviço pode já ter sido criada"
        elif ja_era_sim:
            aberto = True
        else:
            aberto = False
            if dados:
                observacao = "não aberto, refazer"
            elif not celula(linha, col_observacao):
                observacao = "não foi processado"

        abertos += aberto
        nao_abertos += not aberto
        conferir += bool(observacao and observacao.startswith("CONFERIR"))

        if col_aberto and not ja_era_sim:
            aba.cell(row=linha, column=col_aberto, value="SIM" if aberto else "NAO")
        if dados and dados.estado == registro.ABERTO and dados.protocolo:
            aba.cell(row=linha, column=col_protocolo, value=dados.protocolo)
        if observacao is not None:
            aba.cell(row=linha, column=col_observacao, value=observacao)

    try:
        destino = salvar(livro, destino)
    except OSError as erro:
        print(f"ERRO: nao consegui salvar {destino.name} nesta pasta ({type(erro).__name__}).")
        return 1

    print(f"Planilha gerada: {destino}")
    print(f"  abertas .................. {abertos}")
    print(f"  nao abertas .............. {nao_abertos}")
    print(f"  marcadas para conferir ... {conferir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
