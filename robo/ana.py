# -*- coding: utf-8 -*-
"""
A Ana: conduz a atendente do arquivo ate o fim da rodada.

Aqui mora a conversa e a ordem das coisas. A tela (web/) so desenha o que este
arquivo diz: a cada mudanca sai uma foto completa do estado. Assim, fechar e
abrir a janela no meio da rodada nao perde nada, e da para testar tudo sem
navegador.

Nao ha inteligencia artificial nem internet: as respostas sao as escritas aqui,
e a planilha nunca sai do computador.

Quem mexe no i-Manager continua sendo so o robo.py, em outro processo. A Ana o
liga, le o andamento.json enquanto ele trabalha e o fim.json quando ele para.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import subprocess
import sys
import threading
import time
import unicodedata
from pathlib import Path

import ana_planilha
import config
import motivos
import planilha as pl
import registro

PASTA = Path(__file__).resolve().parent
PREFERENCIAS = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "PratanetRenovacoes" / "preferencias.json"

SEGUNDOS_POR_CLIENTE = 65  # medido em 308 clientes, 29/12/2026
FALAS_GUARDADAS = 80
SEM_ANDAR = 240  # segundos no mesmo cliente ate a Ana avisar na tela

# Ela so pergunta o mes quando o que falta e a data; o resto precisa de conserto.
FALTA_O_MES = {"sem_data_fim", "data_vazia"}


def _limpo(texto) -> str:
    sem = unicodedata.normalize("NFKD", str(texto or ""))
    return "".join(c for c in sem if not unicodedata.combining(c)).lower()


def _primeiro_nome(nome: str) -> str:
    """'ANA TESTE' vira 'Ana Teste', para falar com a pessoa."""
    return " ".join(p.capitalize() for p in nome.split()[:2])


def _quantos(n: int, um: str, varios: str) -> str:
    return f"{n} {um if n == 1 else varios}"


def _tempo(clientes: int) -> str:
    minutos = max(1, round(clientes * SEGUNDOS_POR_CLIENTE / 60))
    if minutos < 60:
        return _quantos(minutos, "minuto", "minutos")
    horas, resto = divmod(int(round(minutos / 5) * 5), 60)
    return _quantos(horas, "hora", "horas") + (f" e {resto} minutos" if resto else "")


# ---------------------------------------------------------------------------
# Duvidas
# ---------------------------------------------------------------------------
# (palavras que contam, resposta). Vence quem casar mais palavras.
DUVIDAS: list[tuple[str, str]] = [
    (r"\bpar[ae]r?\b|\bparo\b|interromp|cancelar? a rodada|desligar",
     "Aperta [[Ctrl]] [[Alt]] [[P]]. O robô termina o cliente atual e para, sem deixar ninguém pela metade. "
     "Se for urgente, [[Ctrl]] [[Alt]] [[X]] para na hora."),
    (r"inadimpl|debito|devendo|atrasad",
     "Pode abrir normal. O robô segue e deixa anotado que o cliente estava em débito."),
    (r"libre|\bods\b|formato|nao le\b|nao abre a planilha|excel|csv",
     "Me manda do jeito que está. Eu converto, confiro linha por linha e te devolvo pronta, sem mexer na sua."),
    (r"filtro",
     "Na tela de Atendimento do i-Manager, o campo Filtro precisa estar em **Contrato**. Sem isso eu não começo."),
    (r"tempo|demora|quanto leva|quantos minutos|horas",
     "Cerca de 1 minuto por cliente. Uma lista de 50 leva uns 55 minutos."),
    (r"dobro|duas vezes|duplicad|repetid|de novo o mesmo",
     "Cada contrato aberto fica anotado neste computador, e o robô não abre de novo. Se ele parar na hora de gravar, "
     "trava aquele contrato até alguém conferir."),
    (r"mouse|teclado|mexer|usar o computador|outra coisa",
     "Enquanto o robô trabalha, a tela é dele: não mexa no mouse nem no teclado. Se precisar do computador, "
     "aperta [[Ctrl]] [[Alt]] [[P]] e espera ele parar."),
    (r"fechar a janela|fechei|minimiz",
     "Pode fechar esta janela que o robô continua. Eu te aviso no canto da tela quando ele parar, e é só abrir de novo "
     "para voltar de onde estava."),
    (r"nome|atendente|responsavel|nao apareco|meu nome",
     "Os nomes vêm da coluna Responsável da planilha. Se o seu não aparece, confira se ele está escrito lá."),
    (r"resultado|protocolo|onde (fic|est|acho)|salv|pasta",
     "Fica tudo em **Documentos, pasta Renovações**: a planilha pronta, a de continuar e a de resultado, com o "
     "protocolo de cada cliente."),
    (r"metade|a mao|manual|finaliz",
     "Se um contrato ficar pela metade, eu te digo qual é e o que falta. Você termina no i-Manager, me avisa aqui, e "
     "eu deixo ele fora da continuação."),
    (r"remoto|casa|acesso|area de trabalho remota",
     "Pelo acesso remoto, deixe a janela da conexão maximizada e não minimize nem desconecte enquanto o robô trabalha."),
    (r"\berro|travou|parou|problema|caio|relatorio",
     "Quando o robô para, eu mostro o motivo e o que fazer. Se for caso para o Caio, tem o botão "
     "**Copiar relatório para o Caio**, sem nome de cliente."),
    (r"\boi\b|ola|bom dia|boa tarde|boa noite|tudo bem", "Oi! Me conta o que você precisa."),
    (r"obrigad|valeu|brigad", "Imagina! Estou por aqui."),
    (r"quem e voce|voce e (um )?(robo|ia|humana|real)|inteligencia",
     "Sou a Ana, a assistente deste robô. Respondo sobre as renovações com o que o Caio me ensinou, e nada do que você "
     "manda sai deste computador."),
]
SEM_RESPOSTA = ("Essa eu não sei responder. Posso ajudar com formato da planilha, como parar o robô, filtro do "
                "i-Manager, cliente em débito, tempo e contrato pela metade. Para o resto, fala com o Caio.")


def responder(texto: str) -> str:
    limpo = _limpo(texto)
    melhor, pontos = SEM_RESPOSTA, 0
    for padrao, resposta in DUVIDAS:
        achados = len(set(re.findall(padrao, limpo) and [m.group(0) for m in re.finditer(padrao, limpo)]))
        if achados > pontos:
            melhor, pontos = resposta, achados
    return melhor


# ---------------------------------------------------------------------------
# Quem falta abrir
# ---------------------------------------------------------------------------

def para_abrir(caminho: Path) -> dict[str, dict]:
    """
    Por atendente: quantos o robo ainda abriria e quais esperam conferencia.

    As mesmas regras do robo: linha com problema, ja marcada SIM, repetida ou
    ja no registro nao conta.
    """
    renovacoes, _, _ = pl.carregar(caminho)
    situacoes = registro.situacoes()
    nomes: dict[str, dict] = {}
    vistos: set[str] = set()
    for item in renovacoes:
        nome = " ".join(item.responsavel.split())
        if not nome:
            continue
        dados = nomes.setdefault(pl.normalizar(nome), {"nome": nome, "quantos": 0, "conferir": []})
        chave = registro.chave(item.contrato)
        if (not chave or chave in vistos or item.problemas
                or pl.normalizar(item.aberto) == pl.normalizar(config.ABERTO_JA_FEITO)):
            continue
        vistos.add(chave)
        estado = situacoes[chave].estado if chave in situacoes else ""
        if not estado:
            dados["quantos"] += 1
        elif estado != registro.ABERTO:
            dados["conferir"].append(chave)
    return {d["nome"]: d for d in nomes.values()}


class Motor:
    """O estado da conversa. Todo metodo publico pode ser chamado de qualquer linha de execucao."""

    def __init__(self, pasta: Path = PASTA, *, comando_robo=None, comando_resultado=None, conferir=None,
                 ritmo: float = 1.0, ao_parar=None, ao_ligar=None, abrir_no_windows=None, preferencias: Path = PREFERENCIAS):
        self.pasta = Path(pasta)
        self.comando_robo = comando_robo or [sys.executable, "-u", "robo.py"]
        self.comando_resultado = comando_resultado or [sys.executable, "-u", "resultado.py"]
        self._conferir_tela = conferir
        self.ritmo = ritmo
        self.ao_parar = ao_parar or (lambda titulo, texto: None)
        self.ao_ligar = ao_ligar or (lambda: None)  # tira aviso da frente do i-Manager
        self._abrir_no_windows = abrir_no_windows or (lambda caminho: os.startfile(str(caminho)))
        self.preferencias = preferencias

        self.novidade = threading.Condition(threading.RLock())
        self.numero = 0
        self.falas: list[dict] = []
        self._fala = 0
        self.estado: dict = {}
        self.vez = 0  # muda a cada recomeco: trabalho antigo percebe que ficou para tras
        self.processo: subprocess.Popen | None = None
        self.rodando = False
        self._zerar()
        self._inicio(primeira=True)

    # ------------------------------------------------------------- estado

    def _zerar(self) -> None:
        self.arquivo: Path | None = None    # o que ela mandou
        self.original: Path | None = None   # a planilha boa, de onde sai o RESULTADO
        self.planilha: Path | None = None   # a da proxima rodada (a original ou a CONTINUAR)
        self.resultado: Path | None = None
        self.nomes: dict[str, dict] = {}
        self.nome = ""
        self.linhas = 0
        self.mes_da_lista = ""
        self.fim: dict = {}
        self.a_mao: list[dict] = []
        self.finalizados = 0
        self.voltou_alguem = False
        self.seguir_direto = False
        config.MES_PREVISAO = None

    def foto(self) -> dict:
        with self.novidade:
            return {"n": self.numero, "versao": config.VERSAO, **self.estado, "falas": list(self.falas)}

    def mudar(self, **dados) -> None:
        with self.novidade:
            self.estado = {**self.estado, **dados}
            self.numero += 1
            self.novidade.notify_all()

    def falar(self, texto: str, dela: bool = True) -> None:
        with self.novidade:
            self._fala += 1
            self.falas.append({"id": self._fala, "ana": dela, "texto": texto})
            del self.falas[:-FALAS_GUARDADAS]
            self.mudar()

    def _cena(self, fase: str, titulo: str, sub: str, *, pose="oi", faz="", fibra=0, nos=("", "", ""),
              ocupada=False, opcoes=(), **dados) -> None:
        """Troca a tela inteira de uma vez."""
        self.mudar(fase=fase, titulo=titulo, sub=sub, pose=pose, faz=faz, fibra=fibra, nos=list(nos),
                   ocupada=ocupada, passos=[], dados=dados,
                   opcoes=[{"acao": o[0], "valor": o[1], "texto": o[2], "leve": len(o) > 3} for o in opcoes])

    def _opcoes(self, *opcoes) -> None:
        self.mudar(opcoes=[{"acao": o[0], "valor": o[1], "texto": o[2], "leve": len(o) > 3} for o in opcoes])

    def _passo(self, texto: str, ruim: bool = False, segundos: float = 0.8) -> None:
        """Mostra um passo do que esta sendo feito, e da tempo de ler."""
        with self.novidade:
            passos = [{**p, "feito": True} for p in self.estado.get("passos", [])]
            self.mudar(passos=passos + [{"texto": texto, "feito": False, "ruim": ruim}])
        time.sleep(segundos * self.ritmo)

    def _titulo(self) -> str:
        return f"Renovações de {self.mes_da_lista}" if self.mes_da_lista else "Renovações"

    def _nos(self, tela: str = "") -> tuple[str, str, str]:
        return (f"{self.linhas} linhas conferidas" if self.linhas else "", self.nome, tela)

    def _em_segundo_plano(self, funcao, *args) -> None:
        # Um trabalho por vez: o novo aposenta o que ainda estiver correndo, e
        # clicar duas vezes no mesmo botao nao faz nada em dobro.
        with self.novidade:
            self.vez += 1
            vez = self.vez

        def rodar() -> None:
            try:
                funcao(vez, *args)
            except _FicouParaTras:
                pass
            except Exception as erro:
                if vez == self.vez:
                    self._deu_ruim(erro)

        threading.Thread(target=rodar, daemon=True, name=funcao.__name__).start()

    def _ainda(self, vez: int) -> None:
        if vez != self.vez:
            raise _FicouParaTras

    def _deu_ruim(self, erro: Exception) -> None:
        self.fim = {"relatorio": motivos.sem_dados_de_cliente(
            f"Robô das renovações v{config.VERSAO}, {dt.datetime.now():%d/%m/%Y %H:%M}\n"
            f"A Ana parou em: {self.estado.get('fase')}\nTécnico: {type(erro).__name__}: {erro}")}
        self._cena("ajuda", self._titulo(), "Algo não saiu como eu esperava.", pose="pare",
                   texto="Tive um problema que não conheço e parei antes de mexer em qualquer coisa. Tente de novo. "
                         "Se repetir, copie o relatório e mande para o Caio.", relatorio=True)
        self.falar("Opa, aqui deu um problema que eu não conheço. **Nada foi aberto nem apagado.**")
        self._opcoes(("nova", "", "Começar de novo"), ("relatorio", "", "Copiar relatório para o Caio", 1))

    # ------------------------------------------------------------- inicio

    def _inicio(self, primeira: bool = False) -> None:
        self._cena("inicio", "Renovações", "Três passos e o robô começa.")
        self.falar("Oi! Eu sou a **Ana**. Me entrega a planilha do mês que eu confiro antes de o robô começar."
                   if primeira else "Vamos lá! Me entrega a próxima planilha.")

    def nova(self) -> None:
        with self.novidade:
            if self.rodando:
                return
            self.vez += 1
            self._zerar()
            self._inicio()

    def janela_aberta(self) -> None:
        """
        Abriram a janela: a conversa antiga nao volta (pedido do Caio, 29/12/2026).

        So fica o que ainda depende dela: robo trabalhando, robo parado esperando
        resposta, contrato pela metade ou o resultado de uma rodada. O resto
        recomeca do zero, como em qualquer abertura.
        """
        with self.novidade:
            self.falas = []
            fase, chamada = self.estado["fase"], _primeiro_nome(self.nome)
            if self.rodando:
                return self.falar(f"O robô está trabalhando na lista de **{chamada}**. Se ele parar, eu te aviso.")
            if fase == "metade":
                self._pela_metade()
                if all(i["resolvido"] for i in self.a_mao):
                    self._em_segundo_plano(self._depois_da_metade)  # refaz a pergunta de continuar
                return
            if fase == "parou":
                cont = self.fim.get("continuacao")
                self.falar(f"{self.fim.get('mensagem', '')} {self._o_que_fazer()}".strip()
                           + (f" A planilha com {_quantos(cont['quantos'], 'cliente que falta', 'clientes que faltam')} "
                              "já está pronta. **Podemos continuar?**" if cont else ""))
                return
            if fase == "terminou":
                return self.falar(f"Terminei a lista de **{chamada}**. {self.fim.get('mensagem', '')}")
            self.vez += 1
            self._zerar()
            self._inicio(primeira=True)

    # ----------------------------------------------------------- planilha

    def receber(self, caminho) -> None:
        """Chegou um arquivo. Vale em qualquer momento, menos com o robo trabalhando."""
        with self.novidade:
            if self.rodando:
                self.falar("Agora o robô está trabalhando. Espera ele parar e me manda de novo.")
                return
            self.vez += 1
            self._zerar()
            self.arquivo = Path(caminho)
            self._em_segundo_plano(self._analisar, None)

    def _analisar(self, vez: int, aba: str | None) -> None:
        self._cena("analisando", self._titulo(), "A Ana está conferindo a planilha.", pose="folha",
                   faz="Dando uma olhada", ocupada=True, arquivo=self.arquivo.name)
        self.falar("Peguei! Deixa eu ver…")
        self._passo("Abrindo o arquivo", segundos=0.5)
        laudo = ana_planilha.analisar(self.arquivo, aba)
        self._ainda(vez)
        if laudo.total_linhas:
            self._passo(f"Lendo {_quantos(laudo.total_linhas, 'linha', 'linhas')}")
        self.mudar(pose="digita", faz="Conferindo no computador")
        self._passo("Conferindo colunas, contratos e datas", segundos=1)
        self._ainda(vez)

        if laudo.situacao == ana_planilha.PRECISA_DE_AJUDA:
            return self._pedir_ajuda(laudo)

        self.linhas = laudo.total_linhas
        meses = [m for m in laudo.meses if m]
        if len(meses) == 1:
            self.mes_da_lista = meses[0].split()[0].lower().replace("marco", "março")
        avisos = [p.texto for p in laudo.problemas if p.gravidade == ana_planilha.AVISO]

        if laudo.situacao == ana_planilha.PRONTA:
            self.original = self.planilha = self.arquivo
            self._passo("Tudo no lugar", segundos=0.4)
            self._ainda(vez)
            if avisos:
                self.falar("Está certinha, só repara nisto: " + " ".join(avisos[:3]))
            else:
                self.falar("Está certinha, não precisei mexer em nada.")
            return self._pedir_nome()

        # Bagunçada: o esforco na tela e o conserto de verdade.
        self.mudar(pose="sua", faz="Essa deu trabalho…")
        self.falar("Eita, essa veio bagunçada. **Calma que eu resolvo.**")
        consertos = [p.texto for p in laudo.problemas if p.gravidade == ana_planilha.CONSERTO]
        for texto in consertos[:4]:
            self._passo(texto, ruim=True, segundos=1.3)
            self._ainda(vez)
        try:
            pronta, mudancas = ana_planilha.consertar(self.arquivo, aba=aba)
        except ana_planilha.ErroAoConsertar as erro:
            self._ainda(vez)
            return self._pedir_outra(str(erro))
        self.mudar(pose="digita", faz="Última conferida")
        self._passo("Conferindo se nenhuma linha se perdeu", segundos=0.9)
        self._ainda(vez)
        self.original = self.planilha = pronta
        self._cena("planilha", self._titulo(), "Planilha arrumada e conferida.", pose="festa", faz="Prontinho!",
                   nos=("Arrumada pela Ana", "", ""), mudancas=mudancas, avisos=avisos, arquivo=pronta.name,
                   linhas=self.linhas)
        self.falar("Ufa! Está pronta. **Posso colocar no robô?**")
        self._opcoes(("usar", "", "Pode colocar"), ("abrir_arquivo", "planilha", "Quero conferir antes", 1))

    def _pedir_ajuda(self, laudo) -> None:
        impede = [p for p in laudo.problemas if p.gravidade == ana_planilha.IMPEDE]
        codigo = impede[0].codigo if impede else ""
        if codigo == "duas_abas":
            self._cena("ajuda", "Renovações", "A Ana precisa de uma resposta sua.", pose="pare",
                       texto=laudo.pergunta, abas=laudo.abas)
            self.falar("Essa planilha tem mais de uma lista. **Qual aba eu uso?**")
            self._opcoes(*[("aba", nome, nome) for nome in laudo.abas[:6]])
        elif codigo in FALTA_O_MES and len(impede) == 1:
            hoje = dt.date.today()
            meses = []
            for passo in range(0, 3):
                m, a = (hoje.month - 1 + passo) % 12 + 1, hoje.year + (hoje.month - 1 + passo) // 12
                meses.append(f"{config.MESES[m]} {a}")
            self._cena("ajuda", "Renovações", "Falta só o mês.", pose="pare", meses=meses,
                       texto="A planilha não traz a data de fim da fidelidade. É dela que sai o mês da previsão, que "
                             "vai escrito no histórico.")
            self.falar("Não achei a data de fim da fidelidade. **De que mês é essa lista?**")
            self._opcoes(*[("mes", m, m.capitalize().replace("Marco", "Março")) for m in meses])
        else:
            self._pedir_outra(laudo.pergunta)

    def _pedir_outra(self, texto: str) -> None:
        self._cena("ajuda", "Renovações", "Esta planilha precisa de um ajuste seu.", pose="pare", texto=texto,
                   outra=True)
        self.falar("Essa parte eu não posso decidir por você. " + texto)

    def aba(self, nome: str) -> None:
        if self.estado.get("fase") == "ajuda" and nome in self.estado["dados"].get("abas", []):
            self.falar(nome, dela=False)
            self._em_segundo_plano(self._analisar, nome)

    def mes(self, valor: str) -> None:
        if self.estado.get("fase") == "ajuda" and valor in self.estado["dados"].get("meses", []):
            self.falar(valor.capitalize(), dela=False)
            config.MES_PREVISAO = valor
            self.mes_da_lista = valor.split()[0].lower().replace("marco", "março")
            self._em_segundo_plano(self._analisar, None)

    def usar(self) -> None:
        if self.estado.get("fase") == "planilha":
            self.falar("Pode colocar", dela=False)
            self._pedir_nome()

    # ---------------------------------------------------------- atendente

    def _ultimo_nome(self) -> str:
        try:
            return json.loads(self.preferencias.read_text(encoding="utf-8")).get("atendente", "")
        except (OSError, ValueError, AttributeError):
            return ""

    def _guardar_nome(self) -> None:
        try:
            dados = json.loads(self.preferencias.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            dados = {}
        try:
            self.preferencias.parent.mkdir(parents=True, exist_ok=True)
            self.preferencias.write_text(json.dumps({**dados, "atendente": self.nome}, ensure_ascii=False),
                                         encoding="utf-8")
        except OSError:
            pass

    def _pedir_nome(self) -> None:
        self.nomes = para_abrir(self.planilha)
        if not self.nomes:
            return self._pedir_outra("Não achei nenhum nome na coluna Responsável, então não sei de quem são os clientes.")
        ultimo = pl.normalizar(self._ultimo_nome())
        lista = sorted(self.nomes.values(), key=lambda d: (pl.normalizar(d["nome"]) != ultimo, d["nome"]))
        conhecida = pl.normalizar(lista[0]["nome"]) == ultimo
        self._cena("atendente", self._titulo(), "Falta só dizer quem está abrindo.", fibra=1, nos=self._nos(),
                   nomes=[{"nome": d["nome"], "quantos": d["quantos"], "conferir": len(d["conferir"])} for d in lista])
        if conhecida:
            self.falar(f"É você, **{_primeiro_nome(lista[0]['nome'])}**? Se não for, escolhe o seu nome.")
        elif len(lista) == 1:
            self.falar(f"A lista é toda de **{_primeiro_nome(lista[0]['nome'])}**. É você?")
        else:
            self.falar(f"Achei {len(lista)} nomes na planilha. **Qual é o seu?**")
        self._opcoes(*[("atendente", d["nome"], _primeiro_nome(d["nome"]), *([] if i == 0 or not conhecida else [1]))
                       for i, d in enumerate(lista[:6])])

    def atendente(self, nome: str) -> None:
        if self.estado.get("fase") != "atendente" or nome not in self.nomes:
            return
        self.nome = nome
        self._guardar_nome()
        self.falar(_primeiro_nome(nome), dela=False)
        self._preparar()

    def _preparar(self) -> None:
        """Ja sabe a planilha e a pessoa: ve quantos faltam e confere o i-Manager."""
        self.nomes = para_abrir(self.planilha)
        dados = self.nomes.get(self.nome, {"quantos": 0, "conferir": []})
        if dados["conferir"] and not self.a_mao:
            return self._pendentes_de_antes(dados["conferir"])
        if not dados["quantos"]:
            self._cena("nada", f"Tudo certo, {_primeiro_nome(self.nome)}", "Não há ninguém para abrir.", pose="festa",
                       fibra=2, nos=self._nos(), nome=self.nome)
            self.falar("Olhei aqui e **não falta ninguém seu** nesta planilha. Todos já foram abertos ou estão marcados "
                       "com SIM.")
            self._opcoes(("nova", "", "Mandar outra planilha"))
            return
        self._em_segundo_plano(self._conferir)

    # ----------------------------------------------------------- i-Manager

    def conferir(self) -> None:
        if self.estado.get("fase") in ("ambiente", "pronto"):
            self._em_segundo_plano(self._conferir)

    def _conferir(self, vez: int) -> None:
        quantos = self.nomes[self.nome]["quantos"]
        chamada = _primeiro_nome(self.nome)
        self._cena("conferindo", f"Quase lá, {chamada}", "Conferindo a tela do i-Manager.", pose="digita",
                   faz="Conferindo o i-Manager", fibra=2, nos=self._nos("Conferindo…"), ocupada=True)
        if self._conferir_tela is None:
            import ambiente

            self._conferir_tela = ambiente.conferir
        itens = self._conferir_tela()
        self._ainda(vez)
        for texto, certo, _ in itens:
            self._passo(texto, ruim=not certo, segundos=0.45)
        self._ainda(vez)
        faltando = [corrigir for _, certo, corrigir in itens if not certo]
        if faltando:
            self._cena("ambiente", f"Falta um ajuste, {chamada}", "O i-Manager ainda não está pronto.", pose="pare",
                       fibra=2, nos=self._nos("Precisa de você"), faltando=faltando)
            self.falar(faltando[0] + " **Me avisa quando arrumar.**")
            self._opcoes(("conferir", "", "Já arrumei"))
            return
        if self.seguir_direto:
            self.seguir_direto = False
            return self._ligar(quantos)
        self._cena("pronto", f"Tudo pronto, {chamada}", "O robô já pode começar.", fibra=3,
                   nos=self._nos("Conferido agora"), quantos=quantos, tempo=_tempo(quantos))
        self.falar(f"Está tudo certo no i-Manager, **{chamada}**. São {_quantos(quantos, 'renovação', 'renovações')}. "
                   "Pode abrir?")
        botoes = [("abrir", quantos, f"Abrir {_quantos(quantos, 'renovação', 'renovações')}")]
        if quantos > 3:
            botoes.append(("abrir", 3, "Começar com 3", 1))
        self._opcoes(*botoes)

    # -------------------------------------------------------------- rodada

    def abrir(self, quantos) -> None:
        with self.novidade:
            if self.estado.get("fase") != "pronto" or self.rodando:
                return
            quantos = max(1, min(int(quantos), self.nomes[self.nome]["quantos"]))
            self.falar(f"Abrir {quantos}", dela=False)
            self._ligar(quantos)

    def _ligar(self, quantos: int) -> None:
        with self.novidade:
            if self.rodando:
                return
            if registro.ocupado():
                aviso = motivos.montar("ja_rodando")
                self._cena("ambiente", "Já tem um robô trabalhando", aviso["mensagem"], pose="pare", fibra=2,
                           nos=self._nos("Em uso"), faltando=[aviso["o_que_fazer"]])
                self.falar(f"{aviso['mensagem']} {aviso['o_que_fazer']}")
                self._opcoes(("conferir", "", "Conferir de novo"))
                return
            self.rodando = True
            self.fim, self.a_mao = {}, []
        for sobra in ("parar.txt", "fim.json"):
            try:
                (self.pasta / sobra).unlink(missing_ok=True)
            except OSError:
                pass
        comando = [*self.comando_robo, str(self.planilha), "--valendo", "--sim", "--detalhado",
                   "--limite", str(quantos), "--atendente", self.nome]
        if config.MES_PREVISAO:
            comando += ["--mes", config.MES_PREVISAO]
        self.ao_ligar()
        self._lembrar_rodada()
        inicio = time.time()
        try:
            # Saida em ARQUIVO, nunca em cano: fechar a janela nao pode derrubar
            # o robo no meio de um cliente.
            with (self.pasta / "rodada.log").open("wb") as saida:
                self.processo = subprocess.Popen(
                    comando, cwd=str(self.pasta), stdin=subprocess.DEVNULL, stdout=saida, stderr=subprocess.STDOUT,
                    env={**os.environ, "PYTHONIOENCODING": "utf-8:replace"},
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError as erro:
            self.rodando = False
            self._deu_ruim(erro)
            return
        self._mostrar_rodada({"posicao": 0, "total": quantos, "abertos": 0, "ultimos": [], "contrato": ""})
        self.falar("Estou de olho. Se o robô parar, **eu te aviso no canto da tela** e digo o motivo.")
        threading.Thread(target=self._vigiar, args=(self.processo, inicio), daemon=True, name="vigia").start()

    def _lembrar_rodada(self) -> None:
        """Se a janela morrer com o robo trabalhando, a proxima sabe do que se trata."""
        try:
            (self.pasta / "rodada.json").write_text(json.dumps({
                "planilha": str(self.planilha), "original": str(self.original), "nome": self.nome,
                "linhas": self.linhas, "mes_da_lista": self.mes_da_lista, "mes": config.MES_PREVISAO or "",
            }, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass

    def retomar(self) -> bool:
        """Ha um robo trabalhando sem janela? Volta a acompanhar de onde ele estiver."""
        if self.rodando or not registro.ocupado():
            return False
        try:
            dados = json.loads((self.pasta / "rodada.json").read_text(encoding="utf-8"))
            self.planilha, self.original = Path(dados["planilha"]), Path(dados["original"])
            self.nome, self.linhas = dados["nome"], int(dados["linhas"])
            self.mes_da_lista, config.MES_PREVISAO = dados["mes_da_lista"], dados["mes"] or None
        except (OSError, ValueError, KeyError, TypeError):
            return False  # aberto por outro caminho: o _ligar avisa que ja ha um rodando
        self.rodando = True
        self._mostrar_rodada({})
        self.falar("Voltei! O robô continuou trabalhando enquanto a janela estava fechada.")
        threading.Thread(target=self._vigiar, args=(_Outro(), 0.0), daemon=True, name="vigia").start()
        return True

    def _mostrar_rodada(self, andamento: dict, parando: str = "", lento: bool = False) -> None:
        total, posicao = andamento.get("total", 0), andamento.get("posicao", 0)
        self._cena("rodando", "Parando" if parando else "Abrindo renovações", f"{self.nome}, {self.planilha.name}",
                   pose="digita", faz="Acompanhando o robô", fibra=3, nos=self._nos("Em uso pelo robô"), ocupada=True,
                   posicao=posicao, total=total, abertos=andamento.get("abertos", 0),
                   contrato=andamento.get("contrato", ""), ultimos=andamento.get("ultimos", [])[-3:][::-1],
                   tempo=_tempo(max(1, total - posicao + 1)), parando=parando, lento=lento)

    def _vigiar(self, processo, inicio: float) -> None:
        """Acompanha pelo andamento.json ate o processo acabar."""
        caminho = self.pasta / "andamento.json"
        visto, mudou, ultimo, lento = None, time.time(), {}, False
        while processo.poll() is None:
            time.sleep(0.3)
            try:
                marca = caminho.stat().st_mtime_ns
                if marca != visto and marca / 1e9 >= inicio - 2:
                    dados = json.loads(caminho.read_text(encoding="utf-8"))
                    if dados.get("total"):
                        visto, mudou, ultimo, lento = marca, time.time(), dados, False
                        self._mostrar_rodada(dados, self.estado["dados"].get("parando", ""))
            except (OSError, ValueError):
                pass
            if not lento and time.time() - mudou > SEM_ANDAR:
                lento = True
                self._mostrar_rodada(ultimo or self.estado["dados"], self.estado["dados"].get("parando", ""), True)
        try:  # o ultimo recado pode ter saido depois da ultima olhada
            if caminho.stat().st_mtime >= inicio - 2:
                ultimo = json.loads(caminho.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        self._acabou(processo.returncode, ultimo)

    def parar(self, agora: bool = False) -> None:
        """O mesmo que as teclas, para quem alcancar o botao."""
        if not self.rodando:
            return
        agora = agora or bool(self.estado["dados"].get("parando"))
        try:
            (self.pasta / "parar.txt").write_text("agora" if agora else "parar", encoding="utf-8")
        except OSError:
            self.falar("Não consegui pedir a parada por aqui. Usa [[Ctrl]] [[Alt]] [[P]].")
            return
        self.mudar(dados={**self.estado["dados"], "parando": "agora" if agora else "cliente"}, titulo="Parando")
        self.falar("Pedi para parar agora mesmo." if agora else "Pedi para parar. Ele termina o cliente atual primeiro.")

    # ----------------------------------------------------------------- fim

    def _acabou(self, codigo, ultimo: dict) -> None:
        try:
            fim = json.loads((self.pasta / "fim.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            # Morreu sem conseguir dizer nada. O cliente da vez e duvida.
            fim = {**motivos.montar("erro_inesperado"), "abertos": ultimo.get("abertos", 0),
                   "pedidos": ultimo.get("total", 0), "posicao": ultimo.get("posicao", 0),
                   "contrato": ultimo.get("contrato", ""), "finalizar_a_mao": [], "continuacao": None}
            fim["mensagem"] = "O robô fechou sem dizer o motivo."
            fim["relatorio"] = (f"Robô das renovações v{config.VERSAO}, {dt.datetime.now():%d/%m/%Y %H:%M}\n"
                                f"Fechou sem fim.json, código {codigo}, posição {fim['posicao']} de {fim['pedidos']}")
            # Quem ficou pela metade sai do registro, e nao do ultimo andamento
            # lido: o robo pode ter trocado de cliente um instante antes de cair.
            try:
                situacoes = registro.situacoes()
                fim["finalizar_a_mao"] = [
                    {"contrato": c, "protocolo": situacoes[c].protocolo,
                     "ate_onde_foi": motivos.ate_onde_foi("talvez", "nao", "nao")}
                    for c in para_abrir(self.planilha).get(self.nome, {}).get("conferir", [])]
            except Exception:
                pass
        self.fim = fim
        if fim.get("abertos") or fim.get("finalizar_a_mao"):
            self._montar_resultado()
        with self.novidade:
            self.rodando, self.processo = False, None
            self.vez += 1
        self._contar_o_fim()

    def _montar_resultado(self) -> None:
        try:
            feito = subprocess.run([*self.comando_resultado, str(self.original)], cwd=str(self.pasta),
                                   stdin=subprocess.DEVNULL, capture_output=True, timeout=120,
                                   env={**os.environ, "PYTHONIOENCODING": "utf-8:replace"},
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            achado = re.search(r"Planilha gerada: (.+)", feito.stdout.decode("utf-8", "replace"))
            if feito.returncode == 0 and achado and Path(achado.group(1).strip()).is_file():
                self.resultado = Path(achado.group(1).strip())
        except (OSError, subprocess.SubprocessError):
            pass

    def _placar(self) -> dict:
        f = self.fim
        cont = f.get("continuacao") or {}
        return {"abertos": f.get("abertos", 0), "total": f.get("pedidos", 0), "posicao": f.get("posicao", 0),
                "mensagem": f.get("mensagem", ""), "o_que_fazer": self._o_que_fazer(),
                "continuar": {"arquivo": Path(cont["arquivo"]).name, "quantos": cont["quantos"]} if cont else None,
                "resultado": self.resultado.name if self.resultado else "",
                "relatorio": bool(f.get("relatorio") and f.get("problema")), "caio": f.get("quem_resolve") == "caio"}

    def _o_que_fazer(self) -> str:
        """Sem a frase da continuacao: ela vira cartao e pergunta."""
        texto = re.sub(r"A planilha para continuar já está pronta: .*?clientes?\.", "", self.fim.get("o_que_fazer", ""))
        return " ".join(texto.replace(motivos.RODE_DE_NOVO, "").split())

    def _contar_o_fim(self) -> None:
        f, chamada = self.fim, _primeiro_nome(self.nome)
        cont = f.get("continuacao")
        a_mao = f.get("finalizar_a_mao") or []
        onde = f"no cliente {f.get('posicao')} de {f.get('pedidos')}"

        if f.get("codigo") == "concluido" and not a_mao:
            self.ao_parar("O robô terminou", f.get("mensagem", ""))
            return self._terminou()
        if a_mao:
            self.ao_parar(f"O robô parou {onde}", f"{chamada}, uma renovação ficou pela metade. Veja o que falta.")
            self.a_mao = [{**item, "resolvido": ""} for item in a_mao]
            causa = motivos.montar(f.get("causa", ""), contrato=f.get("contrato", ""))["mensagem"] \
                if f.get("causa") in motivos.MOTIVOS else f.get("mensagem", "")
            self.falar(f"Parei aqui, {onde}. {causa}")
            return self._pela_metade()

        limite = f.get("codigo") == "limite_atingido"
        self.ao_parar("Primeira parte pronta" if limite else
                      f"O robô parou {onde}" if f.get("problema") and f.get("posicao") else "O robô parou",
                      f.get("mensagem", ""))
        self._cena("parou", "Primeira parte pronta" if limite else "O robô parou", f"{f.get('abertos', 0)} de {f.get('pedidos', 0)} abertas e salvas.",
                   pose="pare" if f.get("problema") else "oi", fibra=2, nos=self._nos("Precisa de você"), **self._placar())
        self.falar(f"{f.get('mensagem', '')} {self._o_que_fazer()}".strip())
        botoes = []
        if cont:
            self.falar(f"A planilha para continuar **já está pronta**, com "
                       f"{_quantos(cont['quantos'], 'cliente que falta', 'clientes que faltam')}. **Podemos continuar?**")
            botoes.append(("continuar", "", "Podemos continuar"))
        elif f.get("codigo") != "registro_ilegivel":
            botoes.append(("continuar", "", "Tentar de novo"))
        if f.get("relatorio") and f.get("problema"):
            botoes.append(("relatorio", "", "Copiar relatório para o Caio", 1))
        self._opcoes(*botoes)

    def _terminou(self) -> None:
        self._cena("terminou", f"Terminou, {_primeiro_nome(self.nome)}",
                   "A rodada acabou." if self.fim.get("nao_encontrados") else "Todas foram abertas.", pose="festa",
                   faz="Acabou!", fibra=3, nos=self._nos("Liberado para uso"), nao_encontrados=self.fim.get("nao_encontrados", []),
                   finalizados=self.finalizados, **self._placar())
        nao_achei = self.fim.get("nao_encontrados") or []
        self.falar(f"Fechamos! {self.fim.get('mensagem', '')}" + (
            f" Não encontrei no i-Manager: {', '.join(nao_achei[:8])}. Confira esses números." if nao_achei else ""))
        botoes = [("abrir_arquivo", "resultado", "Abrir o resultado")] if self.resultado else []
        self._opcoes(*botoes, ("nova", "", "Começar outra", 1))

    # -------------------------------------------------------- pela metade

    def _pendentes_de_antes(self, contratos: list[str]) -> None:
        situacoes = registro.situacoes()
        self.fim = {}
        self.a_mao = [{"contrato": c, "protocolo": situacoes[c].protocolo, "resolvido": "",
                       "ate_onde_foi": motivos.ate_onde_foi("talvez", "nao", "nao")} for c in contratos]
        self.falar("Antes de começar: em outra rodada o robô parou no meio de "
                   f"{_quantos(len(contratos), 'contrato seu', 'contratos seus')}.")
        self._pela_metade()

    def _pela_metade(self) -> None:
        chamada = _primeiro_nome(self.nome)
        faltam = [i for i in self.a_mao if not i["resolvido"]]
        um = len(self.a_mao) == 1
        self._cena("metade", f"{chamada}, {'uma é' if um else f'{len(self.a_mao)} são'} com você",
                   f"O contrato {self.a_mao[0]['contrato']} ficou pela metade." if um else "Estes contratos ficaram pela metade.",
                   pose="pare", fibra=2, nos=self._nos("Precisa de você"), a_mao=self.a_mao,
                   da_rodada=bool(self.fim), **self._placar())
        if faltam:
            item = faltam[0]
            self.falar(f"**{chamada}**, o contrato **{item['contrato']}** eu não consegui terminar. {item['ate_onde_foi']} "
                       "Você vai precisar **finalizar à mão** no i-Manager.")
            self.falar("Deixei ele fora da continuação, para não abrir em dobro. Me avisa quando terminar?")
            botoes = [("finalizei", item["contrato"], f"Já finalizei o {item['contrato']}")]
            if self.fim.get("relatorio"):
                botoes.append(("relatorio", "", "Copiar relatório para o Caio", 1))
            self._opcoes(*botoes)

    def finalizei(self, contrato: str) -> None:
        self._resolver(contrato, "feito")

    def nao_existe(self, contrato: str) -> None:
        self._resolver(contrato, "liberado")

    def _resolver(self, contrato: str, como: str) -> None:
        with self.novidade:
            item = next((i for i in self.a_mao if i["contrato"] == contrato and not i["resolvido"]), None)
            if self.estado.get("fase") != "metade" or item is None:
                return
            try:
                if como == "feito":
                    detalhe = "finalizado a mao pela atendente"
                    if item.get("protocolo"):
                        detalhe += f"; protocolo {item['protocolo']}"
                    registro.registrar(contrato, "", registro.ABERTO, detalhe)
                    self.finalizados += 1
                else:
                    registro.liberar(contrato, "conferido pela atendente: nada foi criado")
                    self.voltou_alguem = True
            except (registro.RegistroTravado, registro.RegistroIlegivel) as erro:
                self.falar(motivos.montar(motivos.descobrir(str(erro)))["o_que_fazer"])
                return
            item["resolvido"] = como
            self.falar(f"Já finalizei o {contrato}" if como == "feito" else f"Olhei, e não tem nada do {contrato}", dela=False)
        if any(not i["resolvido"] for i in self.a_mao):
            return self._pela_metade()
        if self.fim:
            self._em_segundo_plano(self._depois_da_metade)
        else:
            self._preparar()

    def _depois_da_metade(self, vez: int) -> None:
        chamada = _primeiro_nome(self.nome)
        self._montar_resultado()
        self._ainda(vez)
        if self.voltou_alguem:
            self.planilha = self.original  # quem foi liberado so esta na original
        cont = self.fim.get("continuacao")
        faltam = para_abrir(self.planilha if self.voltou_alguem or not cont else Path(cont["arquivo"]))
        quantos = faltam.get(self.nome, {}).get("quantos", 0)
        if not quantos:
            return self._terminou()
        self.mudar(pose="festa", faz="Boa!", dados={**self.estado["dados"], "a_mao": self.a_mao, "liberado": quantos})
        self.falar(f"Valeu, {chamada}! A planilha com {_quantos(quantos, 'cliente que falta', 'clientes que faltam')} já está "
                   "no robô. **Podemos continuar?**")
        self._opcoes(("continuar", "", "Podemos continuar"))

    def continuar(self) -> None:
        with self.novidade:
            if self.rodando or self.estado.get("fase") not in ("parou", "metade"):
                return
            if any(not i["resolvido"] for i in self.a_mao):
                return
            self.falar("Podemos continuar", dela=False)
            cont = self.fim.get("continuacao")
            if cont and not self.voltou_alguem and Path(cont["arquivo"]).is_file():
                self.planilha = Path(cont["arquivo"])
            self.voltou_alguem = False
            self.seguir_direto = True
            self._preparar()

    # --------------------------------------------------------------- resto

    def relatorio(self) -> str:
        return self.fim.get("relatorio", "")

    def abrir_arquivo(self, qual: str) -> None:
        """So abre o que a propria Ana criou: a tela manda um apelido, nunca um caminho."""
        cont = self.fim.get("continuacao") or {}
        alvo = {"planilha": self.planilha, "resultado": self.resultado,
                "continuar": Path(cont["arquivo"]) if cont else None,
                "pasta": self.original.parent if self.original else None}.get(qual)
        if alvo is None or not Path(alvo).exists():
            self.falar("Não achei esse arquivo. Ele pode ter mudado de pasta.")
            return
        if self.rodando:
            self.falar("Abrir agora ia ficar na frente do i-Manager e parar o robô. Espera ele terminar.")
            return
        self._abrir_no_windows(alvo)

    def perguntar(self, texto: str) -> None:
        texto = " ".join(str(texto).split())[:300]
        if texto:
            self.falar(texto, dela=False)
            self.falar(responder(texto))

    def agir(self, acao: str, valor=None) -> dict:
        """A porta unica por onde a tela pede alguma coisa."""
        valor = "" if valor is None else valor
        com_valor = {"aba": self.aba, "mes": self.mes, "atendente": self.atendente, "abrir": self.abrir,
                     "finalizei": self.finalizei, "nao_existe": self.nao_existe, "abrir_arquivo": self.abrir_arquivo,
                     "perguntar": self.perguntar}
        sem_valor = {"nova": self.nova, "usar": self.usar, "conferir": self.conferir, "parar": self.parar,
                     "continuar": self.continuar}
        if acao == "relatorio":
            return {"texto": self.relatorio()}
        if acao == "parar_agora":
            self.parar(agora=True)
        elif acao in com_valor:
            com_valor[acao](valor if acao == "abrir" else str(valor))
        elif acao in sem_valor:
            sem_valor[acao]()
        else:
            raise ValueError("acao desconhecida")
        return {}


class _FicouParaTras(Exception):
    """A atendente recomecou enquanto este trabalho corria."""


class _Outro:
    """O robo que outra janela ligou: so da para saber se ele ainda existe."""

    returncode = None

    @staticmethod
    def poll():
        return None if registro.ocupado() else 0
