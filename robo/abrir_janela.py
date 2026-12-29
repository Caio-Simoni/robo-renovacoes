# -*- coding: utf-8 -*-
"""
Lancador da janela.

Existe por causa de uma falha MUDA. O RENOVACOES.bat chama o pythonw.exe, que
roda sem console para nao deixar uma janela preta atras do programa. O preco:
se qualquer import do interface.py estourar - tkinter que nao veio na
instalacao, arquivo que ficou para tras no ZIP -, o processo morre sem deixar
rastro nenhum e o operador so ve "clico e nao acontece nada".

Aqui a partida INTEIRA acontece dentro de um try, e a falha vira:

  - uma caixa de aviso do proprio Windows, pelo MessageBoxW do user32. E de
    proposito que ela NAO usa tkinter: o tkinter pode ser exatamente o que
    esta faltando, e ai o aviso morreria junto com o programa;
  - um arquivo erro.txt para mandar para quem cuida.

Tres coisas que a versao anterior deixava passar, e que davam justamente o
sintoma "nao acontece nada":

  1. So o import estava protegido; a chamada interface.main() ficava de fora.
     O interface.py tem guarda propria, mas ela e `except Exception` e usa
     tkinter para avisar - entao SystemExit, ou tkinter quebrado, escapavam
     dos dois lados e o processo sumia calado.

  2. O erro.txt era gravado na pasta do programa e so. Em pasta de rede, em
     Arquivos de Programas ou em pasta sincronizada sem permissao de escrita,
     a gravacao falhava, o erro era engolido pelo `except Exception: pass` e
     nao sobrava nem arquivo nem aviso. Agora, se a pasta do programa nao
     aceitar, ele cai no %TEMP%, e a caixa de aviso diz onde foi parar.

  3. O ultimo recurso era print(), que debaixo do pythonw.exe nao existe:
     sys.stdout e None, entao o proprio print estourava. Agora nao ha print
     nenhum no caminho de erro.
"""

from __future__ import annotations

import sys
import tempfile
import traceback
from pathlib import Path

PASTA = Path(__file__).resolve().parent

MB_ICONERROR = 0x10


def avisar(titulo: str, texto: str) -> None:
    """Caixa de aviso do Windows. Sem tkinter, sem dependencia nenhuma."""
    try:
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, texto, titulo, MB_ICONERROR)
    except BaseException:
        # Sem console e sem user32 nao ha para onde avisar. Fica o erro.txt,
        # que a esta altura ja foi gravado. Nao pode estourar aqui: seria o
        # erro do tratador de erro escondendo o erro de verdade.
        pass


def anotar(detalhe: str) -> Path | None:
    """
    Grava o erro e devolve ONDE gravou.

    Tenta a pasta do programa primeiro, que e onde as instrucoes mandam
    procurar. Se ela for somente-leitura - pasta de rede, Arquivos de
    Programas -, cai no %TEMP%, que sempre aceita. Devolve None se nem isso
    der certo, e ai o texto do erro vai inteiro para a caixa de aviso.
    """
    for destino in (PASTA / "erro.txt", Path(tempfile.gettempdir()) / "erro-renovacoes.txt"):
        try:
            destino.write_text(detalhe, encoding="utf-8")
            return destino
        except BaseException:
            continue
    return None


def main() -> int:
    try:
        # A pasta do programa entra no caminho de busca: o pythonw pode ser
        # chamado de qualquer lugar.
        sys.path.insert(0, str(PASTA))
        # Versao nova no GitHub? O atualizador nunca levanta erro: na duvida,
        # abre a que esta aqui. O --atualizado evita procurar duas vezes.
        import atualizador

        if "--atualizado" not in sys.argv:
            situacao = atualizador.atualizar()
            if situacao == atualizador.ATUALIZADO:
                atualizador.reabrir()
                return 0
            if situacao == atualizador.SAIR:
                return 0
        atualizador.marcar_em_uso()

        import interface

        return interface.main()
    except SystemExit as saida:
        # sys.exit() legitimo, de quem fechou a janela. Nao e falha.
        return int(saida.code or 0)
    except BaseException:
        detalhe = traceback.format_exc()
        onde = anotar(detalhe)

        linhas = detalhe.strip().splitlines()
        motivo = linhas[-1] if linhas else "motivo desconhecido"

        if onde is not None:
            rastro = f"O erro completo está em:\n{onde}\n\n"
        else:
            # Nem a pasta nem o %TEMP% aceitaram: o traceback so existe aqui.
            rastro = "Não consegui gravar o arquivo de erro. Segue o erro:\n\n" + detalhe + "\n\n"

        avisar(
            "Não consegui abrir a janela",
            "O programa não conseguiu carregar.\n\n"
            f"{motivo}\n\n"
            f"{rastro}"
            "Rode o CONFERIR INSTALACAO.bat que está na mesma pasta: ele diz o "
            "que está faltando e gera um relatório para mandar para o Caio.",
        )
        return 1


if __name__ == "__main__":
    sys.exit(main())
