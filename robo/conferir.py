# -*- coding: utf-8 -*-
"""
Ensaio da planilha: mostra o que o robo FARIA, sem abrir o INTERFOCUS.

Nao toca no sistema. Serve para conferir, antes de qualquer clique:
  - se as colunas da planilha foram entendidas corretamente;
  - quantos clientes entram e quantos sao pulados (e por que);
  - o texto exato que iria para o historico e para a OS.

Uso:
    python conferir.py "Renovacoes Agosto 2026.xlsx"
    python conferir.py planilha.csv --amostra 10
    python conferir.py planilha.xlsx --atendente "ANA TESTE"
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import config
import planilha as pl


def main() -> int:
    parser = argparse.ArgumentParser(description="Confere a planilha de renovacoes (nao abre o INTERFOCUS).")
    parser.add_argument("planilha", help="caminho do .xlsx ou .csv")
    parser.add_argument("--amostra", type=int, default=3, help="quantos exemplos mostrar (padrao 3)")
    parser.add_argument("--mes", default=None, help='mes da previsao, ex.: "AGOSTO 2026"')
    parser.add_argument(
        "--atendente", default=None,
        help="conta so as linhas deste responsavel (vazio conta todos; padrao: o de config.py)",
    )
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        # Sem isto a saida vai na tabela do Windows, e um nome com letra fora
        # dela derruba o programa no print.
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    if args.mes:
        config.MES_PREVISAO = args.mes.strip().upper()
    if args.atendente is not None:
        config.RESPONSAVEL = args.atendente.strip() or None

    try:
        renovacoes, mapa, cabecalhos = pl.carregar(args.planilha)
    except (FileNotFoundError, ValueError) as erro:
        print(f"ERRO: {erro}")
        return 1

    print("=" * 78)
    print(f"PLANILHA: {Path(args.planilha).name}")
    print("=" * 78)

    print("\nCOLUNAS RECONHECIDAS")
    for campo in pl.COLUNAS:
        indice = mapa.get(campo)
        if indice is None:
            print(f"  {campo:<20} -> (nao encontrada)")
        else:
            print(f"  {campo:<20} -> coluna {indice + 1}: {cabecalhos[indice]!r}")

    nao_usadas = [c for i, c in enumerate(cabecalhos) if i not in mapa.values() and c]
    if nao_usadas:
        print(f"\n  Colunas ignoradas: {', '.join(nao_usadas)}")

    processar, pulados = pl.filtrar(renovacoes)

    print("\n" + "=" * 78)
    print("RESUMO")
    print("=" * 78)
    print(f"  Linhas lidas .............. {len(renovacoes)}")
    print(f"  Seriam abertas ............ {len(processar)}")
    print(f"  Puladas pela planilha ..... {len(pulados)}")
    print()
    print("  Obs: as exclusoes por historico ja existente (renovacao, aceite de")
    print("  contrato, carta de renovacao, reajuste) so podem ser verificadas")
    print("  dentro do INTERFOCUS - nao aparecem nesta conferencia.")

    if pulados:
        print("\n" + "=" * 78)
        print("PULADOS")
        print("=" * 78)
        motivos: dict[str, int] = {}
        for item, motivo in pulados:
            motivos[motivo] = motivos.get(motivo, 0) + 1
        for motivo, quantidade in sorted(motivos.items(), key=lambda x: -x[1]):
            print(f"  {quantidade:>4}x  {motivo}")

    if processar:
        print("\n" + "=" * 78)
        print(f"EXEMPLO DO QUE SERIA PREENCHIDO (primeiros {min(args.amostra, len(processar))})")
        print("=" * 78)
        for item in processar[: args.amostra]:
            print(f"\n--- linha {item.linha} | contrato {item.contrato} | {item.nome}")
            print("  HISTORICO")
            print(f"    Grupo ......... {config.GRUPO}")
            print(f"    Assunto ....... {config.ASSUNTO}")
            print(f"    Contato ....... {config.CONTATO}")
            print(f"    Situacao ...... {config.SITUACAO}")
            print(f"    Contrato ...... {item.contrato}")
            print("    Texto:")
            for linha in item.texto.splitlines():
                print(f"      | {linha}")
            print("  ORDEM DE SERVICO")
            print(f"    Acao .......... {config.OS_ACAO}")
            print(f"    Servico ....... {config.OS_SERVICO}")
            print(f"    Equipe ........ {config.OS_EQUIPE}")
            print("    Agendamento ... data de hoje (da abertura)")
            print("    Observacoes ... mesmo texto do historico")

    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
