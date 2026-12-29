# -*- coding: utf-8 -*-
"""
Leitura da planilha mensal de renovacoes.

Aceita .xlsx (exportado do Google Sheets) e .csv. Os nomes das colunas mudam
de um mes para o outro, entao o casamento e tolerante: ignora acento, maiuscula
e pontuacao, e aceita cabecalho abreviado.
"""

from __future__ import annotations

import csv
import datetime as dt
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import config

# Para cada campo interno, os nomes de coluna que ja vimos na pratica.
COLUNAS = {
    "cidade": ["cidade"],
    "contrato": ["contrato"],
    "nome": ["nome_assinante", "nome"],
    "cpf_cnpj": ["cpf_cnpj", "cnpj/cpf"],
    "telefones": ["telefones_assinante", "telefones"],
    "email": ["email_assinante", "email"],
    "cod_aditivo": ["cod_aditivo"],
    "descricao_aditivo": ["descricao_aditivo"],
    "data_fim": ["data_fim_fidelidade", "data_fim_aditivo", "data_fim"],
    "pago_em_dia": ["pago_em_dia"],
    "responsavel": ["responsavel"],
    "aberto": ["aberto"],
    "protocolo": ["protocolo"],
    "observacao": ["observacao"],
}

# So contrato e nome sao imprescindiveis. A data de fim do aditivo deixou de
# existir no modelo novo da planilha - quando ela falta, o mes da previsao vem
# de config.MES_PREVISAO (que a interface preenche).
OBRIGATORIAS = ["contrato", "nome"]


def normalizar(texto) -> str:
    """Reduz um texto a letras e numeros minusculos, sem acento."""
    if texto is None:
        return ""
    sem_acento = unicodedata.normalize("NFKD", str(texto))
    sem_acento = "".join(c for c in sem_acento if not unicodedata.combining(c))
    return "".join(c for c in sem_acento.lower() if c.isalnum())


def _combina(cabecalho: str, candidato: str) -> bool:
    """Casa cabecalho com candidato, tolerando abreviacao dos dois lados."""
    a, b = normalizar(cabecalho), normalizar(candidato)
    if not a or not b:
        return False
    return a.startswith(b) or b.startswith(a)


def mapear_colunas(cabecalhos: list[str]) -> dict[str, int]:
    """Descobre em qual indice esta cada campo. Uma coluna nao serve a dois campos."""
    mapa: dict[str, int] = {}
    usados: set[int] = set()

    for campo, candidatos in COLUNAS.items():
        for candidato in candidatos:  # do mais especifico para o mais generico
            for indice, cabecalho in enumerate(cabecalhos):
                if indice not in usados and _combina(cabecalho, candidato):
                    mapa[campo] = indice
                    usados.add(indice)
                    break
            if campo in mapa:
                break
    return mapa


def _para_data(valor) -> dt.date | None:
    """Converte para data aceitando datetime do Excel ou texto dd/mm/aaaa."""
    if valor is None or valor == "":
        return None
    if isinstance(valor, dt.datetime):
        return valor.date()
    if isinstance(valor, dt.date):
        return valor
    texto = str(valor).strip()
    for formato in ("%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d", "%d-%m-%Y"):
        try:
            return dt.datetime.strptime(texto, formato).date()
        except ValueError:
            continue
    return None


def _texto_de_celula(valor) -> str:
    """
    Converte o valor cru de uma celula em texto do jeito que o i-Manager espera.

    O openpyxl devolve o tipo nativo da celula, e uma coluna formatada como
    numero chega como float: o contrato 12345 vira 12345.0. Um str() direto
    levava esse ".0" ate o campo de busca do Clarion, que respondia com
    "12.345" - e a conferencia nunca batia, porque a comparacao por digitos
    tira o ponto e le 123450. O robo entao desistia do cliente e ia para o
    proximo, sem nunca abrir nada (visto em campo em 01/09/2026).

    Numero inteiro disfarcado de decimal vira inteiro. O resto passa direto:
    aqui nao e lugar de arredondar nada.
    """
    if valor is None:
        return ""
    if isinstance(valor, bool):
        return str(valor).strip()
    if isinstance(valor, float) and valor.is_integer():
        return str(int(valor))
    return str(valor).strip()


@dataclass
class Renovacao:
    """Uma linha da planilha, ja interpretada."""

    linha: int
    contrato: str
    nome: str
    data_fim: dt.date | None
    cidade: str = ""
    cpf_cnpj: str = ""
    telefones: str = ""
    email: str = ""
    cod_aditivo: str = ""
    descricao_aditivo: str = ""
    pago_em_dia: str = ""
    responsavel: str = ""
    aberto: str = ""
    problemas: list[str] = field(default_factory=list)

    @property
    def texto(self) -> str:
        """
        O texto que vai no historico e nas observacoes da OS.

        O mes da previsao sai da data de fim do aditivo quando a planilha traz
        essa coluna. No modelo novo ela nao existe mais, e entao vale o que
        estiver em config.MES_PREVISAO - preenchido pela interface.
        """
        if config.MES_PREVISAO:
            mes, _, ano = config.MES_PREVISAO.strip().rpartition(" ")
            return config.MODELO_TEXTO.format(mes=mes.strip().upper(), ano=ano.strip())
        if self.data_fim:
            return config.MODELO_TEXTO.format(
                mes=config.MESES[self.data_fim.month], ano=self.data_fim.year
            )
        return config.MODELO_TEXTO.format(mes="?", ano="?")

    @property
    def valida(self) -> bool:
        return not self.problemas


