"""Avaliação do agente com as perguntas-gabarito: as citações finais trazem a norma/artigo esperados?"""

import time
from dataclasses import dataclass, field

from .agente import Agente, EventoFim


@dataclass
class RelatorioAgente:
    acertos_citacao: float
    com_aviso_nao_verificada: int
    incompletas: int
    detalhes: list[dict] = field(default_factory=list)


def _acertou(citacoes: list[dict], esperados: list[dict]) -> bool:
    return any(c.get("norma_id") == e["norma"] and (e.get("artigo") is None or c.get("artigo") == str(e["artigo"]))
               for c in citacoes for e in esperados)


def avaliar_agente(agente: Agente, perguntas: list[dict], espera_s: float = 7.0) -> RelatorioAgente:
    detalhes = []
    for i, p in enumerate(perguntas):
        if i and espera_s:
            time.sleep(espera_s)  # respeita a cota de requisições por minuto do plano gratuito
        fim = next(e for e in agente.responder(p["pergunta"], []) if isinstance(e, EventoFim))
        detalhes.append({
            "pergunta": p["pergunta"], "acertou": fim.completa and _acertou(fim.citacoes, p["esperado"]),
            "citacoes": [f'{c["norma_id"]} art. {c["artigo"]}' if "norma_id" in c else f'{c["nome"]} fls. {c["pagina"]}'
                         for c in fim.citacoes],
            "avisos": fim.avisos, "completa": fim.completa,
        })
    n = len(detalhes) or 1
    return RelatorioAgente(
        acertos_citacao=sum(d["acertou"] for d in detalhes) / n,
        com_aviso_nao_verificada=sum(any("não verificada" in a for a in d["avisos"]) for d in detalhes),
        incompletas=sum(not d["completa"] for d in detalhes),
        detalhes=detalhes,
    )


def relatorio_md(rel: RelatorioAgente) -> str:
    linhas = ["# Avaliação do agente", "",
              f"- Acerto de citação: {rel.acertos_citacao:.0%}",
              f"- Respostas com citação não verificada: {rel.com_aviso_nao_verificada}",
              f"- Respostas incompletas (erro do modelo): {rel.incompletas}", "",
              "| Pergunta | Acertou | Citações | Avisos |", "|---|---|---|---|"]
    for d in rel.detalhes:
        linhas.append(f'| {d["pergunta"]} | {"sim" if d["acertou"] else "não"} | {"; ".join(d["citacoes"]) or "—"} | '
                      f'{"; ".join(d["avisos"]).replace("|", "/") or "—"} |')
    return "\n".join(linhas) + "\n"
