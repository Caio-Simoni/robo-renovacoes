# -*- coding: utf-8 -*-
"""
Confere se o i-Manager esta pronto para o robo. SO LE: nao clica nem digita.

Devolve os quatro itens, na ordem em que a atendente resolve, cada um com
(o que se confere, tudo certo?, o que fazer se nao estiver).
"""

from __future__ import annotations


def conferir() -> list[tuple[str, bool, str]]:
    import config
    import ui  # aqui dentro: demora um segundo e a janela nao precisa esperar

    sessoes = ui.sessoes_abertas()
    if sessoes == 0:
        return [("Uma sessão só do i-Manager", False, "O i-Manager não está aberto. Abra na tela de Atendimento.")]
    if sessoes > 1:
        return [("Uma sessão só do i-Manager", False,
                 f"Há {sessoes} i-Manager abertos. Feche todos menos um.")]
    itens = [("Uma sessão só do i-Manager", True, "")]

    caixas = ui.dialogos_abertos()
    texto = " ".join(caixas[0][1].split())[:90] if caixas else ""
    itens.append(("Nenhum aviso na tela", not caixas,
                  f'O i-Manager está com um aviso aberto: "{texto}". Responda e feche.' if caixas else ""))
    if caixas:
        return itens  # com aviso aberto as telas nao respondem direito

    atendimento = ui.telas("atendimento")
    sobrando = [n for n in ("os_inclusao", "os_lista", "historico_form", "historico_lista") if ui.telas(n)]
    if len(atendimento) != 1:
        itens.append(("Tela de Atendimento aberta", False,
                      "Abra a tela de Atendimento." if not atendimento
                      else "Há mais de uma tela de Atendimento. Deixe só uma."))
        return itens
    itens.append(("Tela de Atendimento aberta", not sobrando,
                  "Ficou uma tela de histórico ou de ordem de serviço aberta. Se a ordem já foi criada, "
                  "grave o histórico; se não, feche. Deixe só a de Atendimento." if sobrando else ""))

    rotulo = ui.mapa_de_campos(atendimento[0].handle).get(config.ATENDIMENTO["filtro_rotulo"], "").strip()
    certo = config.FILTRO_ESPERADO.upper() in ui.normalizar(rotulo)
    itens.append(("Filtro em Contrato", certo,
                  "" if certo else f'O Filtro está em "{rotulo.rstrip(":") or "nada"}". Mude para Contrato.'))
    return itens