def carregar(caminho: str | Path) -> tuple[list[Renovacao], dict[str, int], list[str]]:
    """Le a planilha e devolve (renovacoes, mapa de colunas, cabecalhos)."""
    caminho = Path(caminho)
    if not caminho.exists():
        raise FileNotFoundError(f"Planilha nao encontrada: {caminho}")

    if caminho.suffix.lower() in (".xlsx", ".xlsm"):
        linhas = _ler_xlsx(caminho)
    elif caminho.suffix.lower() in (".csv", ".txt"):
        linhas = _ler_csv(caminho)
    else:
        raise ValueError(f"Formato nao suportado: {caminho.suffix} (use .xlsx ou .csv)")

    if not linhas:
        raise ValueError("Planilha vazia.")

    cabecalhos = [str(c or "").strip() for c in linhas[0]]
    mapa = mapear_colunas(cabecalhos)

    faltando = [c for c in OBRIGATORIAS if c not in mapa]
    if faltando:
        raise ValueError(
            "Nao encontrei estas colunas obrigatorias: "
            + ", ".join(faltando)
            + f"\nCabecalhos lidos: {cabecalhos}"
        )

    def pegar(linha: list, campo: str) -> str:
        indice = mapa.get(campo)
        if indice is None or indice >= len(linha):
            return ""
        return _texto_de_celula(linha[indice])

    renovacoes: list[Renovacao] = []
    for numero, linha in enumerate(linhas[1:], start=2):
        if not any(str(c or "").strip() for c in linha):
            continue  # linha em branco

        indice_data = mapa.get("data_fim")
        bruto_data = (
            linha[indice_data]
            if indice_data is not None and indice_data < len(linha)
            else None
        )
        data_fim = _para_data(bruto_data)

        item = Renovacao(
            linha=numero,
            contrato=pegar(linha, "contrato"),
            nome=pegar(linha, "nome"),
            data_fim=data_fim,
            cidade=pegar(linha, "cidade"),
            cpf_cnpj=pegar(linha, "cpf_cnpj"),
            telefones=pegar(linha, "telefones"),
            email=pegar(linha, "email"),
            cod_aditivo=pegar(linha, "cod_aditivo"),
            descricao_aditivo=pegar(linha, "descricao_aditivo"),
            pago_em_dia=pegar(linha, "pago_em_dia"),
            responsavel=pegar(linha, "responsavel"),
            aberto=pegar(linha, "aberto"),
        )

        if not item.contrato:
            item.problemas.append("sem numero de contrato")
        if not item.nome:
            item.problemas.append("sem nome do assinante")
        # Data invalida so e problema quando a planilha TEM a coluna e o mes
        # nao foi informado por fora.
        if indice_data is not None and data_fim is None and not config.MES_PREVISAO:
            item.problemas.append(f"data fim invalida ({bruto_data!r})")
        if indice_data is None and not config.MES_PREVISAO:
            item.problemas.append("sem data fim na planilha e sem mes informado")

        renovacoes.append(item)

    return renovacoes, mapa, cabecalhos


def _ler_xlsx(caminho: Path) -> list[list]:
    from openpyxl import load_workbook

    livro = load_workbook(caminho, data_only=True, read_only=True)
    aba = livro.active
    linhas = [list(linha) for linha in aba.iter_rows(values_only=True)]
    livro.close()
    return linhas


def _ler_csv(caminho: Path) -> list[list]:
    for codificacao in ("utf-8-sig", "latin-1"):
        try:
            with open(caminho, encoding=codificacao, newline="") as arquivo:
                amostra = arquivo.read(4096)
                arquivo.seek(0)
                try:
                    dialeto = csv.Sniffer().sniff(amostra, delimiters=",;\t")
                except csv.Error:
                    dialeto = csv.excel
                return [linha for linha in csv.reader(arquivo, dialeto)]
        except UnicodeDecodeError:
            continue
    raise ValueError("Nao consegui ler o CSV (codificacao desconhecida).")


def filtrar(renovacoes: list[Renovacao]) -> tuple[list[Renovacao], list[tuple[Renovacao, str]]]:
    """Separa o que o robo vai processar do que sera pulado, com o motivo."""
    processar: list[Renovacao] = []
    pulados: list[tuple[Renovacao, str]] = []

    for item in renovacoes:
        if item.problemas:
            pulados.append((item, "; ".join(item.problemas)))
        elif config.RESPONSAVEL and normalizar(item.responsavel) != normalizar(config.RESPONSAVEL):
            pulados.append((item, f"responsavel e {item.responsavel or '(vazio)'}"))
        elif normalizar(item.aberto) == normalizar(config.ABERTO_JA_FEITO):
            pulados.append((item, "ja aberto (coluna Aberto = SIM)"))
        else:
            processar.append(item)

    return processar, pulados
