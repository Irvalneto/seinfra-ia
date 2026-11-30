"""Ferramentas que o agente chama (function calling) sobre o acervo normativo."""

import re
from dataclasses import dataclass, field
from typing import get_args

from ..busca.hibrida import Filtros, Resultado, buscar, ler_dispositivo, listar_normas
from ..corpus.chunker import normalizar_artigo
from ..corpus.modelos import Orgao
from .harness import Harness

LIMITE_TEXTO = 2500
ORGAOS = list(get_args(Orgao))
TIPOS_DOCUMENTO = ["parecer", "checklist", "nota_tecnica"]
SKILLS = ["consulta-normativa", "analise-documento", "parecer-controle-interno", "checklist", "nota-tecnica"]

DECLARACOES: list[dict] = [
    {
        "name": "buscar_normas",
        "description": "Busca no acervo normativo (TCM-PA, União, Pará, Belém) os dispositivos relevantes para a consulta. "
        "Referências explícitas como 'art. 125 da Lei 14.133' são resolvidas direto.",
        "parameters": {
            "type": "object",
            "properties": {
                "consulta": {"type": "string", "description": "Pergunta ou termos técnicos a buscar."},
                "orgaos": {"type": "array", "items": {"type": "string", "enum": ORGAOS},
                           "description": "Restringe a normas destes órgãos."},
                "incluir_revogadas": {"type": "boolean", "description": "Incluir normas revogadas (padrão: sim)."},
                "k": {"type": "integer", "description": "Quantidade de resultados (padrão 8, máximo 15)."},
            },
            "required": ["consulta"],
        },
    },
    {
        "name": "ler_dispositivo",
        "description": "Lê o texto integral de um artigo de uma norma do acervo (todas as partes).",
        "parameters": {
            "type": "object",
            "properties": {
                "norma_id": {"type": "string", "description": "Id da norma, ex.: lei-14133-2021, in-22-2021-tcmpa."},
                "artigo": {"type": "string", "description": "Número do artigo, ex.: '125', '6-A', 'ADCT-10'."},
            },
            "required": ["norma_id", "artigo"],
        },
    },
    {
        "name": "listar_normas",
        "description": "Lista as normas do acervo com ementa e situação de vigência.",
        "parameters": {
            "type": "object",
            "properties": {"orgao": {"type": "string", "enum": ORGAOS, "description": "Filtra por órgão."}},
        },
    },
    {
        "name": "carregar_skill",
        "description": "Carrega as instruções detalhadas de uma habilidade (estrutura de parecer, checklist etc.).",
        "parameters": {
            "type": "object",
            "properties": {"nome": {"type": "string", "enum": SKILLS}},
            "required": ["nome"],
        },
    },
    {
        "name": "gerar_documento",
        "description": "Gera o arquivo Word (DOCX) de uma minuta. Use só quando o usuário pedir o arquivo.",
        "parameters": {
            "type": "object",
            "properties": {
                "tipo": {"type": "string", "enum": TIPOS_DOCUMENTO},
                "titulo": {"type": "string", "description": "Título curto da minuta."},
                "conteudo_markdown": {"type": "string", "description": "Conteúdo completo em Markdown."},
            },
            "required": ["tipo", "titulo", "conteudo_markdown"],
        },
    },
]


@dataclass
class ContextoFerramentas:
    conn: object
    embedder: object
    harness: Harness
    lidos: dict[tuple[str, str | None], Resultado] = field(default_factory=dict)
    documentos: list[dict] = field(default_factory=list)
    documentos_conversa: list[dict] = field(default_factory=list)  # processos anexados à conversa
    paginas_lidas: set[tuple[int, int]] = field(default_factory=set)


def _item(r: Resultado) -> dict:
    texto = r.texto if len(r.texto) <= LIMITE_TEXTO else r.texto[:LIMITE_TEXTO] + "… [texto cortado; use ler_dispositivo]"
    return {"norma_id": r.norma_id, "norma_titulo": r.norma_titulo, "rotulo": r.rotulo, "artigo": r.artigo,
            "situacao": r.situacao, "nota_vigencia": r.nota_vigencia, "texto": texto}


def _registrar(ctx: ContextoFerramentas, resultados: list[Resultado]) -> dict:
    for r in resultados:
        ctx.lidos.setdefault((r.norma_id, r.artigo), r)
    return {"resultados": [_item(r) for r in resultados]}


def _exigir(args: dict, *nomes: str) -> None:
    faltando = [n for n in nomes if not args.get(n)]
    if faltando:
        raise ValueError(f"argumento obrigatório ausente: {', '.join(faltando)}")


