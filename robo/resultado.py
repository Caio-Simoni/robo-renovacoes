# -*- coding: utf-8 -*-
"""
Gera a planilha de resultado: o que o robo abriu e o que ficou de fora.

Pega a planilha original, cruza com o registro.csv e devolve uma copia com a
coluna "Aberto" preenchida mais tres colunas novas, para conferencia:

    Protocolo       - o numero do historico criado
    Status robo     - ABERTO / NAO ABERTO
    Observacao      - CONFERIR quando houve intervencao manual no meio

Uso:
    python resultado.py "planilha.xlsx"
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from pathlib import Path

import planilha as pl

REGISTRO = Path(__file__).parent / "registro.csv"

# Linhas do registro que indicam intervencao humana no meio do processo.
MARCAS_DE_CORRECAO = ("a mao", "manualmente", "correcao", "conferido pelo")


def so_numeros(valor: str) -> str:
    return "".join(c for c in str(valor) if c.isdigit()).lstrip("0")


def ler_registro() -> dict[str, dict]:
    """Consolida o registro por contrato, guardando o desfecho final."""
    if not REGISTRO.exists():
        return {}

    por_contrato: dict[str, dict] = {}
    with open(REGISTRO, encoding="utf-8", newline="") as arquivo:
        for linha in csv.DictReader(arquivo):
            contrato = so_numeros(linha.get("contrato", ""))
            if not contrato:
                continue
            dados = por_contrato.setdefault(
                contrato, {"aberto": False, "protocolo": "", "correcao": False, "erros": 0}
            )

            resultado = (linha.get("resultado") or "").strip()
            detalhe = (linha.get("detalhe") or "").strip()

            if resultado == "ABERTO":
                dados["aberto"] = True
                achado = re.search(r"\b(2\d{13})\b", detalhe)
                if achado:
                    dados["protocolo"] = achado.group(1)
                if any(m in detalhe.lower() for m in MARCAS_DE_CORRECAO):
                    dados["correcao"] = True
            elif resultado in ("ERRO", "NAO ENCONTRADO", "CONFERIR", "INTERROMPIDO"):
                dados["erros"] += 1

    return por_contrato


def main() -> int:
    parser = argparse.ArgumentParser(description="Monta a planilha de resultado.")
    parser.add_argument("planilha", help="a planilha original (.xlsx)")
    parser.add_argument("--saida", default=None, help="arquivo de saida")
    args = parser.parse_args()

    from openpyxl import load_workbook

    origem = Path(args.planilha)
    destino = Path(args.saida) if args.saida else origem.with_name(
        origem.stem + " - RESULTADO.xlsx"
    )

    registro = ler_registro()

    livro = load_workbook(origem)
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

    for linha in range(2, aba.max_row + 1):
        contrato = so_numeros(aba.cell(row=linha, column=col_contrato).value or "")
        if not contrato:
            continue

        dados = registro.get(contrato, {})
        aberto = bool(dados.get("aberto"))

        if aberto:
            abertos += 1
            observacao = ""
            if dados.get("correcao"):
                observacao = "CONFERIR - houve ajuste manual no meio"
                conferir += 1
        else:
            nao_abertos += 1
            observacao = "nao aberto - refazer" if dados else "nao foi processado"

        if col_aberto:
            aba.cell(row=linha, column=col_aberto, value="SIM" if aberto else "NAO")

        aba.cell(row=linha, column=col_protocolo, value=dados.get("protocolo", ""))
        aba.cell(row=linha, column=col_observacao, value=observacao)

    livro.save(destino)

    print(f"Planilha gerada: {destino}")
    print(f"  abertas .................. {abertos}")
    print(f"  nao abertas .............. {nao_abertos}")
    print(f"  marcadas para conferir ... {conferir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
