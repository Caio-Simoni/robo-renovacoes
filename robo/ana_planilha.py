# -*- coding: utf-8 -*-
"""
A parte da Ana que entende de planilha: diz se o arquivo serve para o robo e,
quando nao serve, monta um .xlsx pronto.

    laudo = analisar("Renovacoes.ods")
    novo, mudancas = consertar("Renovacoes.ods")

Regra que manda em tudo aqui: NUNCA inventar, apagar ou adivinhar dado de
cliente. O que tem uma leitura so, a Ana arruma e conta o que fez. O que tem
duas leituras vira "precisa_de_ajuda", com a pergunta certa para a atendente.

O arquivo original e aberto so para leitura. Nada sai do computador. So usa a
biblioteca padrao e o openpyxl, que o robo ja exige.

Os textos dos problemas aparecem na tela, entao vao com acento; o resto do
codigo segue sem.
"""

from __future__ import annotations

import codecs
import csv
import datetime as dt
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from collections import Counter
from copy import copy
from dataclasses import asdict, dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree

import config
import planilha as pl

# Gravidade de cada problema. A situacao do laudo sai do pior deles.
AVISO = "aviso"        # o robo le assim mesmo; a atendente so precisa saber
CONSERTO = "conserto"  # a Ana arruma sozinha
IMPEDE = "impede"      # so uma pessoa pode responder

PRONTA = "pronta"
CONSERTAVEL = "consertavel"
PRECISA_DE_AJUDA = "precisa_de_ajuda"

# Os campos que mudam o que o robo faz. Os outros sao so copiados.
CAMPOS_CHAVE = ("contrato", "nome", "responsavel", "aberto", "data_fim")
TITULO_CERTO = {
    "contrato": "Contrato", "nome": "Nome", "responsavel": "Responsavel",
    "aberto": "Aberto", "data_fim": "Data_Fim",
}
NOME_DO_CAMPO = {
    "contrato": "do contrato", "nome": "do nome do cliente",
    "responsavel": "do responsável", "aberto": "de já aberto",
    "data_fim": "da data de fim da fidelidade",
}

# Titulos que dizem a mesma coisa, mas que o planilha.py nao reconhece.
SINONIMOS = {
    "contrato": {
        "nocontrato", "ncontrato", "nrcontrato", "nrocontrato", "numcontrato",
        "numerocontrato", "numerodocontrato", "nodocontrato", "ndocontrato",
        "codcontrato", "codigocontrato", "codigodocontrato", "idcontrato",
    },
    "nome": {"cliente", "assinante", "titular", "razaosocial", "nomerazaosocial"},
}

FORMATOS = {
    "xlsx": "Excel (.xlsx)", "xlsm": "Excel com macro (.xlsm)",
    "ods": "LibreOffice (.ods)", "fods": "LibreOffice (.fods)",
    "xls": "Excel antigo (.xls)", "xml": "Excel 2003 (.xml)",
    "csv": "texto separado (.csv)", "html": "página da internet (.html)",
}
EXTENSOES = {
    "xlsx": {".xlsx"}, "xlsm": {".xlsm"}, "ods": {".ods", ".ots"}, "fods": {".fods"},
    "xls": {".xls"}, "xml": {".xml"}, "csv": {".csv", ".txt", ".tsv"},
    "html": {".html", ".htm"},
}

TAMANHO_MAXIMO = 50 * 1024 * 1024        # do arquivo em disco
TAMANHO_ABERTO = 300 * 1024 * 1024       # de um XML depois de descompactado
MAXIMO_DE_CELULAS = 3_000_000            # com conteudo, depois das repeticoes
COLUNAS_NO_EXCEL = 16_384
PROCURAR_TITULO_ATE = 60                 # linhas com conteudo
TEMPO_LIBREOFFICE = 90                   # segundos
ANOS_PLAUSIVEIS = range(2015, 2046)


# ---------------------------------------------------------------------------
# O que sai daqui
# ---------------------------------------------------------------------------

@dataclass
class Problema:
    codigo: str
    texto: str
    gravidade: str


@dataclass
class Laudo:
    """Resultado da analise. Tudo aqui vira JSON sem conversao."""

    arquivo: str
    situacao: str = PRONTA
    problemas: list[Problema] = field(default_factory=list)
    formato: str = ""          # chave de FORMATOS, pelo conteudo e nao pelo nome
    formato_nome: str = ""     # o mesmo, para mostrar na tela
    aba: str = ""
    abas: list[str] = field(default_factory=list)
    linha_titulo: int = 0
    total_linhas: int = 0      # clientes, sem titulo, total e linha em branco
    linhas_validas: int = 0    # com contrato e nome que o robo entende
    atendentes: dict[str, int] = field(default_factory=dict)  # como esta escrito
    sem_responsavel: int = 0
    colunas: dict[str, dict[str, str]] = field(default_factory=dict)
    tem_data_fim: bool = False
    meses: dict[str, int] = field(default_factory=dict)       # {"AGOSTO 2026": 12}
    ja_abertos: int = 0

    @property
    def pergunta(self) -> str:
        """O primeiro problema que so a atendente resolve ("" se nao houver)."""
        return next((p.texto for p in self.problemas if p.gravidade == IMPEDE), "")

    def dicionario(self) -> dict:
        return asdict(self)

    def json(self) -> str:
        return json.dumps(self.dicionario(), ensure_ascii=False, indent=2)

    def anotar(self, codigo: str, gravidade: str, texto: str) -> None:
        self.problemas.append(Problema(codigo, texto, gravidade))
        niveis = {p.gravidade for p in self.problemas}
        self.situacao = (
            PRECISA_DE_AJUDA if IMPEDE in niveis
            else CONSERTAVEL if CONSERTO in niveis
            else PRONTA
        )


class ErroAoConsertar(Exception):
    """Nao saiu planilha nova. A mensagem pode ir direto para a tela."""

    def __init__(self, texto: str, laudo: Laudo | None = None):
        super().__init__(texto)
        self.laudo = laudo


class _Ajuda(Exception):
    """Interrompe a leitura com uma pergunta para a atendente."""

    def __init__(self, codigo: str, texto: str):
        super().__init__(texto)
        self.codigo, self.texto = codigo, texto


# ---------------------------------------------------------------------------
# A planilha na memoria, igual para todos os formatos
# ---------------------------------------------------------------------------

@dataclass
class _Aba:
    nome: str
    # So linhas com conteudo: (numero na planilha, valores). E o que impede um
    # .ods com um milhao de linhas vazias "repetidas" de encher a memoria.
    linhas: list[tuple[int, list]] = field(default_factory=list)
    mescladas: list[tuple[int, int, int, int]] = field(default_factory=list)
    sem_valor: set[tuple[int, int]] = field(default_factory=set)
    escondidas: set[int] = field(default_factory=set)
    ativa: bool = True
    epoca: dt.datetime = dt.datetime(1899, 12, 30)
    folha: object = None  # aba do openpyxl, para copiar cor e formato

    @property
    def largura(self) -> int:
        return max((len(v) for _, v in self.linhas), default=0)


@dataclass
class _Modelo:
    """O que vai para o arquivo novo."""

    aba: _Aba
    titulos: list
    ordem: list[int]
    linhas: list[tuple[int, list]]
    colunas: dict[str, int]
    descartadas: int
    mudancas: list[str]


def _vazio(valor) -> bool:
    return valor is None or (isinstance(valor, str) and not _limpo(valor))


def _limpo(texto) -> str:
    """Tira espaco das pontas, inclusive os que ninguem enxerga."""
    return re.sub(r"[\u200b-\u200f\u2060\ufeff]", "", str(texto)).replace("\xa0", " ").strip()


def _numero(texto: str):
    """Texto de numero (com ponto decimal) para int ou float, como o openpyxl."""
    return float(texto) if re.search(r"[.eE]", texto) else int(texto)


def _letra(indice: int) -> str:
    from openpyxl.utils import get_column_letter

    return get_column_letter(indice + 1)


def _lista(itens, maximo: int = 6) -> str:
    itens = [str(i) for i in itens]
    if len(itens) > maximo:
        return ", ".join(itens[:maximo]) + f" e mais {len(itens) - maximo}"
    return " e ".join([", ".join(itens[:-1]), itens[-1]] if len(itens) > 1 else itens)


def _na_linha(numeros) -> str:
    numeros = list(numeros)
    return ("na linha " if len(numeros) == 1 else "nas linhas ") + _lista(numeros)


def _plural(quantos: int, um: str, varios: str) -> str:
    return f"{quantos} {um if quantos == 1 else varios}"


# ---------------------------------------------------------------------------
# Abrir o arquivo e descobrir o que ele e de verdade
# ---------------------------------------------------------------------------

def _so_na_nuvem(caminho: Path) -> bool:
    """Arquivo do OneDrive que aparece na pasta, mas ainda nao foi baixado."""
    atributos = getattr(os.stat(caminho), "st_file_attributes", 0)
    # OFFLINE, RECALL_ON_OPEN e RECALL_ON_DATA_ACCESS
    return bool(atributos & (0x1000 | 0x40000 | 0x400000))