def _buscar_normas(args: dict, ctx: ContextoFerramentas) -> dict:
    _exigir(args, "consulta")
    orgaos = args.get("orgaos") or None
    if orgaos and any(o not in ORGAOS for o in orgaos):
        raise ValueError(f"órgão inválido; use um de: {', '.join(ORGAOS)}")
    k = max(1, min(int(args.get("k") or 8), 15))
    filtros = Filtros(orgaos=orgaos, incluir_revogadas=args.get("incluir_revogadas", True))
    return _registrar(ctx, buscar(ctx.conn, ctx.embedder, args["consulta"], filtros, k=k))


def _artigo_normalizado(artigo) -> str:
    """'art. 125', '125º', ' 6º-A ' → '125', '6-A'; 'adct-10' → 'ADCT-10'."""
    s = re.sub(r"^(?:arts?\.?|artigos?)\s*", "", str(artigo).strip(), flags=re.IGNORECASE)
    return normalizar_artigo(s) if s[:1].isdigit() else s.upper()


def _ler_dispositivo(args: dict, ctx: ContextoFerramentas) -> dict:
    _exigir(args, "norma_id", "artigo")
    resultados = ler_dispositivo(ctx.conn, args["norma_id"], _artigo_normalizado(args["artigo"]))
    if not resultados:
        return {"erro": f"Dispositivo não encontrado no acervo: art. {args['artigo']} da norma {args['norma_id']}."}
    return _registrar(ctx, resultados)


def _listar_normas(args: dict, ctx: ContextoFerramentas) -> dict:
    orgao = args.get("orgao") or None
    if orgao and orgao not in ORGAOS:
        raise ValueError(f"órgão inválido; use um de: {', '.join(ORGAOS)}")
    return {"normas": [dict(n) for n in listar_normas(ctx.conn, orgao)]}


def _carregar_skill(args: dict, ctx: ContextoFerramentas) -> dict:
    _exigir(args, "nome")
    return {"skill": ctx.harness.skill(args["nome"]).corpo}


def _gerar_documento(args: dict, ctx: ContextoFerramentas) -> dict:
    _exigir(args, "tipo", "titulo", "conteudo_markdown")
    if args["tipo"] not in TIPOS_DOCUMENTO:
        raise ValueError(f"tipo inválido; use um de: {', '.join(TIPOS_DOCUMENTO)}")
    ctx.documentos.append({k: args[k] for k in ("tipo", "titulo", "conteudo_markdown")})
    return {"ok": True, "aviso": "O documento será gerado ao final da resposta."}


LIMITE_PAGINA = 3000  # por página nos resultados de busca
LIMITE_LEITURA = 40_000  # por chamada de ler_paginas, dividido entre as páginas pedidas
MARCA_CORTE = "… [página cortada: use ler_paginas só desta página para ler o resto]"

DECLARACOES_PROCESSO: list[dict] = [
    {
        "name": "listar_documentos",
        "description": "Lista os processos/documentos anexados a esta conversa, com status e número de páginas.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "sumario_do_processo",
        "description": "Sumário das peças do processo (edital, contrato, aditivo, medição, ART…) e as páginas de cada uma.",
        "parameters": {"type": "object", "properties": {"documento_id": {"type": "integer"}}, "required": ["documento_id"]},
    },
    {
        "name": "buscar_no_processo",
        "description": "Busca no texto do processo anexado as páginas relevantes para a consulta.",
        "parameters": {
            "type": "object",
            "properties": {"documento_id": {"type": "integer"}, "consulta": {"type": "string"},
                           "k": {"type": "integer", "description": "Quantidade de páginas (padrão 6, máximo 10)."}},
            "required": ["documento_id", "consulta"],
        },
    },
    {
        "name": "ler_paginas",
        "description": "Lê o texto integral de um intervalo de páginas do processo (no máximo 10 por vez).",
        "parameters": {
            "type": "object",
            "properties": {"documento_id": {"type": "integer"}, "inicio": {"type": "integer"}, "fim": {"type": "integer"}},
            "required": ["documento_id", "inicio", "fim"],
        },
    },
]


def declaracoes(ctx: ContextoFerramentas) -> list[dict]:
    """Ferramentas do acervo sempre; as do processo só quando a conversa tem documentos anexados."""
    return DECLARACOES + DECLARACOES_PROCESSO if ctx.documentos_conversa else list(DECLARACOES)


