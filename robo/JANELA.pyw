# -*- coding: utf-8 -*-
"""
Abre a janela com um duplo clique, SEM a tela preta atras.

Por que .pyw e nao .py: o Windows abre .py com o python.exe, que sempre cria
um console; abre .pyw com o pythonw.exe, que nao cria. Mesmo programa, sem a
janela preta sobrando.

Por que existe, se ja tem o RENOVACOES.bat: o .bat faz a mesma coisa, mas
depende de o Windows deixar arquivo de lote rodar - e em maquina com o arquivo
marcado como "vindo de fora" isso trava. Este aqui e o caminho que nao passa
por .bat nenhum.

Nao repete codigo: chama o abrir_janela.py, que e quem transforma erro de
partida em caixa de aviso + erro.txt.

MAS ele so pode chamar o abrir_janela.py depois de conferir que o arquivo
existe. Rodar DE DENTRO do ZIP e a causa numero um de "clico e nao acontece
nada": o Windows extrai para uma pasta temporaria apenas o arquivo que voce
clicou, entao o JANELA.pyw chega sozinho, sem o abrir_janela.py e sem o
interface.py ao lado. O `import abrir_janela` estoura, e debaixo do
pythonw.exe - que nao tem console - isso e morte muda.

O RENOVACOES.bat ja fazia essa conferencia (o `if not exist interface.py`) e
por isso explicava o problema. Aqui ela faltava, e era a unica diferenca que
importava entre os dois caminhos. Agora os dois avisam igual.

A conferencia usa SO a biblioteca padrao e avisa pelo MessageBoxW do user32,
nunca pelo tkinter: quando ela dispara, por definicao nao ha mais nada na
pasta - nem o resto do programa, nem garantia de que o tkinter veio junto.
"""

import sys
from pathlib import Path

PASTA = Path(__file__).resolve().parent

MB_ICONERROR = 0x10


def avisar(titulo: str, texto: str) -> None:
    """Caixa de aviso do Windows, sem depender de nada que possa faltar."""
    try:
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, texto, titulo, MB_ICONERROR)
    except BaseException:
        pass


def veio_de_compactado() -> bool:
    """
    Estamos rodando de uma pasta temporaria de extracao?

    O Windows, ao abrir algo de dentro de um ZIP, copia para um caminho como
    ...\\Temp\\<lixo>_NOME.zip.123\\PASTA\\ - o ".zip" no meio do caminho e a
    marca certeira. Outros compactadores usam so o Temp, sem o ".zip" (o
    7-Zip, por exemplo, usa ...\\Temp\\7zABCD\\), por isso o Temp entra
    tambem: nos dois casos o conselho e o mesmo, extrair antes de rodar.

    Serve so para escolher a mensagem - a decisao de parar ja foi tomada
    pela ausencia dos arquivos.
    """
    caminho = str(PASTA).lower()
    if ".zip" in caminho:
        return True
    import tempfile

    return caminho.startswith(tempfile.gettempdir().lower())


def main() -> int:
    # 1. O programa esta inteiro aqui? Antes de qualquer import.
    faltando = [n for n in ("abrir_janela.py", "interface.py") if not (PASTA / n).exists()]
    if faltando:
        if veio_de_compactado():
            texto = (
                "Você abriu o programa DE DENTRO do arquivo compactado (ZIP).\n\n"
                "O Windows copia para uma pasta temporária só o arquivo que "
                "você clicou, e o resto do programa fica para trás.\n\n"
                "COMO RESOLVER:\n"
                "Feche esta mensagem. Clique no ZIP com o botão DIREITO, "
                'escolha "Extrair tudo...", e abra o JANELA dentro da pasta '
                "que aparecer.\n\n"
                f"Pasta temporária de onde tentei abrir:\n{PASTA}"
            )
        else:
            texto = (
                "Esta pasta não tem o programa completo.\n\n"
                f"Não encontrei: {', '.join(faltando)}\n\n"
                "Copie a pasta inteira de novo, sem deixar arquivo para trás.\n\n"
                f"Pasta onde procurei:\n{PASTA}"
            )
        avisar("Faltam arquivos do programa", texto)
        return 1

    # 2. Agora sim. Daqui para a frente quem cuida do erro e o abrir_janela.
    sys.path.insert(0, str(PASTA))
    try:
        import abrir_janela
    except BaseException:
        import traceback

        avisar(
            "Não consegui abrir a janela",
            "O programa não conseguiu carregar.\n\n"
            f"{traceback.format_exc()}\n\n"
            "Rode o CONFERIR INSTALACAO.bat que está na mesma pasta.",
        )
        return 1

    return abrir_janela.main()


if __name__ == "__main__":
    sys.exit(main())
