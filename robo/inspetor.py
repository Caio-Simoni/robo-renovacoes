# -*- coding: utf-8 -*-
"""
Inspetor de telas do INTERFOCUS (iManager).

>>> SOMENTE LEITURA <<<
Este script apenas percorre a arvore de controles das janelas que ja estao
abertas e grava um relatorio em texto. Ele NAO clica, NAO digita, NAO salva
nada dentro do INTERFOCUS. Pode rodar com o sistema aberto sem risco.

LGPD: o relatorio copia o texto que estiver na tela. Se houver um cliente
carregado, nome/CPF vao aparecer no arquivo. Prefira rodar com o formulario
vazio ou com um cliente de teste.

Uso:
    python inspetor.py                    # so as janelas do INTERFOCUS
    python inspetor.py --todas            # todas as janelas visiveis do Windows
    python inspetor.py --saida rel.txt    # escolhe o arquivo de saida
"""

from __future__ import annotations

import argparse
import ctypes
import datetime as dt
import sys
from ctypes import wintypes
from pathlib import Path

from pywinauto import Desktop
from pywinauto.findwindows import find_elements

# Processos que compoem o INTERFOCUS nesta maquina.
# O executavel que de fato sustenta as janelas do i-Manager e o tvcontrol.exe;
# atalho.exe e so o lancador e gerenciador.exe o atualizador.
PROCESSOS_INTERFOCUS = {
    "tvcontrol.exe",
    "gerenciador.exe",
    "atalho.exe",
    "interfocus browser.exe",
}

# Controles que interessam para automacao: onde se digita, escolhe ou clica.
CONTROLES_UTEIS = {"Edit", "ComboBox", "Button", "ListBox", "CheckBox", "RadioButton"}

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


def nome_do_processo(pid: int) -> str:
    """Devolve o nome do executavel de um PID, ou '?' se nao der para ler."""
    handle = ctypes.windll.kernel32.OpenProcess(
        PROCESS_QUERY_LIMITED_INFORMATION, False, pid
    )
    if not handle:
        return "?"
    try:
        tamanho = wintypes.DWORD(1024)
        buffer = ctypes.create_unicode_buffer(tamanho.value)
        ok = ctypes.windll.kernel32.QueryFullProcessImageNameW(
            handle, 0, buffer, ctypes.byref(tamanho)
        )
        return Path(buffer.value).name if ok else "?"
    finally:
        ctypes.windll.kernel32.CloseHandle(handle)


def descrever(controle) -> dict:
    """Extrai os dados de um controle, tolerando falhas em qualquer campo."""

    def tentar(funcao, padrao=""):
        try:
            return funcao()
        except Exception:
            return padrao

    retangulo = tentar(controle.rectangle, None)
    return {
        "classe": tentar(controle.friendly_class_name, "?"),
        "classe_win32": tentar(controle.class_name, "?"),
        "texto": (tentar(controle.window_text, "") or "").strip(),
        "id": tentar(controle.control_id, None),
        "visivel": tentar(controle.is_visible, False),
        "ativo": tentar(controle.is_enabled, False),
        "posicao": (
            f"({retangulo.left},{retangulo.top})-({retangulo.right},{retangulo.bottom})"
            if retangulo
            else "?"
        ),
    }


def percorrer(controle, linhas: list[str], uteis: list[dict], nivel: int = 0) -> None:
    """Caminha recursivamente pela arvore de controles montando o relatorio."""
    if nivel > 12:  # trava de seguranca contra arvore muito profunda
        return

    info = descrever(controle)
    recuo = "  " * nivel
    marca = "" if info["visivel"] else "  [oculto]"
    texto = f' "{info["texto"]}"' if info["texto"] else ""
    linhas.append(
        f'{recuo}{info["classe"]}{texto}  id={info["id"]}  '
        f'classe_win32={info["classe_win32"]}  pos={info["posicao"]}{marca}'
    )

    if info["classe"] in CONTROLES_UTEIS and info["visivel"]:
        uteis.append(info)

    try:
        filhos = controle.children()
    except Exception as erro:
        linhas.append(f"{recuo}  <nao foi possivel ler os filhos: {erro}>")
        return

    for filho in filhos:
        percorrer(filho, linhas, uteis, nivel + 1)


def janelas_alvo(todas: bool) -> list:
    """Lista as janelas de topo que serao inspecionadas."""
    encontradas = []
    for elemento in find_elements(backend="win32", top_level_only=True, visible_only=True):
        processo = nome_do_processo(elemento.process_id).lower()
        if todas or processo in PROCESSOS_INTERFOCUS:
            encontradas.append((elemento, processo))
    return encontradas


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspetor de telas do INTERFOCUS (somente leitura).")
    parser.add_argument("--todas", action="store_true", help="inspeciona todas as janelas visiveis")
    parser.add_argument("--saida", default="telas-interfocus.txt", help="arquivo de saida")
    args = parser.parse_args()

    alvos = janelas_alvo(args.todas)

    if not alvos:
        print("Nenhuma janela do INTERFOCUS encontrada.")
        print("Abra o sistema, deixe a tela que voce quer mapear em primeiro plano,")
        print("e rode de novo. Para ver todas as janelas do Windows: --todas")
        return 1

    linhas = [
        "RELATORIO DE TELAS - INTERFOCUS (iManager)",
        f"Gerado em {dt.datetime.now():%d/%m/%Y %H:%M:%S}",
        f"Janelas inspecionadas: {len(alvos)}",
        "",
    ]
    todos_uteis: list[tuple[str, dict]] = []

    for elemento, processo in alvos:
        titulo = elemento.name or "(sem titulo)"
        cabecalho = f"JANELA: {titulo}   [{processo}]   handle={elemento.handle}"
        linhas += ["=" * 100, cabecalho, "=" * 100]
        print(f"  lendo -> {titulo}  [{processo}]")

        try:
            janela = Desktop(backend="win32").window(handle=elemento.handle).wrapper_object()
        except Exception as erro:
            linhas.append(f"<nao foi possivel abrir a janela: {erro}>")
            continue

        uteis: list[dict] = []
        percorrer(janela, linhas, uteis)
        todos_uteis += [(titulo, info) for info in uteis]
        linhas.append("")

    # Resumo do que de fato serve para automatizar.
    linhas += ["=" * 100, "RESUMO - CAMPOS E BOTOES UTILIZAVEIS", "=" * 100]
    if todos_uteis:
        for titulo, info in todos_uteis:
            linhas.append(
                f'[{titulo}] {info["classe"]:<12} id={str(info["id"]):<8} '
                f'texto="{info["texto"]}"  ativo={info["ativo"]}'
            )
    else:
        linhas.append("(nenhum campo editavel encontrado nas janelas lidas)")

    destino = Path(args.saida).resolve()
    destino.write_text("\n".join(linhas), encoding="utf-8")

    print()
    print(f"Relatorio salvo em: {destino}")
    print(f"Controles utilizaveis encontrados: {len(todos_uteis)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