def _documento(args: dict, ctx: ContextoFerramentas) -> tuple[dict | None, dict | None]:
    """(documento, erro): só documentos desta conversa; expirado vira erro claro."""
    try:
        did = int(args.get("documento_id"))
    except (TypeError, ValueError):
        return None, {"erro": "Informe o documento_id (veja listar_documentos)."}
    doc = next((d for d in ctx.documentos_conversa if d["id"] == did), None)
    if doc is None:
        return None, {"erro": "Documento não encontrado nesta conversa."}
    if doc.get("expirado") or doc.get("status") == "expirado":
        return None, {"erro": f"O documento {doc['nome_original']} expirou e foi apagado (retenção de 90 dias)."}
    return doc, None


def _com_aviso_de_andamento(doc: dict, resposta: dict) -> dict:
    if doc["status"] in ("recebido", "processando"):
        resposta["aviso"] = f"Processamento em andamento: {doc['paginas_processadas']} de {doc['paginas_total']} páginas."
    return resposta


def _paginas(ctx: ContextoFerramentas, trechos, limite: int = LIMITE_PAGINA) -> list[dict]:
    itens = []
    for t in trechos:
        ctx.paginas_lidas.add((t.documento_id, t.numero))
        texto = t.texto if len(t.texto) <= limite else t.texto[:limite] + MARCA_CORTE
        if t.origem == "pendente_ocr":
            texto = texto or "[página sem texto: aguardando OCR]"
        itens.append({"documento_id": t.documento_id, "pagina": t.numero, "origem": t.origem, "texto": texto})
    return itens


def _listar_documentos(args: dict, ctx: ContextoFerramentas) -> dict:
    return {"documentos": [{k: d[k] for k in ("id", "nome_original", "tipo", "status", "paginas_total", "paginas_processadas")}
                           for d in ctx.documentos_conversa]}


def _sumario_do_processo(args: dict, ctx: ContextoFerramentas) -> dict:
    doc, erro = _documento(args, ctx)
    if erro:
        return erro
    linha = ctx.conn.execute("SELECT sumario FROM documentos_enviados WHERE id = %s", (doc["id"],)).fetchone()
    if not linha or not linha["sumario"]:
        return {"erro": "Sumário indisponível; use buscar_no_processo."}
    return _com_aviso_de_andamento(doc, {"sumario": linha["sumario"]})


def _buscar_no_processo(args: dict, ctx: ContextoFerramentas) -> dict:
    from ..processos.indice import buscar_no_processo

    doc, erro = _documento(args, ctx)
    if erro:
        return erro
    _exigir(args, "consulta")
    k = max(1, min(int(args.get("k") or 6), 10))
    return _com_aviso_de_andamento(doc, {"paginas": _paginas(ctx, buscar_no_processo(ctx.conn, ctx.embedder, doc["id"], args["consulta"], k))})


def _ler_paginas(args: dict, ctx: ContextoFerramentas) -> dict:
    from ..processos.indice import ler_paginas

    doc, erro = _documento(args, ctx)
    if erro:
        return erro
    _exigir(args, "inicio")
    inicio = int(args["inicio"])
    fim = int(args.get("fim") or inicio)
    trechos = ler_paginas(ctx.conn, doc["id"], inicio, fim)
    if not trechos:
        return {"erro": f"Páginas {inicio}–{fim} não encontradas (o documento tem {doc['paginas_total']} páginas)."}
    limite = max(LIMITE_PAGINA, LIMITE_LEITURA // len(trechos))
    return _com_aviso_de_andamento(doc, {"paginas": _paginas(ctx, trechos, limite)})


_EXECUTORES = {
    "buscar_normas": _buscar_normas,
    "ler_dispositivo": _ler_dispositivo,
    "listar_normas": _listar_normas,
    "carregar_skill": _carregar_skill,
    "gerar_documento": _gerar_documento,
    "listar_documentos": _listar_documentos,
    "sumario_do_processo": _sumario_do_processo,
    "buscar_no_processo": _buscar_no_processo,
    "ler_paginas": _ler_paginas,
}


def executar_ferramenta(nome: str, args: dict, ctx: ContextoFerramentas) -> dict:
    """Executa a ferramenta; nunca levanta para o modelo — erros viram {"erro": ...} em português."""
    executor = _EXECUTORES.get(nome)
    if executor is None:
        return {"erro": f"Ferramenta inexistente: {nome}. Disponíveis: {', '.join(_EXECUTORES)}."}
    try:
        return executor(dict(args or {}), ctx)
    except (ValueError, KeyError, TypeError) as e:
        return {"erro": f"Argumentos inválidos para {nome}: {e}"}
    except Exception as e:  # noqa: BLE001 — falha de banco etc.: o modelo recebe a explicação
        if hasattr(ctx.conn, "rollback"):
            ctx.conn.rollback()
        return {"erro": f"Falha ao executar {nome}: {e.__class__.__name__}."}