def _ler_bytes(caminho: Path) -> bytes:
    if caminho.name.startswith((".~lock.", "~$")):
        raise _Ajuda("arquivo_de_trava", "Esse é um arquivo de controle que o programa de planilha "
                     "cria enquanto está aberto. Me mande a planilha, que tem o mesmo nome sem o "
                     "começo estranho.")
    if not caminho.exists():
        raise _Ajuda("nao_encontrado", "Não achei esse arquivo. Ele pode ter mudado de nome ou de "
                     "pasta. Pode escolher de novo?")
    if caminho.is_dir():
        raise _Ajuda("e_uma_pasta", "Isso é uma pasta. Abra a pasta e me mande a planilha que está dentro.")
    try:
        # Antes de abrir: ler um arquivo so da nuvem trava ate baixar, e sem
        # internet nao baixa nunca.
        if _so_na_nuvem(caminho):
            raise _Ajuda("so_na_nuvem", "Essa planilha ainda está só na nuvem do OneDrive. Clique nela "
                         "com o botão direito, escolha \"Sempre manter neste dispositivo\", espere o "
                         "tique verde e me mande de novo.")
        if caminho.stat().st_size > TAMANHO_MAXIMO:
            raise _Ajuda("grande_demais", "Esse arquivo é grande demais para uma planilha de renovações. "
                         "Confira se é o arquivo certo.")
        dados = caminho.read_bytes()
    except PermissionError:
        raise _Ajuda("bloqueado", "Não consegui abrir porque outro programa está usando a planilha. "
                     "Salve, feche o LibreOffice (ou o Excel) e me mande de novo.") from None
    except OSError:
        raise _Ajuda("nao_abre", "O Windows não deixou ler esse arquivo. Copie a planilha para a Área "
                     "de Trabalho e me mande a cópia.") from None
    if not dados.strip(b"\0 \r\n\t"):
        raise _Ajuda("arquivo_vazio", "Esse arquivo está vazio. Baixe ou salve a planilha de novo e me "
                     "mande.")
    return dados


def _esta_aberto(caminho: Path) -> bool:
    nome = caminho.name
    travas = (f".~lock.{nome}#", "~$" + nome, "~$" + nome[2:])
    return any((caminho.parent / t).exists() for t in travas)


COM_SENHA = ("com_senha", "Essa planilha está com senha e eu não consigo abrir. Abra no LibreOffice, "
             "use Arquivo, Salvar como, desmarque \"Salvar com senha\" e me mande a nova.")


def _detectar(dados: bytes, caminho: Path) -> str:
    """O formato pelo conteudo. A extensao nao prova nada."""
    if dados[:2] == b"PK":
        try:
            with zipfile.ZipFile(io.BytesIO(dados)) as pacote:
                nomes = set(pacote.namelist())
                tipo = pacote.read("mimetype") if "mimetype" in nomes else b""
                manifesto = (pacote.read("META-INF/manifest.xml")
                             if "META-INF/manifest.xml" in nomes else b"")
        except Exception:
            raise _corrompido() from None
        if b"encryption-data" in manifesto:
            raise _Ajuda(*COM_SENHA)
        if b"opendocument.spreadsheet" in tipo:
            return "ods"
        if "xl/workbook.xml" in nomes or "xl/worksheets/sheet1.xml" in nomes:
            return "xlsm" if "xl/vbaProject.bin" in nomes else "xlsx"
        if "xl/workbook.bin" in nomes:
            return "xls"  # .xlsb: so o LibreOffice abre, mesmo caminho do .xls
        if "word/document.xml" in nomes or b"opendocument" in tipo:
            raise _nao_e_planilha("um documento de texto ou apresentação")
        raise _Ajuda("compactado", "Esse é um arquivo compactado. Abra ele, tire a planilha de dentro e me "
                     "mande só a planilha.")

    if dados[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        if "EncryptedPackage".encode("utf-16-le") in dados or _xls_com_senha(dados):
            raise _Ajuda(*COM_SENHA)
        if not any(n.encode("utf-16-le") in dados for n in ("Workbook", "Book")):
            raise _nao_e_planilha("um arquivo do Office que não é planilha")
        return "xls"
    if dados[:2] == b"\x09\x08" or dados[:4] in (b"\x09\x00\x04\x00", b"\x09\x02\x06\x00", b"\x09\x04\x06\x00"):
        return "xls"  # Excel 95 ou anterior, sem o envelope

    if dados[:4] == b"%PDF":
        raise _nao_e_planilha("um PDF")
    if dados[:4] in (b"\x89PNG", b"GIF8") or dados[:3] == b"\xff\xd8\xff":
        raise _nao_e_planilha("uma imagem")
    if caminho.suffix.lower() in (".gsheet", ".url", ".lnk"):
        raise _Ajuda("atalho", "Isso é só um atalho para a planilha. Abra no Google, use Arquivo, Fazer "
                     "download, Microsoft Excel (.xlsx) e me mande o arquivo baixado.")

    utf16 = dados.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE))
    if b"\0" in dados[:4096] and not utf16:
        raise _corrompido()
    comeco = _decodificar(dados[:8192])[0].lstrip().lower()
    if comeco.startswith("<"):
        if "urn:schemas-microsoft-com:office:spreadsheet" in comeco and "<html" not in comeco:
            return "xml"
        if "office:document" in comeco:
            return "fods"
        return "html"
    return "csv"


def _corrompido() -> _Ajuda:
    return _Ajuda("corrompido", "Esse arquivo está danificado, não consegui ler. Se ele ainda abre no "
                  "LibreOffice, use Arquivo, Salvar como, Excel (.xlsx). Se não abre, baixe de novo.")


def _nao_e_planilha(o_que: str) -> _Ajuda:
    return _Ajuda("nao_e_planilha", f"Esse arquivo é {o_que}, e não uma planilha. Pode me mandar a "
                  "planilha de renovações?")


def _xls_com_senha(dados: bytes) -> bool:
    """Procura o registro FILEPASS logo depois do inicio da pasta de trabalho."""
    i = dados.find(b"\x09\x08\x10\x00\x00\x06\x05\x00")
    for _ in range(40):
        if i < 0 or i + 4 > len(dados):
            return False
        tipo = int.from_bytes(dados[i:i + 2], "little")
        if tipo == 0x2F:
            return True
        if tipo in (0x85, 0x0A):  # lista de abas ou fim: ja teria aparecido
            return False
        i += 4 + int.from_bytes(dados[i + 2:i + 4], "little")
    return False


def _decodificar(dados: bytes) -> tuple[str, str]:
    if dados.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return dados.decode("utf-16", "replace"), "utf-16"
    if dados.startswith(codecs.BOM_UTF8):
        return dados.decode("utf-8-sig", "replace"), "utf-8-sig"
    # O corte do comeco do arquivo pode cair no meio de uma letra acentuada.
    decodificador = codecs.getincrementaldecoder("utf-8")()
    try:
        return decodificador.decode(dados), "utf-8"
    except UnicodeDecodeError:
        pass
    try:
        return dados.decode("cp1252"), "cp1252"
    except UnicodeDecodeError:
        return dados.decode("latin-1"), "latin-1"


def _conferir_tamanho(pacote: zipfile.ZipFile, prefixo: str) -> None:
    if any(i.file_size > TAMANHO_ABERTO for i in pacote.infolist() if i.filename.startswith(prefixo)):
        raise _Ajuda("grande_demais", "Essa planilha tem linhas demais, quase todas vazias. Copie só a "
                     "parte com os clientes para uma planilha nova, salve e me mande.")


# ---------------------------------------------------------------------------
# Um leitor para cada formato
# ---------------------------------------------------------------------------

def _ler_xlsx(dados: bytes) -> list[_Aba]:
    from openpyxl import load_workbook

    with zipfile.ZipFile(io.BytesIO(dados)) as pacote:
        _conferir_tamanho(pacote, "xl/")
        tem_formula = any(
            re.search(rb"<(?:\w+:)?f[ >/]", pacote.read(n))
            for n in pacote.namelist() if n.startswith("xl/worksheets/") and n.endswith(".xml")
        )
    # Por BytesIO: o openpyxl recusa pela extensao, e a extensao pode mentir.
    livro = load_workbook(io.BytesIO(dados), data_only=True)
    formulas = load_workbook(io.BytesIO(dados)) if tem_formula else None

    abas = []
    for folha in livro.worksheets:
        aba = _Aba(folha.title, ativa=folha is livro.active, epoca=livro.epoch, folha=folha)
        por_linha: dict[int, dict[int, object]] = {}
        # _cells, e nao iter_rows: iter_rows cria celula ate o canto da folha.
        for (linha, coluna), celula in folha._cells.items():
            if not _vazio(celula.value):
                por_linha.setdefault(linha, {})[coluna] = celula.value
        if formulas is not None:
            for (linha, coluna), celula in formulas[folha.title]._cells.items():
                if celula.data_type != "f":
                    continue
                lida = folha._cells.get((linha, coluna))
                # Formula que devolveu texto vazio vem com tipo "str"; sem
                # resultado salvo, a celula fica com o tipo padrao e sem valor.
                if lida is None or (lida.value is None and lida.data_type == "n"):
                    formula = getattr(celula.value, "text", celula.value)
                    por_linha.setdefault(linha, {})[coluna] = str(formula or "=")
                    aba.sem_valor.add((linha, coluna))
        for linha in sorted(por_linha):
            celulas = por_linha[linha]
            aba.linhas.append((linha, [celulas.get(c) for c in range(1, max(celulas) + 1)]))
        aba.mescladas = [(m.min_row, m.min_col, m.max_row, m.max_col) for m in folha.merged_cells.ranges]
        aba.escondidas = {n for n, d in folha.row_dimensions.items() if d.hidden and n in por_linha}
        abas.append(aba)
    return abas


