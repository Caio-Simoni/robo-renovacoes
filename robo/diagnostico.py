# -*- coding: utf-8 -*-
"""
Diagnostico: o robo consegue achar as telas do i-Manager?

>>> SOMENTE LEITURA <<< Nao clica, nao digita, nao grava nada.

Serve para conferir, antes de qualquer automacao, se cada tela conhecida esta
sendo localizada pela classe da janela e se os campos esperados existem.

Uso:
    python diagnostico.py
"""

from __future__ import annotations

import sys

import config
import ui

# Campos que devem existir em cada tela, para valer como "mapeamento confere".
CAMPOS_ESPERADOS = {
    "atendimento": [("campo de busca", config.ATENDIMENTO["campo_busca"]),
                    ("botao Historico", config.ATENDIMENTO["btn_historico"])],
    "historico_lista": [("lista de historicos", config.HISTORICO_LISTA["lista"]),
                        ("botao Incluir Historico", config.HISTORICO_LISTA["btn_incluir_historico"]),
                        ("botao Assumir Historico", config.HISTORICO_LISTA["btn_assumir"])],
    "historico_form": [("grupo", config.HISTORICO["grupo"]),
                       ("assunto", config.HISTORICO["assunto"]),
                       ("texto", config.HISTORICO["texto"]),
                       ("botao Gravar", config.HISTORICO["btn_gravar"])],
    "os_lista": [("botao Incluir", config.ORDEM_SERVICO_LISTA["btn_incluir"])],
    "os_inclusao": [("servico", config.ORDEM_SERVICO_INCLUSAO["servico"]),
                    ("equipe", config.ORDEM_SERVICO_INCLUSAO["equipe"]),
                    ("agendamento", config.ORDEM_SERVICO_INCLUSAO["agendamento_data"]),
                    ("observacoes", config.ORDEM_SERVICO_INCLUSAO["observacoes"]),
                    ("botao Gravar", config.ORDEM_SERVICO_INCLUSAO["btn_gravar"])],
}


def main() -> int:
    print("=" * 70)
    print("DIAGNOSTICO DAS TELAS DO I-MANAGER (somente leitura)")
    print("=" * 70)

    try:
        quantidade = ui.sessoes_abertas()
    except Exception as erro:
        print(f"ERRO ao contar sessoes: {erro}")
        return 1

    print(f"\nSessoes do i-Manager abertas: {quantidade}")
    if quantidade == 0:
        print("  -> Abra o i-Manager e rode de novo.")
        return 1
    if quantidade > 1:
        print("  -> ATENCAO: para rodar o robo, deixe apenas UMA sessao aberta.")

    print("\nTELAS")
    achadas = 0
    duplicadas = []
    for nome in config.JANELAS:
        candidatas = ui.telas(nome)

        if not candidatas:
            print(f"  [ ] {nome:<18} nao esta aberta agora")
            continue

        if len(candidatas) > 1:
            duplicadas.append((nome, len(candidatas)))
            print(f"  [!] {nome:<18} {len(candidatas)} janelas abertas - o robo nao roda assim")
            continue

        jan = candidatas[0]
        achadas += 1
        try:
            titulo = jan.window_text()
        except Exception:
            titulo = "?"
        print(f"  [x] {nome:<18} achada: {titulo!r}")

        for rotulo, control_id in CAMPOS_ESPERADOS.get(nome, []):
            try:
                existe = jan.child_window(control_id=control_id).exists()
            except Exception:
                existe = False
            marca = "ok " if existe else "NAO"
            print(f"         {marca} {rotulo} (id {control_id})")

    print(f"\nTelas localizadas agora: {achadas} de {len(config.JANELAS)}")
    print("As que aparecem como 'nao esta aberta' so precisam existir no")
    print("momento em que o robo passar por elas - nao ha problema aqui.")

    if duplicadas:
        print("\nATENCAO - telas repetidas:")
        for nome, quantidade in duplicadas:
            print(f"  {nome}: {quantidade} janelas iguais abertas")
        print("  Feche as sobrando antes de rodar o robo. Com duas janelas")
        print("  identicas ele nao tem como saber em qual digitar.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
