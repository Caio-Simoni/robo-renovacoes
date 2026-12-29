# -*- coding: utf-8 -*-
"""
O registro.csv: a memoria do que ja foi aberto. Usado pelo robo.py e pelo
resultado.py, para os dois entenderem a mesma coisa.

Cada linha e um acontecimento, na ordem em que aconteceu:

    quando,contrato,nome,resultado,detalhe

Resultados que BLOQUEIAM o contrato (o robo nao abre de novo):
    ABERTO     historico e ordem de servico prontos
    GRAVANDO   anotado ANTES do clique em Gravar da ordem de servico. Se for a
               ultima palavra sobre o contrato, o robo morreu bem ali
    CONFERIR   falhou depois daquele clique: a ordem de servico pode existir

Resultados que NAO bloqueiam:
    ERRO, INTERROMPIDO, NAO ENCONTRADO, PULADO   nada foi gravado
    LIBERADO   alguem conferiu no i-Manager e destravou o contrato

Vale o ultimo acontecimento, com uma excecao: o que bloqueia so sai com
LIBERADO. Um ERRO posterior nao apaga a ordem de servico que ja existe.

Para destravar um contrato depois de conferir:
    python registro.py liberar 12345 "nao tinha ordem de servico"
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import os
import re
import sys
import time
import unicodedata
from dataclasses import dataclass
from pathlib import Path

ARQUIVO = Path(__file__).resolve().parent / "registro.csv"
COLUNAS = ["quando", "contrato", "nome", "resultado", "detalhe"]

ABERTO, GRAVANDO, CONFERIR, LIBERADO = "ABERTO", "GRAVANDO", "CONFERIR", "LIBERADO"
NAO_BLOQUEIAM = ("ERRO", "INTERROMPIDO", "NAO ENCONTRADO", "PULADO", "ABRIRIA")
CONHECIDOS = (ABERTO, GRAVANDO, CONFERIR, LIBERADO, *NAO_BLOQUEIAM)

# Ate a v1.21 a falha depois da gravacao saia como ERRO e nao bloqueava. Estes
# trechos so existem em mensagens que nascem depois do Gravar da ordem de servico.
MARCAS_DE_JA_GRAVOU = ("GRAVAR 3X", "NAO CONFIRMOU", "NAO ACHEI O HISTORICO")

# Linhas escritas por gente, corrigindo algo na mao.
MARCAS_DE_CORRECAO = ("A MAO", "MANUALMENTE", "CORRECAO", "CONFERIDO PELO")


class RegistroIlegivel(Exception):
    """O arquivo tem conteudo, mas nao da para saber quem ja foi aberto."""


class RegistroTravado(Exception):
    """Nao da para ler ou gravar: aberto em outro programa, sem permissao, disco cheio."""


# ---------------------------------------------------------------------------
# Chave do contrato
# ---------------------------------------------------------------------------

def chave(contrato) -> str:
    """
    O contrato so em digitos, sem zero a esquerda: 12.345 = 12345 = 12345.0.

    O i-Manager mostra com ponto de milhar, o Excel devolve com ".0" e a
    planilha as vezes traz como texto. Sao o mesmo contrato.
    """
    if contrato is None or isinstance(contrato, bool):
        return ""
    if isinstance(contrato, float) and contrato.is_integer():
        contrato = int(contrato)
    # Um ou dois zeros depois do ultimo separador sao casas decimais; tres sao milhar.
    texto = re.sub(r"(?<=\d)[.,]0{1,2}$", "", str(contrato).strip())
    return "".join(c for c in texto if c in "0123456789").lstrip("0")


def _limpo(texto) -> str:
    sem_acento = unicodedata.normalize("NFKD", str(texto or ""))
    sem_acento = "".join(c for c in sem_acento if not unicodedata.combining(c))
    return " ".join(sem_acento.upper().split())


# ---------------------------------------------------------------------------
# Leitura
# ---------------------------------------------------------------------------

@dataclass
class _Formato:
    codificacao: str = "utf-8"
    separador: str = ","
    colunas: tuple[str, ...] = tuple(COLUNAS)


def _decodificar(dados: bytes) -> tuple[str, str]:
    """(texto, codificacao para continuar escrevendo). Excel regrava em cp1252."""
    if dados[:2] in (b"\xff\xfe", b"\xfe\xff"):
        ordem = "utf-16-le" if dados[:2] == b"\xff\xfe" else "utf-16-be"
        return dados[2:].decode(ordem, "replace"), ordem
    try:
        return dados.decode("utf-8-sig"), "utf-8"
    except UnicodeDecodeError:
        return dados.decode("cp1252", "replace"), "cp1252"


def _separar(linha: str, separador: str) -> list[str]:
    try:
        return next(csv.reader([linha], delimiter=separador), [])
    except csv.Error:
        return []


def _entender(dados: bytes) -> tuple[_Formato, list[str]]:
    """(formato, linhas depois do titulo). Levanta RegistroIlegivel sem as colunas."""
    texto, codificacao = _decodificar(dados)
    linhas = [linha for linha in re.split(r"\r\n|\r|\n", texto) if linha.strip(" ,;\t\0")]
    if not linhas:
        return _Formato(codificacao=codificacao), []
    for separador in ",;\t":
        titulos = tuple(_limpo(t).lower() for t in _separar(linhas[0], separador))
        if "contrato" in titulos and "resultado" in titulos:
            return _Formato(codificacao, separador, titulos), linhas[1:]
    # Sem citar a linha lida: se apagaram o titulo, ela tem nome de cliente.
    raise RegistroIlegivel(
        "O registro.csv tem conteudo, mas a primeira linha nao traz as colunas "
        "contrato e resultado. Sem elas nao da para saber quem ja foi aberto."
    )


def _ler_bytes(arquivo: Path) -> bytes:
    try:
        return arquivo.read_bytes()
    except FileNotFoundError:
        return b""
    except OSError as erro:
        raise RegistroTravado(f"Nao consegui ler o registro.csv: {type(erro).__name__}") from erro


def ler(arquivo: Path | None = None) -> list[dict[str, str]]:
    """
    Todas as linhas aproveitaveis, em ordem.

    Le uma linha de arquivo por vez, e nao o CSV inteiro de uma vez: assim uma
    aspa que ficou aberta (queda de luz no meio da escrita) estraga so a linha
    dela, em vez de engolir todas as seguintes.
    """
    formato, linhas = _entender(_ler_bytes(arquivo or ARQUIVO))
    onde = {campo: formato.colunas.index(campo) for campo in COLUNAS if campo in formato.colunas}
    separadores = [formato.separador] + [s for s in ",;\t" if s != formato.separador]

    lidas = []
    for linha in linhas:
        duvidosa = None
        for separador in separadores:
            # Depois de o Excel salvar com ";", o robo antigo continuou com ",".
            partes = _separar(linha, separador)
            dados = {c: (partes[i].strip() if i < len(partes) else "") for c, i in onde.items()}
            if not chave(dados["contrato"]):
                continue
            dados["resultado"] = _limpo(dados["resultado"])
            if dados["resultado"] in CONHECIDOS:
                break
            if duvidosa is None and re.match(r"\s*\d{1,4}[/-]\d{1,2}[/-]\d", linha):
                duvidosa = dados
        else:
            # Tem data e contrato, mas o desfecho nao se entende (linha cortada,
            # palavra escrita a mao). Na duvida, bloqueia.
            if duvidosa is None:
                continue
            dados = {**duvidosa, "resultado": CONFERIR}
        lidas.append({campo: dados.get(campo, "") for campo in COLUNAS})
    return lidas


@dataclass
class Situacao:
    """O que o registro diz de um contrato, no fim das contas."""

    estado: str = ""  # ABERTO, GRAVANDO, CONFERIR ou "" (livre)
    protocolo: str = ""
    correcao: bool = False
    erros: int = 0

    @property
    def bloqueia(self) -> bool:
        return bool(self.estado)


def situacoes(arquivo: Path | None = None) -> dict[str, Situacao]:
    """Consolida o registro por contrato."""
    por_contrato: dict[str, Situacao] = {}
    for linha in ler(arquivo):
        s = por_contrato.setdefault(chave(linha["contrato"]), Situacao())
        resultado, detalhe = linha["resultado"], linha["detalhe"]
        marca = _limpo(detalhe)
        protocolo = re.search(r"\b(2\d{13})\b", detalhe)

        if resultado == LIBERADO:
            por_contrato[chave(linha["contrato"])] = Situacao(erros=s.erros)
            continue
        if resultado == ABERTO:
            s.estado = ABERTO
            s.correcao = s.correcao or any(m in marca for m in MARCAS_DE_CORRECAO)
        elif resultado in (GRAVANDO, CONFERIR):
            s.estado = resultado
        else:
            s.erros += 1
            if not s.estado and resultado == "ERRO" and any(m in marca for m in MARCAS_DE_JA_GRAVOU):
                s.estado = CONFERIR
            continue
        if protocolo:
            s.protocolo = protocolo.group(1)
    return por_contrato


# ---------------------------------------------------------------------------
# Escrita
# ---------------------------------------------------------------------------

def _anexar(arquivo: Path, valores: dict[str, str]) -> None:
    dados = _ler_bytes(arquivo)
    formato, _ = _entender(dados)
    texto, _ = _decodificar(dados)
    vazio = not texto.strip(" ,;\t\r\n\0")

    memoria = io.StringIO()
    escritor = csv.writer(memoria, delimiter=formato.separador)
    if dados and not texto.endswith(("\n", "\r")):
        memoria.write("\r\n")  # a ultima linha ficou sem quebra: nao colar nela
    if vazio:
        escritor.writerow(formato.colunas)
    escritor.writerow([valores.get(coluna, "") for coluna in formato.colunas])

    with open(arquivo, "ab") as saida:
        saida.write(memoria.getvalue().encode(formato.codificacao, "replace"))
        saida.flush()
        os.fsync(saida.fileno())


def registrar(contrato, nome: str, resultado: str, detalhe: str = "",
              arquivo: Path | None = None) -> None:
    """
    Anota um acontecimento e so volta com ele no disco.

    Levanta RegistroTravado se nao conseguir: seguir abrindo cliente sem anotar
    e o que faz abrir em dobro.
    """
    valores = {
        "quando": dt.datetime.now().strftime("%d/%m/%Y %H:%M:%S"),
        "contrato": str(contrato),
        # Uma linha de arquivo por acontecimento, sempre.
        "nome": " ".join(str(nome or "").split()),
        "resultado": resultado,
        "detalhe": " ".join(str(detalhe or "").split()),
    }
    for tentativa in range(5):
        try:
            _anexar(arquivo or ARQUIVO, valores)
            return
        except OSError as erro:
            if tentativa == 4:
                raise RegistroTravado(
                    f"Nao consegui gravar no registro.csv: {type(erro).__name__}"
                ) from erro
            time.sleep(0.3)  # antivirus e sincronizador seguram por um instante


def testar_escrita(arquivo: Path | None = None) -> None:
    """Descobre ANTES do lote que o registro esta travado ou ilegivel."""
    arquivo = arquivo or ARQUIVO
    _entender(_ler_bytes(arquivo))
    try:
        with open(arquivo, "ab") as saida:
            os.fsync(saida.fileno())
    except OSError as erro:
        raise RegistroTravado(
            f"Nao consigo gravar no registro.csv: {type(erro).__name__}"
        ) from erro


def liberar(contrato, motivo: str = "", arquivo: Path | None = None) -> None:
    """Destrava um contrato que alguem ja conferiu no i-Manager."""
    if not chave(contrato):
        raise ValueError("contrato sem numero")
    registrar(chave(contrato), "", LIBERADO, motivo or "conferido no i-Manager", arquivo)


# ---------------------------------------------------------------------------
# Um robo por vez
# ---------------------------------------------------------------------------
# Quem escreve no registro e um so. Mutex do Windows, e nao arquivo de trava:
# se o robo morrer, o Windows solta sozinho.
NOME_DA_TRAVA = "PratanetRenovacoes.Robo"
_guardada = None


def _kernel():
    import ctypes

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateMutexW.restype = k.OpenMutexW.restype = ctypes.c_void_p
    k.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
    k.OpenMutexW.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_wchar_p]
    k.CloseHandle.argtypes = [ctypes.c_void_p]
    return ctypes, k


def ocupar() -> bool:
    """Marca este processo como O robo. False se ja ha outro rodando."""
    global _guardada
    try:
        ctypes, k = _kernel()
        ctypes.set_last_error(0)
        alca = k.CreateMutexW(None, 0, NOME_DA_TRAVA)
        if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
            k.CloseHandle(alca)
            return False
        _guardada = alca
        return True
    except Exception:
        return True  # sem como saber, nao impede de trabalhar


def ocupado() -> bool:
    """Ha um robo rodando agora? (para a janela perguntar antes de abrir outro)"""
    try:
        _, k = _kernel()
        alca = k.OpenMutexW(0x00100000, 0, NOME_DA_TRAVA)  # SYNCHRONIZE
        if alca:
            k.CloseHandle(alca)
        return bool(alca)
    except Exception:
        return False


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "liberar":
        liberar(sys.argv[2], " ".join(sys.argv[3:]))
        print(f"Contrato {chave(sys.argv[2])} liberado para o robo.")
    else:
        sys.exit('Uso: python registro.py liberar 12345 "motivo"')