_ODF = "{urn:oasis:names:tc:opendocument:xmlns:%s:1.0}"
_TABELA, _TEXTO, _OFFICE = _ODF % "table", _ODF % "text", _ODF % "office"


def _texto_ods(paragrafo) -> str:
    partes = [paragrafo.text or ""]
    for filho in paragrafo:
        if filho.tag == _TEXTO + "s":
            partes.append(" " * int(filho.get(_TEXTO + "c", 1)))
        elif filho.tag == _TEXTO + "tab":
            partes.append("\t")
        elif filho.tag == _TEXTO + "line-break":
            partes.append("\n")
        elif filho.tag != _OFFICE + "annotation":  # comentario nao e conteudo
            partes.append(_texto_ods(filho))
        partes.append(filho.tail or "")
    return "".join(partes)


def _valor_ods(celula):
    tipo = celula.get(_OFFICE + "value-type")
    escrito = "\n".join(_texto_ods(p) for p in celula if p.tag == _TEXTO + "p")
    if tipo in ("float", "currency", "percentage"):
        return _numero(celula.get(_OFFICE + "value", "0"))
    if tipo == "date":
        bruto = celula.get(_OFFICE + "date-value", "")
        try:
            data = dt.datetime.fromisoformat(bruto.rstrip("Z")[:26])
            return data.replace(tzinfo=None)
        except ValueError:
            return escrito or bruto
    if tipo == "boolean":
        return celula.get(_OFFICE + "boolean-value") == "true"
    if tipo == "string":
        return escrito or celula.get(_OFFICE + "string-value")
    return escrito or None


def _ler_ods(dados: bytes, compactado: bool = True) -> list[_Aba]:
    if compactado:
        with zipfile.ZipFile(io.BytesIO(dados)) as pacote:
            _conferir_tamanho(pacote, "content.xml")
            fonte = io.BytesIO(pacote.read("content.xml"))
    else:
        fonte = io.BytesIO(dados)

    abas: list[_Aba] = []
    aba = tabela = None
    numero = total = 0
    for evento, no in ElementTree.iterparse(fonte, events=("start", "end")):
        if evento == "start":
            if no.tag == _TABELA + "table" and aba is None:
                aba, tabela, numero = _Aba(no.get(_TABELA + "name", "Planilha")), no, 0
            continue
        if aba is None:
            continue
        if no is tabela:
            abas.append(aba)
            aba = tabela = None
            no.clear()
            continue
        if no.tag != _TABELA + "table-row":
            continue

        vezes = int(no.get(_TABELA + "number-rows-repeated", 1))
        valores: list = []
        pendentes = 0  # vazias que so entram se vier algo depois delas
        for celula in no:
            if celula.tag not in (_TABELA + "table-cell", _TABELA + "covered-table-cell"):
                continue
            repete = int(celula.get(_TABELA + "number-columns-repeated", 1))
            valor = _valor_ods(celula)
            formula = celula.get(_TABELA + "formula")
            inicio = len(valores) + pendentes + 1
            sem_valor = bool(formula) and not celula.get(_OFFICE + "value-type")
            if sem_valor and valor is None:
                valor = formula
                aba.sem_valor.update((numero + 1, inicio + k) for k in range(min(repete, 100)))
            linhas = int(celula.get(_TABELA + "number-rows-spanned", 1))
            colunas = int(celula.get(_TABELA + "number-columns-spanned", 1))
            if linhas > 1 or colunas > 1:
                aba.mescladas.append((numero + 1, inicio, numero + linhas, inicio + colunas - 1))
            if _vazio(valor):
                pendentes += repete
                continue
            repete = min(repete, COLUNAS_NO_EXCEL - inicio + 1)
            valores += [None] * pendentes + [valor] * repete
            pendentes = 0
        if valores:
            total += len(valores) * vezes
            if total > MAXIMO_DE_CELULAS:
                raise _Ajuda("grande_demais", "Essa planilha repete o mesmo conteúdo em linhas demais. "
                             "Copie só a parte com os clientes para uma planilha nova e me mande.")
            aba.linhas += [(numero + 1 + k, list(valores)) for k in range(vezes)]
            if no.get(_TABELA + "visibility", "visible") != "visible":
                aba.escondidas.update(range(numero + 1, numero + 1 + vezes))
        numero += vezes
        no.clear()
    for indice, aba in enumerate(abas):
        aba.ativa = indice == 0
    return abas


def _ler_csv(dados: bytes) -> tuple[list[_Aba], str, str]:
    """Testa cada separador e fica com o que faz os titulos aparecerem."""
    texto, codificacao = _decodificar(dados)
    marca = re.match(r"sep=(.)\r?\n", texto, re.I)
    if marca:
        texto = texto[marca.end():]
    melhor, nota_melhor, melhor_separador = None, (-1, -1), ";"
    for separador in ([marca[1]] if marca else [";", "\t", ",", "|"]):
        try:
            lidas = list(csv.reader(io.StringIO(texto, newline=""), delimiter=separador))
        except csv.Error:
            continue
        aba = _Aba("CSV")
        aba.linhas = [(n, v) for n, v in enumerate(lidas, 1) if any(not _vazio(c) for c in v)]
        achado = _achar_titulo(aba)
        nota = (2 if achado and achado[2] else 1 if achado else 0, aba.largura)
        if nota > nota_melhor:
            melhor, nota_melhor, melhor_separador = aba, nota, separador
    if melhor is None:
        raise _corrompido()

    # Aspas sem par engolem clientes inteiros para dentro de uma celula so, e
    # separador solto no nome empurra as colunas. Nos dois casos o arquivo
    # "abre", com dado no lugar errado.
    achado = _achar_titulo(melhor)
    if achado:
        titulo, largura = achado[0], len(achado[1])
        for numero, valores in melhor.linhas:
            if any(v.count(melhor_separador) >= 2 and ("\n" in v or len(valores) < largura) for v in valores):
                raise _Ajuda("aspas_sobrando", f"Tem uma aspa sobrando perto da linha {numero}, e ela juntou "
                             "vários clientes num só. Tire essa aspa e me mande de novo. Pode corrigir?")
        tortas = [n for n, v in melhor.linhas if n > titulo and any(not _vazio(c) for c in v[largura:])]
        if tortas:
            raise _Ajuda("colunas_tortas", f"Tem mais informação do que títulos {_na_linha(tortas)}, então as "
                         "colunas saíram do lugar. Baixe a planilha em .xlsx, que não tem esse problema, "
                         "e me mande.")
    return [melhor], codificacao, melhor_separador


