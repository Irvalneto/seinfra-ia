"""Sumário das peças de um processo: o modelo identifica cada peça e as páginas em que está."""

import json
import re

from ..agente.llm import FimModelo, ModeloLLM, TextoParcial, Turno

MAX_INDICE = 400_000
CHARS_POR_PAGINA = 400
SISTEMA = (
    "Você organiza processos administrativos de obras públicas da Prefeitura de Belém. "
    "Recebe o início do texto de cada página e identifica as peças do processo e as páginas de cada uma. "
    "Tipos de peça: edital, proposta, contrato, termo aditivo, apostilamento, medição, nota de empenho, ART/RRT, "
    "publicação, parecer jurídico, projeto básico, planilha orçamentária, ofício, outros. "
    'Responda SOMENTE com JSON: [{"peca": "...", "paginas": "inicio-fim", "observacao": "..."}]. '
    "Não invente peças que não aparecem no texto."
)
_RE_PAGINAS = re.compile(r"^\s*(\d+)\s*(?:-\s*(\d+))?\s*$")


def _indice(paginas: list[tuple[int, str]]) -> str:
    linhas, total = [], 0
    for numero, texto in paginas:
        linha = f"pág. {numero}: {' '.join(texto.split())[:CHARS_POR_PAGINA]}"
        if total + len(linha) > MAX_INDICE:
            linhas.append("[índice cortado por tamanho]")
            break
        linhas.append(linha)
        total += len(linha) + 1
    return "\n".join(linhas)


def _validos(itens, ultima_pagina: int) -> list[dict]:
    validos = []
    for it in itens if isinstance(itens, list) else []:
        if not isinstance(it, dict) or not str(it.get("peca") or "").strip():
            continue
        m = _RE_PAGINAS.match(str(it.get("paginas") or ""))
        if not m:
            continue
        ini, fim = int(m.group(1)), int(m.group(2) or m.group(1))
        if not (1 <= ini <= fim <= ultima_pagina):
            continue
        validos.append({"peca": str(it["peca"]).strip(), "paginas": str(it["paginas"]).replace(" ", ""),
                        "observacao": str(it.get("observacao") or "").strip()})
    return validos


def gerar_sumario(llm: ModeloLLM, modelo: str, paginas: list[tuple[int, str]], uso: dict | None = None) -> list[dict]:
    """Levanta ErroModelo se o modelo falhar; devolve [] se a resposta não for um JSON válido.

    `uso["modelo"]` recebe o modelo servido (senão o configurado), para a auditoria.
    """
    partes, servido = [], None
    for e in llm.gerar(SISTEMA, [Turno("usuario", texto=_indice(paginas))], [], modelo, esforco="analise"):
        if isinstance(e, TextoParcial):
            partes.append(e.texto)
        elif isinstance(e, FimModelo) and e.modelo:
            servido = e.modelo
    if uso is not None:
        uso["modelo"] = servido or modelo
    texto = "".join(partes)
    bruto = re.sub(r"^```(?:json)?\s*|\s*```$", "", texto.strip())
    try:
        itens = json.loads(bruto)
    except json.JSONDecodeError:
        m = re.search(r"\[.*\]", bruto, re.S)
        try:
            itens = json.loads(m.group(0)) if m else []
        except json.JSONDecodeError:
            itens = []
    return _validos(itens, max((n for n, _ in paginas), default=0))