class _TabelasHtml(HTMLParser):
    """Tira as tabelas de uma pagina, respeitando colspan e rowspan."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.abas: list[_Aba] = []
        self._pilha: list[dict] = []
        self._calado = 0

    def _fechar_celula(self):
        t = self._pilha[-1]
        if t["celula"] is None:
            return
        texto, linhas, colunas = t["celula"]
        t["celula"] = None
        texto = re.sub(r"[ \t\r\n]+", " ", "".join(texto)).strip()
        linha, coluna = t["linha"], 1
        while (linha, coluna) in t["ocupadas"]:
            coluna += 1
        for i in range(linhas):
            for j in range(colunas):
                t["ocupadas"].add((linha + i, coluna + j))
        t["valores"][(linha, coluna)] = texto
        if linhas > 1 or colunas > 1:
            t["mescladas"].append((linha, coluna, linha + linhas - 1, coluna + colunas - 1))

    def handle_starttag(self, tag, atributos):
        if tag in ("script", "style"):
            self._calado += 1
        elif tag == "table":
            self._pilha.append({"linha": 0, "celula": None, "ocupadas": set(), "valores": {},
                                "mescladas": []})
        elif self._pilha:
            t = self._pilha[-1]
            if tag == "tr":
                self._fechar_celula()
                t["linha"] += 1
            elif tag in ("td", "th"):
                self._fechar_celula()
                t["linha"] = t["linha"] or 1
                dados = dict(atributos)

                def quanto(nome, teto):
                    valor = str(dados.get(nome) or "1").strip()
                    return min(max(int(valor), 1), teto) if valor.isdigit() else 1

                t["celula"] = ([], quanto("rowspan", 5000), quanto("colspan", 200))
            elif tag == "br" and t["celula"]:
                t["celula"][0].append(" ")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self._calado = max(0, self._calado - 1)
        elif not self._pilha:
            return
        elif tag in ("td", "th", "tr"):
            self._fechar_celula()
        elif tag == "table":
            self._fechar_tabela()

    def handle_data(self, texto):
        if self._pilha and self._pilha[-1]["celula"] and not self._calado:
            self._pilha[-1]["celula"][0].append(texto)

    def _fechar_tabela(self):
        self._fechar_celula()
        t = self._pilha.pop()
        por_linha: dict[int, dict[int, str]] = {}
        for (linha, coluna), texto in t["valores"].items():
            if texto:
                por_linha.setdefault(linha, {})[coluna] = texto
        if por_linha:
            aba = _Aba(f"Tabela {len(self.abas) + 1}", mescladas=t["mescladas"], ativa=not self.abas)
            aba.linhas = [(n, [c.get(i) for i in range(1, max(c) + 1)])
                          for n, c in sorted(por_linha.items())]
            self.abas.append(aba)

    def close(self):
        super().close()
        while self._pilha:
            self._fechar_tabela()


def _ler_html(dados: bytes) -> list[_Aba]:
    declarada = re.search(rb"charset=[\"']?([\w-]+)", dados[:4096], re.I)
    texto = None
    if declarada:
        try:
            texto = dados.decode(declarada[1].decode("ascii"))
        except (LookupError, UnicodeDecodeError):
            pass
    leitor = _TabelasHtml()
    leitor.feed(texto if texto is not None else _decodificar(dados)[0])
    leitor.close()
    if not leitor.abas:
        raise _Ajuda("pagina_sem_tabela", "Esse arquivo é uma página da internet, sem planilha dentro. Isso "
                     "acontece quando o download falha ou o sistema pede para entrar de novo. Baixe outra vez.")
    return leitor.abas


def _achar_libreoffice() -> list[str] | None:
    """O comando do LibreOffice instalado, ou None."""
    candidatos = []
    for variavel in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432", "LOCALAPPDATA"):
        base = os.environ.get(variavel)
        if base:
            for pasta in (Path(base), Path(base) / "Programs"):
                candidatos.append(pasta / "LibreOffice" / "program")
    if sys.platform == "win32":
        import winreg

        for raiz in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            for chave in (r"SOFTWARE\LibreOffice\UNO\InstallPath",
                          r"SOFTWARE\WOW6432Node\LibreOffice\UNO\InstallPath"):
                try:
                    candidatos.append(Path(winreg.QueryValue(raiz, chave)))
                except OSError:
                    pass
    for pasta in candidatos:
        for nome in ("soffice.com", "soffice.exe"):  # o .com espera terminar
            if (pasta / nome).is_file():
                return [str(pasta / nome)]
    achado = shutil.which("soffice") or shutil.which("libreoffice")
    return [achado] if achado else None


def _converter(dados: bytes, extensao: str) -> bytes:
    """
    Passa o arquivo pelo LibreOffice, sem janela, e devolve o .xlsx.

    O perfil proprio e obrigatorio: com o LibreOffice da atendente aberto, uma
    segunda chamada no mesmo perfil so avisa o primeiro e nao converte nada.
    """
    comando = _achar_libreoffice()
    if comando is None:
        raise _Ajuda("sem_libreoffice", "Essa planilha está no formato antigo do Excel, e não achei o "
                     "LibreOffice neste computador para converter. Abra ela no programa de planilha, use "
                     "Arquivo, Salvar como, Excel (.xlsx) e me mande a nova.")
    falhou = _Ajuda("conversao_falhou", "Essa planilha está no formato antigo do Excel e a conversão não "
                    "funcionou. Abra ela no LibreOffice, use Arquivo, Salvar como, Excel (.xlsx) e me "
                    "mande a nova.")
    with tempfile.TemporaryDirectory(prefix="ana-", ignore_cleanup_errors=True) as temporaria:
        pasta = Path(temporaria)
        entrada = pasta / f"entrada{extensao}"
        entrada.write_bytes(dados)
        saida = pasta / "saida"
        saida.mkdir()
        try:
            processo = subprocess.Popen(
                [*comando, f"-env:UserInstallation={(pasta / 'perfil').as_uri()}", "--headless",
                 "--nologo", "--norestore", "--convert-to", "xlsx", "--outdir", str(saida), str(entrada)],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except OSError:
            raise falhou from None
        try:
            processo.wait(TEMPO_LIBREOFFICE)
        except subprocess.TimeoutExpired:
            # O soffice abre outro processo por baixo; matar so o primeiro
            # deixaria o segundo rodando. So a arvore que ESTA funcao abriu.
            if sys.platform == "win32":
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(processo.pid)],
                               capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
            processo.kill()
            processo.wait()
            raise falhou from None
        pronto = saida / "entrada.xlsx"
        if not pronto.is_file():
            raise falhou
        return pronto.read_bytes()


def _ler_abas(dados: bytes, formato: str, laudo: Laudo) -> list[_Aba]:
    try:
        if formato in ("xlsx", "xlsm"):
            return _ler_xlsx(dados)
        if formato in ("ods", "fods"):
            return _ler_ods(dados, compactado=formato == "ods")
        if formato == "html":
            return _ler_html(dados)
        if formato == "csv":
            abas, codificacao, separador = _ler_csv(dados)
            nomes = {";": "ponto e vírgula", ",": "vírgula", "\t": "tabulação"}
            laudo.formato_nome += f", separado por {nomes.get(separador, separador)}, em {codificacao}"
            return abas
        extensao = ".xlsb" if dados[:2] == b"PK" else f".{formato}"
        return _ler_xlsx(_converter(dados, extensao))
    except _Ajuda:
        raise
    except Exception:
        # Arquivo danificado quebra em lugares demais para listar um a um.
        raise _corrompido() from None


# ---------------------------------------------------------------------------
# Titulos e colunas
# ---------------------------------------------------------------------------

def _nota(titulo, campo: str) -> float:
    """
    O quanto um titulo parece ser daquele campo (0 = nao e).

    O planilha.py aceita qualquer comeco em comum, e ai uma coluna "N" passa
    por Nome. Aqui o titulo exato ganha do parecido, e abreviacao so vale com
    tres letras ou mais.
    """
    t = pl.normalizar(titulo)
    if not t:
        return 0
    candidatos = [pl.normalizar(c) for c in pl.COLUNAS[campo]]
    if t in candidatos:
        return 4 - candidatos.index(t) / 10
    if t in SINONIMOS.get(campo, ()):
        return 3
    if any(t.startswith(c) for c in candidatos):
        return 2
    return 1 if len(t) >= 3 and any(c.startswith(t) for c in candidatos) else 0


def _mapear(titulos: list) -> dict[str, int]:
    mapa: dict[str, int] = {}
    for campo in pl.COLUNAS:
        notas = [(_nota(t, campo), -i) for i, t in enumerate(titulos) if i not in mapa.values()]
        nota, indice = max(notas, default=(0, 0))
        if nota:
            mapa[campo] = -indice
    return mapa


def _achar_titulo(aba: _Aba) -> tuple[int, list, bool] | None:
    """(numero da linha, titulos, tem contrato e nome) ou None."""
    parcial = None
    for numero, valores in aba.linhas[:PROCURAR_TITULO_ATE]:
        textos = [v if isinstance(v, str) else None for v in valores]
        mapa = _mapear(textos)
        if "contrato" in mapa and "nome" in mapa:
            return numero, valores, True
        if parcial is None and len(mapa) >= 2:
            parcial = (numero, valores, False)
    return parcial


def _escolher_aba(abas: list[_Aba], pedida: str | None, laudo: Laudo) -> tuple[_Aba, int, list]:
    laudo.abas = [a.nome for a in abas]
    if pedida is not None:
        abas = [a for a in abas if a.nome == pedida]
        if not abas:
            raise _Ajuda("aba_nao_existe", f"Não achei a aba \"{pedida}\". As abas são: {_lista(laudo.abas)}. "
                         "Qual delas eu uso?")
    if not any(a.linhas for a in abas):
        raise _Ajuda("planilha_vazia", "A planilha está vazia, não tem nenhum cliente. É o arquivo certo?")

    achados = [(a, _achar_titulo(a)) for a in abas]
    servem = [(a, t) for a, t in achados if t and t[2]]
    com_gente = [(a, t) for a, t in servem if any(n > t[0] for n, _ in a.linhas)]
    if len(com_gente) > 1:
        nomes = _lista([f"\"{a.nome}\"" for a, _ in com_gente])
        raise _Ajuda("duas_abas", f"Mais de uma aba tem lista de clientes: {nomes}. Qual delas é para o robô "
                     "usar?")
    if com_gente:
        aba, titulo = com_gente[0]
        return aba, titulo[0], titulo[1]
    if servem:
        raise _Ajuda("sem_clientes", "A planilha só tem a linha de títulos, sem nenhum cliente. É o arquivo "
                     "certo?")

    parciais = [(a, t) for a, t in achados if t]
    if parciais:
        aba, (numero, titulos, _) = parciais[0]
        falta = [c for c in pl.OBRIGATORIAS if c not in _mapear(titulos)]
        nomes = " e ".join(f"\"{TITULO_CERTO[c]}\"" for c in falta)
        existentes = _lista([str(t) for t in titulos if not _vazio(t)], 12)
        raise _Ajuda("coluna_ausente", f"Não achei a coluna {nomes}. Os títulos da linha {numero} são: "
                     f"{existentes}. Se ela está com outro nome, qual é? Se não existe, coloque na planilha e "
                     "me mande de novo.")
    raise _Ajuda("sem_titulos", "Não achei a linha com os títulos das colunas. O robô precisa de uma linha com "
                 "pelo menos Contrato, Nome, Responsável e Data de fim. Essa é a planilha de renovações?")


# ---------------------------------------------------------------------------
# Contrato e data
# ---------------------------------------------------------------------------

ERROS_DE_FORMULA = {"#N/A", "#N/D", "#REF!", "#VALUE!", "#VALOR!", "#NAME?", "#NOME?", "#DIV/0!",
                    "#NUM!", "#NÚM!", "#NULL!", "#NULO!"}


def ler_contrato(valor) -> tuple[str | None, bool]:
    """
    (contrato so com digitos, se precisou arrumar). None = nao da para ter
    certeza de que numero e. Celula vazia devolve ("", False).
    """
    if _vazio(valor):
        return "", False
    if isinstance(valor, bool):
        return None, False
    if isinstance(valor, (int, float)):
        if valor != valor or valor <= 0 or valor >= 1e10 or valor != int(valor):
            return None, False
        # 12345.0 o robo ja entende, mas o resultado.py le como 123450.
        return str(int(valor)), isinstance(valor, float)
    if not isinstance(valor, str):
        return None, False

    texto = _limpo(valor).lstrip("'\u2019`").strip()
    texto = re.sub(r"\s+", " ", texto)
    digitos = None
    if re.fullmatch(r"\d+", texto):
        digitos = texto
    elif re.fullmatch(r"[1-9]\d{0,2}(?:[. ]\d{3})+(?:,0{1,2})?", texto):
        digitos = re.sub(r"\D", "", texto.split(",")[0])
    elif re.fullmatch(r"\d+[.,]0{1,2}", texto):
        digitos = re.split(r"[.,]", texto)[0]
    else:
        # 1,2345E+04 guarda todos os digitos. 1,23E+04 ja perdeu os ultimos.
        potencia = re.fullmatch(r"(\d)(?:[.,](\d+))?[eE]\+?(\d{1,2})", texto)
        if potencia and len(potencia[2] or "") >= int(potencia[3]):
            casas = potencia[2] or ""
            if not casas[int(potencia[3]):].strip("0"):
                digitos = potencia[1] + casas[:int(potencia[3])]
    if digitos is not None:
        digitos = digitos.lstrip("0")
    if not digitos or len(digitos) > 10:
        return None, False
    return digitos, digitos != str(valor)


MESES_ESCRITOS = {pl.normalizar(nome): numero for numero, nome in config.MESES.items()}


def _montar_data(ano, mes, dia) -> dt.date | None:
    ano = int(ano)
    try:
        return dt.date(ano + 2000 if ano < 100 else ano, int(mes), int(dia))
    except ValueError:
        return None


def _ler_data(valor, epoca: dt.datetime) -> tuple[str, dt.date | None]:
    """
    (jeito, data). O jeito e: vazia, real, brasileira, americana, segura
    (escrita de um modo sem duvida), serial ou duvida.
    """
    if _vazio(valor):
        return "vazia", None
    jeito, data = "duvida", None
    if isinstance(valor, dt.datetime):
        jeito, data = "real", valor.date()
    elif isinstance(valor, dt.date):
        jeito, data = "real", valor
    elif isinstance(valor, bool):
        pass
    elif isinstance(valor, (int, float)) or re.fullmatch(r"\d{5}(?:[.,]0+)?", _limpo(valor)):
        numero = float(_limpo(valor).replace(",", "."))
        if 0 < numero < 100_000:
            jeito, data = "serial", (epoca + dt.timedelta(days=int(numero))).date()
    elif isinstance(valor, str):
        texto = re.sub(r"[T ]\d{1,2}:\d{2}(?::\d{2}(?:\.\d+)?)?$", "", _limpo(valor).lstrip("'"))
        iso = re.fullmatch(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", texto)
        curta = re.fullmatch(r"(\d{1,2})[-/. ](\d{1,2})[-/. ](\d{4}|\d{2})", texto)
        escrita = re.fullmatch(r"(\d{1,2})(?:º)?(?: de |[-/. ])([^\W\d_]{3,9})\.?(?: de |[-/. ])(\d{4}|\d{2})",
                               texto, re.I)
        if iso:
            jeito, data = "segura", _montar_data(*iso.groups())
        elif curta:
            jeito, data = "brasileira", _montar_data(curta[3], curta[2], curta[1])
            if data is None:
                jeito, data = "americana", _montar_data(curta[3], curta[1], curta[2])
        elif escrita:
            nome = pl.normalizar(escrita[2])
            mes = [n for m, n in MESES_ESCRITOS.items() if m == nome or (len(nome) == 3 and m[:3] == nome)]
            if mes:
                jeito, data = "segura", _montar_data(escrita[3], mes[0], escrita[1])
    if data is None or data.year not in ANOS_PLAUSIVEIS:
        return "duvida", None
    return jeito, data


def _examinar_datas(modelo: _Modelo, laudo: Laudo) -> None:
    """Le a coluna de data inteira de uma vez: e o conjunto que denuncia o formato."""
    # Com o mes informado por fora, o robo nem olha a data.
    trava = AVISO if config.MES_PREVISAO else IMPEDE
    coluna = modelo.colunas.get("data_fim")
    if coluna is None:
        if not config.MES_PREVISAO:
            laudo.anotar("sem_data_fim", IMPEDE, "Não achei a coluna com a data de fim da fidelidade. É dela que "
                         "o robô tira o mês da previsão. Qual coluna tem essa data? Se não tem, inclua com o "
                         "título Data_Fim.")
        return
    laudo.tem_data_fim = True
    titulo = str(modelo.titulos[coluna] or "")
    if pl.normalizar(titulo) == "data":
        laudo.anotar("data_generica", trava, "Tem uma coluna chamada só \"Data\". Ela é a data de fim da "
                     "fidelidade? Se for, mude o título para Data_Fim e me mande de novo.")

    lidas = [(n, v[coluna], *_ler_data(v[coluna], modelo.aba.epoca)) for n, v in modelo.linhas]
    por_jeito: dict[str, list] = {}
    for item in lidas:
        por_jeito.setdefault(item[2], []).append(item)

    curtas = por_jeito.get("brasileira", [])
    certas = [d for *_, d in curtas if d.day > 12]        # so existem em dia/mes
    dubias = [(n, v, d) for n, v, _, d in curtas if d.day <= 12 and d.day != d.month]
    reais = [d for *_, d in por_jeito.get("real", [])]
    mostrar = lambda d: d.strftime("%d/%m/%Y")

    if por_jeito.get("americana"):
        numero, valor = por_jeito["americana"][0][:2]
        laudo.anotar("data_americana", trava, f"A data {valor} (linha {numero}) está com o mês antes do dia, do "
                     "jeito americano, então não tenho certeza de nenhuma data dessa coluna. Pode conferir as "
                     "datas e deixar como dia/mês/ano?")
        return
    if dubias and len(dubias) >= 3 and not certas and len({d.day for *_, d in dubias}) == 1 \
            and len({d.month for *_, d in dubias}) >= 3:
        numero, valor, data = dubias[0]
        laudo.anotar("data_ambigua", trava, f"Fiquei em dúvida nas datas: {valor} (linha {numero}) é {data.day} "
                     f"de {config.MESES[data.month].lower()} ou {data.month} de "
                     f"{config.MESES[data.day].lower()}? Pode conferir e me mandar com dia/mês/ano?")
        return
    if certas and not dubias and reais and all(d.day <= 12 for d in reais) and len(reais) >= 2:
        # Assinatura de CSV brasileiro aberto num programa em ingles: 25/08
        # sobra como texto e 05/08 vira 8 de maio, calado.
        laudo.anotar("data_trocada", trava, "Parece que o programa trocou o dia pelo mês em parte das datas (as "
                     "de dia 1 a 12). Baixe a planilha do sistema de novo, em .xlsx, ou confira a coluna de data. "
                     "Qual é o mês certo dessa lista?")
        return
    if por_jeito.get("duvida"):
        ruins = por_jeito["duvida"]
        laudo.anotar("data_invalida", trava, f"Não entendi a data {_na_linha([i[0] for i in ruins])} (está "
                     f"escrito \"{ruins[0][1]}\"). Qual é a data certa?")

    vazias = por_jeito.get("vazia", [])
    if vazias and len(vazias) == len(lidas):
        laudo.anotar("data_vazia", trava, "A coluna da data de fim está toda vazia, e é dela que o robô tira o "
                     "mês. Pode preencher e me mandar de novo?")
    elif vazias:
        laudo.anotar("data_faltando", AVISO, f"Falta a data de fim {_na_linha([i[0] for i in vazias])}. O robô "
                     "vai pular esses clientes.")

    if dubias and not certas:
        numero, valor, data = dubias[0]
        laudo.anotar("data_confirmar", AVISO, f"Li as datas como dia/mês/ano: {valor} é {data.day} de "
                     f"{config.MESES[data.month].lower()}. Se não for isso, me avise antes de usar.")

    # Do que o planilha.py nao entende sozinho, grava como data de verdade.
    trocar = {n: d for n, v, jeito, d in lidas if d and pl._para_data(v) != d}
    if trocar:
        for numero, valores in modelo.linhas:
            if numero in trocar:
                valores[coluna] = dt.datetime.combine(trocar[numero], dt.time())
        seriais = [n for n, _, jeito, _ in lidas if jeito == "serial"]
        exemplo = next((n, v) for n, v, *_ in lidas if n in trocar)
        laudo.anotar("data_formato", CONSERTO, f"{_plural(len(trocar), 'data está', 'datas estão')} num formato "
                     f"que o robô não lê (linha {exemplo[0]}: {exemplo[1]}).")
        modelo.mudancas.append(
            f"Arrumei {_plural(len(trocar), 'data', 'datas')}. Exemplo: {exemplo[1]} virou "
            f"{mostrar(trocar[exemplo[0]])}."
            + (" O número era o jeito interno de a planilha guardar a data." if seriais else ""))
    meses = Counter((d.year, d.month) for *_, d in lidas if d)
    laudo.meses = {f"{config.MESES[m]} {a}": q for (a, m), q in sorted(meses.items())}


# ---------------------------------------------------------------------------
# A analise
# ---------------------------------------------------------------------------

_TOTAL = re.compile(r"(?:sub)?total(?: geral)?(?: de (?:clientes|contratos|linhas|assinantes|registros|"
                    r"renova\w+))?[\s:=]*[\d.]*", re.I)


def _e_total(valores: list, colunas: dict[str, int]) -> bool:
    """Linha de soma no pe. Um cliente chamado TOTAL ALGUMA COISA nao cai aqui."""
    def tem(campo):
        i = colunas.get(campo)
        return i is not None and i < len(valores) and not _vazio(valores[i])

    if not any(isinstance(v, str) and _TOTAL.fullmatch(_limpo(v)) for v in valores):
        return False
    if any(tem(c) for c in ("cpf_cnpj", "telefones", "email", "responsavel")):
        return False
    nome = valores[colunas["nome"]] if tem("nome") else None
    return nome is None or bool(_TOTAL.fullmatch(_limpo(nome))) or not isinstance(nome, str)


def _desfazer_mescladas(modelo: _Modelo, laudo: Laudo) -> None:
    """
    Celula mesclada so tem valor na primeira linha. Responsavel, aberto e data
    valem visivelmente para todas, entao repetem. Contrato e nome, nao: duas
    linhas dividindo um contrato pode ser um cliente so.
    """
    numeros = {n: v for n, v in modelo.linhas}
    repetidas = 0
    for linha1, coluna1, linha2, _ in modelo.aba.mescladas:
        if linha2 == linha1:
            continue
        # linha2 pode ser enorme; so interessam as linhas que existem.
        dentro = [n for n in numeros if linha1 <= n <= linha2]
        campo = next((c for c in CAMPOS_CHAVE if modelo.colunas.get(c) == coluna1 - 1), None)
        if campo is None or len(dentro) < 2 or dentro[0] != linha1:
            continue
        if campo in ("contrato", "nome"):
            laudo.anotar("contrato_mesclado", IMPEDE, f"A célula {NOME_DO_CAMPO[campo]} está mesclada das linhas "
                         f"{dentro[0]} a {dentro[-1]}. É um cliente só ou são clientes diferentes? Desfaça a "
                         "mesclagem, preencha cada linha e me mande de novo.")
            continue
        valor = numeros[dentro[0]][coluna1 - 1]
        if _vazio(valor):
            continue
        for numero in dentro[1:]:
            if _vazio(numeros[numero][coluna1 - 1]):
                numeros[numero][coluna1 - 1] = valor
                repetidas += 1
    if repetidas:
        laudo.anotar("celulas_mescladas", CONSERTO, "Tem célula mesclada valendo para vários clientes, e o robô só "
                     "enxerga a primeira linha dela.")
        modelo.mudancas.append(f"Desfiz as células mescladas e repeti o valor em "
                               f"{_plural(repetidas, 'linha', 'linhas')}.")


def _conferir_colunas_iguais(modelo: _Modelo, laudo: Laudo) -> None:
    """Duas colunas servindo igualmente bem ao mesmo campo: quem escolhe e a pessoa."""
    for campo in CAMPOS_CHAVE:
        usada = modelo.colunas.get(campo)
        if usada is None:
            continue
        nota = _nota(modelo.titulos[usada], campo)
        outras = [i for i, t in enumerate(modelo.titulos)
                  if i != usada and i not in modelo.colunas.values() and _nota(t, campo) == nota]

        def conteudo(i):
            return [_limpo(pl._texto_de_celula(v[i])) for _, v in modelo.linhas]

        for outra in outras:
            if any(conteudo(outra)) and conteudo(outra) != conteudo(usada):
                laudo.anotar("duas_colunas", IMPEDE, f"Achei duas colunas que podem ser a {NOME_DO_CAMPO[campo]}: "
                             f"\"{modelo.titulos[usada]}\" (coluna {_letra(usada)}) e "
                             f"\"{modelo.titulos[outra]}\" (coluna {_letra(outra)}). Qual é a certa? Mude o "
                             "título da outra e me mande de novo.")
                break


def _examinar_contratos(modelo: _Modelo, laudo: Laudo) -> dict[int, str]:
    """Valida e arruma a coluna de contrato. Devolve {linha: contrato}."""
    coluna = modelo.colunas["contrato"]
    bons: dict[int, str] = {}
    vazios, ruins, arrumados = [], [], []
    for numero, valores in modelo.linhas:
        bruto = valores[coluna]
        if (numero, coluna + 1) in modelo.aba.sem_valor:
            continue  # ja anotado como formula sem resultado
        contrato, arrumou = ler_contrato(bruto)
        if contrato is None:
            ruins.append((numero, bruto))
        elif not contrato:
            vazios.append(numero)
        else:
            bons[numero] = contrato
            if arrumou:
                arrumados.append((numero, bruto, contrato))
            valores[coluna] = int(contrato)

    if vazios and len(vazios) == len(modelo.linhas):
        laudo.anotar("contrato_vazio", IMPEDE, "A coluna do contrato está toda vazia. O robô procura o cliente por "
                     "esse número. Pode baixar a planilha de novo ou preencher?")
    elif vazios:
        laudo.anotar("contrato_faltando", AVISO, f"Falta o número do contrato {_na_linha(vazios)}. O robô vai pular "
                     "o que não tiver contrato.")
    if ruins:
        numero, bruto = ruins[0]
        onde = _na_linha([n for n, _ in ruins])
        texto = str(bruto)
        if isinstance(bruto, float) or re.search(r"\d[eE]\+?\d", texto):
            laudo.anotar("contrato_perdeu_digitos", IMPEDE, f"O número do contrato perdeu dígitos {onde} (aparece "
                         f"{texto}). Isso acontece quando o arquivo é aberto e salvo no formato errado. Qual é o "
                         "número certo? O melhor é baixar a planilha de novo.")
        elif len(re.sub(r"\D", "", texto)) >= 11:
            laudo.anotar("contrato_parece_cpf", IMPEDE, f"Na coluna do contrato tem número comprido demais {onde}, "
                         "parece CPF, CNPJ ou telefone. As colunas estão trocadas?")
        else:
            laudo.anotar("contrato_invalido", IMPEDE, f"O contrato não é um número só {onde} (está escrito "
                         f"\"{texto[:40]}\"). Qual é o número certo?")
    if arrumados:
        numero, bruto, contrato = arrumados[0]
        laudo.anotar("contrato_formato", CONSERTO, f"{_plural(len(arrumados), 'contrato está', 'contratos estão')} num "
                     f"formato que atrapalha a busca (linha {numero}: {bruto}).")
        modelo.mudancas.append(f"Deixei {_plural(len(arrumados), 'contrato', 'contratos')} só com o número. "
                               f"Exemplo: {_limpo(bruto)} virou {contrato}.")

    repetidos: dict[str, list[int]] = {}
    for numero, contrato in bons.items():
        repetidos.setdefault(contrato, []).append(numero)
    repetidos = {c: n for c, n in repetidos.items() if len(n) > 1}
    if repetidos:
        exemplos = _lista([f"{c} (linhas {_lista(n, 4)})" for c, n in repetidos.items()], 4)
        laudo.anotar("contrato_repetido", AVISO, f"Tem contrato repetido: {exemplos}. Não apaguei nada. O robô "
                     "abriria uma vez para cada linha, então confira antes e deixe só a linha certa.")
    return bons


def _examinar_responsavel(modelo: _Modelo, laudo: Laudo) -> None:
    coluna = modelo.colunas.get("responsavel")
    if coluna is None:
        laudo.anotar("sem_responsavel", IMPEDE, "Não achei a coluna Responsável, e sem ela o robô não sabe quais "
                     "clientes são seus. Qual coluna tem o nome da atendente? Mude o título dela para Responsavel "
                     "ou inclua a coluna.")
        return
    formas: dict[str, set[str]] = {}
    for _, valores in modelo.linhas:
        valor = valores[coluna]
        if _vazio(valor):
            laudo.sem_responsavel += 1
            continue
        escrito = str(valor)
        laudo.atendentes[escrito] = laudo.atendentes.get(escrito, 0) + 1
        formas.setdefault(pl.normalizar(escrito), set()).add(escrito)
    if not laudo.atendentes:
        laudo.anotar("responsavel_vazio", IMPEDE, "A coluna Responsável está toda vazia, então o robô não abriria "
                     "nenhum cliente. De quem são esses clientes? Preencha a coluna e me mande de novo.")
    elif laudo.sem_responsavel:
        laudo.anotar("responsavel_faltando", AVISO, f"{_plural(laudo.sem_responsavel, 'cliente está', 'clientes estão')} "
                     "sem responsável. O robô vai pular.")
    variados = [f"\"{sorted(v)[0]}\"" for v in formas.values() if len(v) > 1]
    if variados:
        laudo.anotar("responsavel_variado", AVISO, f"O nome {_lista(variados)} aparece escrito de mais de um jeito "
                     "(espaço, maiúscula ou acento). Para o robô é a mesma pessoa, pode usar assim.")


def _examinar_abertos(modelo: _Modelo, laudo: Laudo) -> None:
    """So SIM quer dizer aberto. Um OK ali faria o robo abrir de novo."""
    coluna = modelo.colunas.get("aberto")
    if coluna is None:
        laudo.anotar("sem_aberto", AVISO, "Não tem a coluna Aberto. O robô vai considerar que nenhum cliente foi "
                     "aberto ainda, fora os que ele mesmo já registrou.")
        return
    estranhos = []
    for numero, valores in modelo.linhas:
        texto = pl.normalizar(pl._texto_de_celula(valores[coluna]))
        if texto == pl.normalizar(config.ABERTO_JA_FEITO):
            laudo.ja_abertos += 1
        elif not _vazio(valores[coluna]) and texto not in ("", "nao", "n"):
            estranhos.append((numero, valores[coluna]))
    if estranhos:
        laudo.anotar("aberto_estranho", IMPEDE, f"Na coluna Aberto está escrito \"{str(estranhos[0][1])[:30]}\" "
                     f"{_na_linha([n for n, _ in estranhos])}. O robô só entende SIM. Esses clientes já foram "
                     "abertos? Se sim, troque por SIM; se não, deixe em branco.")
    if modelo.linhas and laudo.ja_abertos == len(modelo.linhas):
        laudo.anotar("tudo_aberto", AVISO, "Todos os clientes já estão marcados com SIM. O robô não vai abrir "
                     "nenhum.")


def _arrumar_titulos(modelo: _Modelo, laudo: Laudo) -> None:
    """Garante que o planilha.py ache as mesmas colunas que a Ana achou."""
    titulos, colunas = modelo.titulos, modelo.colunas
    for campo in CAMPOS_CHAVE:
        i = colunas.get(campo)
        if i is not None and not any(pl._combina(titulos[i], c) for c in pl.COLUNAS[campo]):
            laudo.anotar("titulo_diferente", CONSERTO, f"A coluna {NOME_DO_CAMPO[campo]} está com o título "
                         f"\"{_limpo(titulos[i])}\", que o robô não reconhece.")
            modelo.mudancas.append(f"Mudei o título \"{_limpo(titulos[i])}\" para \"{TITULO_CERTO[campo]}\".")
            titulos[i] = TITULO_CERTO[campo]

    def trocados() -> list[int]:
        """Colunas que o robo pegaria no lugar da certa."""
        lido = pl.mapear_colunas([_limpo(titulos[i] or "") for i in modelo.ordem])
        lido = {c: modelo.ordem[p] for c, p in lido.items()}
        return [lido[c] for c in CAMPOS_CHAVE if c in lido and lido[c] != colunas.get(c)]

    if not trocados():
        return
    laudo.anotar("coluna_confundida", CONSERTO, f"O robô confundiria a coluna \"{_limpo(titulos[trocados()[0]])}\" com "
                 "outra.")
    chaves = [colunas[c] for c in CAMPOS_CHAVE if c in colunas]
    modelo.ordem = chaves + [i for i in modelo.ordem if i not in chaves]
    modelo.mudancas.append("Passei as colunas que o robô usa para o começo, para ele não confundir.")
    for _ in titulos:
        errados = trocados()
        if not errados:
            break
        antigo = _limpo(titulos[errados[0]])
        titulos[errados[0]] = f"Coluna {antigo}"
        modelo.mudancas.append(f"Mudei o título \"{antigo}\" para \"Coluna {antigo}\", só para o robô não confundir.")


def _esperado(modelo: _Modelo) -> list[tuple]:
    """O que o planilha.carregar() tem de devolver, na mesma ordem."""
    def pegar(valores, campo):
        i = modelo.colunas.get(campo)
        return "" if i is None else pl._texto_de_celula(valores[i])

    data = modelo.colunas.get("data_fim")
    return [
        (*(pegar(v, c) for c in ("contrato", "nome", "responsavel", "aberto")),
         None if data is None else pl._para_data(v[data]))
        for _, v in modelo.linhas
    ]


def _lido_pelo_robo(caminho: Path) -> list[tuple]:
    itens, _, _ = pl.carregar(caminho)
    return [(i.contrato, i.nome, i.responsavel, i.aberto, i.data_fim) for i in itens]


def _examinar(caminho: Path, aba_pedida: str | None) -> tuple[Laudo, _Modelo | None]:
    laudo = Laudo(arquivo=caminho.name)
    try:
        dados = _ler_bytes(caminho)
        laudo.formato = formato = _detectar(dados, caminho)
        laudo.formato_nome = FORMATOS[formato]
        abas = _ler_abas(dados, formato, laudo)
        aba, linha_titulo, titulos = _escolher_aba(abas, aba_pedida, laudo)
    except _Ajuda as ajuda:
        laudo.anotar(ajuda.codigo, IMPEDE, ajuda.texto)
        return laudo, None

    laudo.aba, laudo.linha_titulo = aba.nome, linha_titulo
    largura = aba.largura
    titulos = [None if _vazio(t) else t for t in titulos] + [None] * (largura - len(titulos))
    colunas = _mapear([t if isinstance(t, str) else None for t in titulos])
    laudo.colunas = {c: {"coluna": _letra(i), "titulo": _limpo(titulos[i])} for c, i in colunas.items()}

    if _esta_aberto(caminho):
        laudo.anotar("aberto_agora", AVISO, "Essa planilha parece estar aberta em outro programa. Se você mudou algo "
                     "e não salvou, eu não estou vendo. Nesse caso salve, feche e me mande de novo.")

    # Formato
    mudancas: list[str] = []
    extensao = caminho.suffix.lower()
    if extensao not in EXTENSOES[formato]:
        laudo.anotar("extensao_mente", CONSERTO, f"O nome do arquivo termina em \"{extensao or 'nada'}\", mas por "
                     f"dentro ele é {FORMATOS[formato]}.")
    if formato not in ("xlsx", "xlsm"):
        laudo.anotar("formato", CONSERTO, f"O arquivo está no formato {FORMATOS[formato]}. O robô precisa de Excel "
                     "(.xlsx).")
        mudancas.append(f"Passei de {FORMATOS[formato]} para Excel (.xlsx).")
    elif extensao not in EXTENSOES[formato]:
        mudancas.append("Acertei o final do nome do arquivo para .xlsx.")

    # Separa cliente de titulo, total e cabecalho repetido
    acima = [v for n, v in aba.linhas if n < linha_titulo]
    corpo = [(n, list(v) + [None] * (largura - len(v))) for n, v in aba.linhas if n > linha_titulo]
    # Formula arrastada ate o fim da folha deixa linha so com zero. O planilha.py
    # trata como linha em branco; aqui tambem.
    com_conteudo = [(n, v) for n, v in corpo if any(_limpo(c or "") for c in v)]
    em_branco = len(corpo) - len(com_conteudo)
    corpo = com_conteudo
    igual_ao_titulo = [pl.normalizar(t) for t in titulos]
    repetidos = [n for n, v in corpo if [pl.normalizar(x) for x in v] == igual_ao_titulo]
    corpo = [(n, v) for n, v in corpo if n not in repetidos]
    totais = []
    while corpo and _e_total(corpo[-1][1], colunas):
        totais.append(corpo.pop()[0])
    modelo = _Modelo(aba, titulos, list(range(largura)), corpo, colunas,
                     len(acima) + em_branco + len(repetidos) + len(totais), mudancas)

    if linha_titulo != 1:
        laudo.anotar("titulo_fora_do_lugar", CONSERTO, f"Os títulos das colunas estão na linha {linha_titulo}, e o robô "
                     "procura na primeira.")
        mudancas.append("Passei os títulos das colunas para a primeira linha"
                        + (f" e tirei {_plural(len(acima), 'linha', 'linhas')} de cima, que não "
                           f"{'era' if len(acima) == 1 else 'eram'} de cliente." if acima else "."))
    if not aba.ativa:
        laudo.anotar("outra_aba", CONSERTO, f"A lista está na aba \"{aba.nome}\", mas o arquivo abre em outra, e o robô "
                     "só olha a que abre.")
    if len(abas) > 1:
        mudancas.append(f"Deixei só a aba \"{aba.nome}\". As outras continuam no arquivo original.")
    if repetidos:
        laudo.anotar("titulo_repetido", CONSERTO, f"A linha de títulos aparece de novo {_na_linha(repetidos)}.")
        mudancas.append(f"Tirei os títulos repetidos {_na_linha(repetidos)}.")
    if totais:
        laudo.anotar("linha_de_total", CONSERTO, f"Tem linha de total no fim, {_na_linha(totais[::-1])}.")
        mudancas.append("Tirei a linha de total do fim, que não é cliente.")
    if not corpo:
        laudo.anotar("sem_clientes", IMPEDE, "A planilha não tem nenhum cliente embaixo dos títulos. É o arquivo "
                     "certo?")
        return laudo, modelo

    # Formulas sem resultado e erros de formula
    linhas_do_corpo = {n for n, _ in corpo}
    sem_valor = [(n, c) for n, c in sorted(aba.sem_valor) if n in linhas_do_corpo]
    chaves = {colunas[c] + 1: c for c in CAMPOS_CHAVE if c in colunas}
    graves = [(n, c) for n, c in sem_valor if c in chaves]
    if graves:
        laudo.anotar("formula_sem_valor", IMPEDE, f"A coluna \"{_limpo(titulos[graves[0][1] - 1])}\" tem fórmula sem "
                     f"resultado salvo {_na_linha(sorted({n for n, _ in graves}))}. Abra a planilha no LibreOffice, "
                     "salve de novo e me mande. Pode fazer isso?")
    elif sem_valor:
        nomes = sorted({_limpo(titulos[c - 1] or _letra(c - 1)) for _, c in sem_valor})
        laudo.anotar("formula_sem_valor", AVISO, f"Tem fórmula sem resultado salvo na coluna {_lista(nomes)}. O robô "
                     "não usa essa coluna, então pode seguir.")
    for coluna, campo in chaves.items():
        com_erro = [n for n, v in corpo if isinstance(v[coluna - 1], str)
                    and _limpo(v[coluna - 1]).upper() in ERROS_DE_FORMULA]
        if com_erro and campo != "contrato":
            laudo.anotar("formula_com_erro", IMPEDE, f"A coluna \"{_limpo(titulos[coluna - 1])}\" está com erro de "
                         f"fórmula {_na_linha(com_erro)}. Qual é o valor certo?")

    _conferir_colunas_iguais(modelo, laudo)
    _desfazer_mescladas(modelo, laudo)
    contratos = _examinar_contratos(modelo, laudo)

    # Nome
    coluna = colunas["nome"]
    nomes = [(n, v[coluna]) for n, v in corpo]
    sem_nome = [n for n, v in nomes if _vazio(v)]
    numericos = [n for n, v in nomes if not _vazio(v) and not re.search(r"[^\W\d_]", str(v))]
    if len(numericos) > len(nomes) / 2:
        laudo.anotar("nome_numerico", IMPEDE, f"A coluna \"{_limpo(titulos[coluna])}\" tem número em vez de nome. Qual "
                     "coluna tem o nome do cliente?")
    elif numericos:
        laudo.anotar("nome_estranho", AVISO, f"O nome do cliente não tem letras {_na_linha(numericos)}. Dê uma olhada.")
    if sem_nome:
        laudo.anotar("nome_faltando", AVISO, f"Falta o nome do cliente {_na_linha(sem_nome)}. O robô vai pular.")

    _examinar_responsavel(modelo, laudo)
    _examinar_abertos(modelo, laudo)
    _examinar_datas(modelo, laudo)

    # Avisos sobre o que o robo nao usa, mas a atendente vai querer saber
    perdidos = [i for i in range(largura) if i not in [c - 1 for c in chaves] and any(
        isinstance(v[i], str) and re.fullmatch(r"\d[.,]\d+E\+\d+", _limpo(v[i]), re.I) for _, v in corpo)]
    if perdidos:
        laudo.anotar("numero_arredondado", AVISO, f"Na coluna {_lista([_limpo(titulos[i] or _letra(i)) for i in perdidos])} "
                     "tem número que perdeu dígitos (aparece com E+). O robô não usa, mas se precisar dele baixe a "
                     "planilha de novo.")
    escondidas = [n for n in sorted(aba.escondidas) if n in linhas_do_corpo]
    if escondidas:
        laudo.anotar("linhas_escondidas", AVISO, f"Tem {_plural(len(escondidas), 'linha escondida', 'linhas escondidas')} por "
                     "filtro. O robô lê essas também, e abre as que forem da atendente.")

    laudo.total_linhas = len(corpo)
    laudo.linhas_validas = sum(1 for n, v in corpo if n in contratos and not _vazio(v[coluna]))
    if not laudo.linhas_validas and laudo.situacao != PRECISA_DE_AJUDA:
        laudo.anotar("nenhuma_linha_valida", IMPEDE, "Nenhuma linha tem contrato e nome ao mesmo tempo. É a planilha "
                     "certa?")
    _arrumar_titulos(modelo, laudo)

    # Prova final: se esta tudo certo, o robo tem de ler o mesmo que a Ana leu.
    if laudo.situacao == PRONTA:
        try:
            igual = _lido_pelo_robo(caminho) == _esperado(modelo)
        except Exception:
            igual = False
        if not igual:
            laudo.anotar("robo_le_diferente", CONSERTO, "O arquivo parece certo, mas o robô não leria todas as linhas "
                         "dele direito.")
            mudancas.append("Regravei a planilha do zero, no jeito que o robô lê inteira.")
    return laudo, modelo


def analisar(caminho: str | Path, aba: str | None = None) -> Laudo:
    """
    Diz se a planilha serve para o robo. Nao levanta erro por causa do arquivo:
    o que der errado vira problema no laudo.

    "aba" e a resposta da atendente quando o laudo perguntou qual aba usar.
    """
    return _examinar(Path(caminho), aba)[0]


# ---------------------------------------------------------------------------
# O conserto
# ---------------------------------------------------------------------------

def _gravar(modelo: _Modelo) -> bytes:
    from openpyxl import Workbook
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter

    livro = Workbook()
    folha = livro.active
    folha.title = re.sub(r"[\\/*?:\[\]]", " ", modelo.aba.nome)[:31].strip("' ") or "Renovacoes"
    origem = modelo.aba.folha
    data_fim = modelo.colunas.get("data_fim")
    larguras = [8] * len(modelo.ordem)

    def escrever(linha, posicao, valor):
        celula = folha.cell(row=linha, column=posicao)
        if isinstance(valor, str):
            valor = ILLEGAL_CHARACTERS_RE.sub("", valor)
            celula.value = valor
            celula.data_type = "s"  # texto que comeca com "=" continua texto
        else:
            celula.value = valor
        larguras[posicao - 1] = min(45, max(larguras[posicao - 1], len(str(valor)) + 2))
        return celula

    for posicao, indice in enumerate(modelo.ordem, 1):
        if modelo.titulos[indice] is not None:
            escrever(1, posicao, modelo.titulos[indice]).font = Font(bold=True)
    for linha, (numero, valores) in enumerate(modelo.linhas, 2):
        for posicao, indice in enumerate(modelo.ordem, 1):
            valor = valores[indice]
            antiga = origem._cells.get((numero, indice + 1)) if origem is not None else None
            if valor is None and antiga is None:
                continue
            celula = folha.cell(row=linha, column=posicao) if valor is None else escrever(linha, posicao, valor)
            if antiga is not None and antiga.has_style:
                # A equipe pinta a linha pela atendente: a cor vai junto.
                if antiga.fill.fill_type:
                    celula.fill = copy(antiga.fill)
                if type(antiga.value) is type(valor):
                    celula.number_format = antiga.number_format
            if indice == data_fim and isinstance(valor, dt.date):
                celula.number_format = "dd/mm/yyyy"
    for posicao, largura in enumerate(larguras, 1):
        folha.column_dimensions[get_column_letter(posicao)].width = largura
    folha.freeze_panes = "A2"
    memoria = io.BytesIO()
    livro.save(memoria)
    return memoria.getvalue()


def _criar(caminho: Path, conteudo: bytes) -> Path:
    """Grava num nome livre. O modo "x" nunca passa por cima de outro arquivo."""
    tentativa, numero = caminho, 1
    while True:
        try:
            with open(tentativa, "xb") as arquivo:
                try:
                    arquivo.write(conteudo)
                except OSError:
                    arquivo.close()
                    tentativa.unlink(missing_ok=True)
                    raise
            return tentativa
        except FileExistsError:
            numero += 1
            tentativa = caminho.with_name(f"{caminho.stem} {numero}{caminho.suffix}")


def consertar(caminho: str | Path, destino: str | Path | None = None,
              aba: str | None = None) -> tuple[Path, list[str]]:
    """
    Cria um .xlsx que o robo le e devolve (arquivo novo, o que mudou).

    O original nunca e tocado. "destino" pode ser uma pasta ou um arquivo; se o
    nome ja existir, entra um numero. Levanta ErroAoConsertar, com mensagem que
    pode ir para a tela, quando falta resposta da atendente ou quando o arquivo
    novo nao bate com o original.
    """
    origem = Path(caminho)
    laudo, modelo = _examinar(origem, aba)
    if laudo.situacao == PRECISA_DE_AJUDA or modelo is None:
        raise ErroAoConsertar(laudo.pergunta, laudo)

    # Conta de novo pelo que foi lido, e nao pelo que sobrou.
    if len(modelo.aba.linhas) != 1 + modelo.descartadas + len(modelo.linhas):
        raise ErroAoConsertar("A conta de linhas não fechou, então não gravei nada. Avise o responsável pelo robô.",
                              laudo)

    nome = f"{origem.stem} - PRONTA.xlsx"
    alvo = Path(destino) if destino else origem.with_name(nome)
    if alvo.is_dir():
        alvo = alvo / nome
    if alvo.suffix.lower() != ".xlsx":
        alvo = alvo.with_name(alvo.name + ".xlsx")

    try:
        novo = _criar(alvo, _gravar(modelo))
    except OSError:
        raise ErroAoConsertar("Não consegui gravar a planilha nova nessa pasta. Copie a original para a Área de "
                              "Trabalho e me mande a cópia.", laudo) from None
    try:
        confere = _lido_pelo_robo(novo) == _esperado(modelo)
    except Exception:
        confere = False
    if not confere:
        novo.unlink(missing_ok=True)  # so o que acabou de ser criado aqui
        raise ErroAoConsertar("Montei a planilha nova, mas ela não ficou igual à original, então joguei fora a minha. "
                              "A sua está intacta. Avise o responsável pelo robô.", laudo)
    return novo, modelo.mudancas or ["Nada precisava mudar. Fiz só uma cópia."]


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit('Uso: python ana_planilha.py "planilha.ods" [--consertar]')
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    print(analisar(sys.argv[1]).json())
    if "--consertar" in sys.argv[2:]:
        try:
            feito, lista = consertar(sys.argv[1])
        except ErroAoConsertar as erro:
            sys.exit(f"ERRO: {erro}")
        print(f"\n{feito}")
        for item in lista:
            print(f"  {item}")
