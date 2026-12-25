"""Busca no acervo: referências explícitas primeiro, depois fusão (RRF) de busca textual e vetorial.

Estas funções são as ferramentas que o agente usa: buscar(), ler_dispositivo(), listar_normas().
"""

import logging
import re
from dataclasses import dataclass
from typing import Literal

import numpy as np
import psycopg

from ..corpus.modelos import Orgao
from .embeddings import Embedder
from .identidade import IdentidadeDiferente, embedder_confere
from .referencias import extrair_referencias, resolver

# Siglas e termos do domínio expandidos só na busca textual (a vetorial recebe a pergunta original).
SIGLAS = {
    "BDI": "benefícios e despesas indiretas",
    "RRT": "registro de responsabilidade técnica",
    "LOA": "lei orçamentária anual",
    "LDO": "lei de diretrizes orçamentárias",
    "PPA": "plano plurianual",
    "UCCI": "unidade central de controle interno",
    "SINAPI": "sistema nacional de pesquisa de custos e índices",
    "SICRO": "sistema de custos referenciais de obras",
    "ETP": "estudo técnico preliminar",
    "TR": "termo de referência",
}
SINONIMOS = {
    "aditivo": "acréscimos supressões alteração contratual",
    "aditivos": "acréscimos supressões alteração contratual",
    "apostilamento": "apostila reajuste",
}
_REF_ARTIGO = re.compile(r"\b(?:arts?|artigos?)\b\.?\s*\d+[º°o]?(?:\s*-\s*[A-Za-z]\b)?", re.IGNORECASE)
_SIGLA_ART = re.compile(r"\bART\b(?!\s*\.|\s*\d)")  # "ART" maiúsculo, sem número: Anotação de Resp. Técnica

logger = logging.getLogger(__name__)

RRF_K = 60
TOP_CANDIDATOS = 30

_COLUNAS = """d.id, d.norma_id, n.titulo AS norma_titulo, d.rotulo, d.artigo, d.parte, d.hierarquia, d.texto,
              n.situacao, n.nota_vigencia, n.fonte_url"""


@dataclass
class Filtros:
    orgaos: list[Orgao] | None = None
    norma_ids: list[str] | None = None
    incluir_revogadas: bool = True


@dataclass
class Resultado:
    norma_id: str
    norma_titulo: str
    rotulo: str
    artigo: str | None
    parte: int
    hierarquia: list[str]
    texto: str
    situacao: str
    nota_vigencia: str
    fonte_url: str
    score: float
    origem: Literal["referencia", "hibrida"]


def preparar_consulta_textual(consulta: str) -> str:
    texto = _SIGLA_ART.sub("anotação de responsabilidade técnica", consulta)
    texto = _REF_ARTIGO.sub(" ", texto)
    for sigla, extenso in SIGLAS.items():
        texto = re.sub(rf"\b{sigla}\b", f"{sigla} {extenso}", texto, flags=re.IGNORECASE)
    for termo, extra in SINONIMOS.items():
        texto = re.sub(rf"\b{termo}\b", f"{termo} {extra}", texto, flags=re.IGNORECASE)
    return " ".join(texto.split())


def _resultado(linha: dict, score: float, origem: str) -> Resultado:
    campos = {k: v for k, v in linha.items() if k not in ("id", "r")}
    return Resultado(**campos, score=score, origem=origem)


def _where(f: Filtros) -> tuple[str, list]:
    cond, params = [], []
    if f.orgaos:
        cond.append("n.orgao = ANY(%s)")
        params.append(list(f.orgaos))
    if f.norma_ids:
        cond.append("d.norma_id = ANY(%s)")
        params.append(list(f.norma_ids))
    if not f.incluir_revogadas:
        cond.append("n.situacao <> 'revogada'")
    return (" AND " + " AND ".join(cond)) if cond else "", params


def ler_dispositivo(conn: psycopg.Connection, norma_id: str, artigo: str) -> list[Resultado]:
    linhas = conn.execute(
        f"""SELECT {_COLUNAS} FROM dispositivos d JOIN normas n ON n.id = d.norma_id
            WHERE d.norma_id = %s AND d.artigo = %s ORDER BY d.parte""",
        (norma_id, artigo),
    ).fetchall()
    return [_resultado(l, 1.0, "referencia") for l in linhas]


def obter_norma(conn: psycopg.Connection, norma_id: str) -> dict | None:
    return conn.execute(
        """SELECT id, titulo, tipo, numero, ano, orgao, ementa, situacao, nota_vigencia, fonte_url
           FROM normas WHERE id = %s""", (norma_id,)).fetchone()


def listar_dispositivos(conn: psycopg.Connection, norma_id: str) -> list[dict]:
    """Um item por artigo, na ordem do texto (partes de um artigo longo viram um só)."""
    return conn.execute(
        """SELECT rotulo, artigo, hierarquia FROM (
               SELECT DISTINCT ON (artigo) rotulo, artigo, hierarquia, ordem FROM dispositivos
               WHERE norma_id = %s AND artigo IS NOT NULL ORDER BY artigo, ordem) a
           ORDER BY ordem""", (norma_id,)).fetchall()


def listar_normas(conn: psycopg.Connection, orgao: Orgao | None = None) -> list[dict]:
    sql = """SELECT id, titulo, tipo, numero, ano, orgao, ementa, situacao, nota_vigencia FROM normas"""
    params: list = []
    if orgao:
        sql += " WHERE orgao = %s"
        params.append(orgao)
    return conn.execute(sql + " ORDER BY orgao, tipo, ano, numero", params).fetchall()


def _sql_vetorial(where: str) -> str:
    if not where:
        return f"""SELECT {_COLUNAS} FROM dispositivos d JOIN normas n ON n.id = d.norma_id
                   WHERE d.embedding IS NOT NULL ORDER BY d.embedding <=> %s LIMIT {TOP_CANDIDATOS}"""
    # Com filtro, busca exata: o HNSW filtraria só depois de pegar ~ef_search vizinhos do acervo todo.
    return f"""WITH candidatos AS MATERIALIZED (
                   SELECT {_COLUNAS}, d.embedding FROM dispositivos d JOIN normas n ON n.id = d.norma_id
                   WHERE d.embedding IS NOT NULL {where})
               SELECT id, norma_id, norma_titulo, rotulo, artigo, parte, hierarquia, texto, situacao,
                      nota_vigencia, fonte_url
               FROM candidatos ORDER BY embedding <=> %s LIMIT {TOP_CANDIDATOS}"""


def _textuais(conn: psycopg.Connection, consulta: str, where: str, params: list) -> list[dict]:
    return conn.execute(
        f"""SELECT {_COLUNAS}, ts_rank(d.tsv, q, 1) AS r
            FROM dispositivos d JOIN normas n ON n.id = d.norma_id,
                 (SELECT NULLIF(replace(plainto_tsquery('portuguese', f_normalizar(%s))::text, '&', '|'), '')::tsquery AS q) qq
            WHERE q IS NOT NULL AND d.tsv @@ q {where}
            ORDER BY r DESC LIMIT {TOP_CANDIDATOS}""",
        [preparar_consulta_textual(consulta), *params],
    ).fetchall()


def buscar_textual(conn: psycopg.Connection, consulta: str, filtros: Filtros | None = None) -> list[Resultado]:
    """Só a parte textual da busca (diagnóstico e testes)."""
    where, params = _where(filtros or Filtros())
    return [_resultado(l, float(l["r"]), "hibrida") for l in _textuais(conn, consulta, where, params)]


def buscar(
    conn: psycopg.Connection,
    embedder: Embedder,
    consulta: str,
    filtros: Filtros | None = None,
    k: int = 8,
) -> list[Resultado]:
    filtros = filtros or Filtros()

    # 1. Referências explícitas: artigo citado vai primeiro; norma citada sem artigo restringe a busca.
    diretos: list[Resultado] = []
    normas_citadas: list[str] = []
    for ref in extrair_referencias(consulta):
        norma_id = resolver(conn, ref)
        if not norma_id:
            continue
        if ref.artigo:
            diretos += [r for r in ler_dispositivo(conn, norma_id, ref.artigo) if r not in diretos]
        elif norma_id not in normas_citadas:
            normas_citadas.append(norma_id)
    if normas_citadas and not filtros.norma_ids and not diretos:
        filtros = Filtros(filtros.orgaos, normas_citadas, filtros.incluir_revogadas)
    ja = {(r.norma_id, r.artigo, r.parte) for r in diretos}

    where, params = _where(filtros)
    base = "FROM dispositivos d JOIN normas n ON n.id = d.norma_id"

    # 2. Texto (OR entre os termos, sem acento, dicionário português).
    textuais = _textuais(conn, consulta, where, params)

    # 3. Vetor (similaridade de cosseno).
    # Se o embedding da consulta falhar (cota do Gemini, rede), segue só com a busca textual.
    try:
        vetor = np.array(embedder.embed_consulta(consulta), dtype=np.float32)
    except Exception as e:  # noqa: BLE001
        logger.warning("embedding da consulta indisponível (%s); busca só textual", e.__class__.__name__)
        vetoriais = []
    else:
        try:
            with conn.transaction():
                if not embedder_confere(conn, embedder, "dispositivos", escrita=False):
                    raise IdentidadeDiferente("embedder de outro modelo que o indexado")
                vetoriais = conn.execute(_sql_vetorial(where), [*params, vetor]).fetchall()
        except (psycopg.errors.DataException, IdentidadeDiferente) as e:  # aplicação antiga após a troca de modelo
            logger.warning("vetores do banco incompatíveis com a consulta (%s); busca só textual", e.__class__.__name__)
            vetoriais = []

    # 4. Fusão por ranking recíproco.
    pontos: dict[int, float] = {}
    linhas: dict[int, dict] = {}
    for lista in (textuais, vetoriais):
        for pos, linha in enumerate(lista, start=1):
            pontos[linha["id"]] = pontos.get(linha["id"], 0.0) + 1.0 / (RRF_K + pos)
            linhas[linha["id"]] = linha
    ordenados = sorted(pontos, key=lambda i: pontos[i], reverse=True)
    hibridos = [
        _resultado(linhas[i], pontos[i], "hibrida")
        for i in ordenados
        if (linhas[i]["norma_id"], linhas[i]["artigo"], linhas[i]["parte"]) not in ja
    ]
    # artigos citados explicitamente nunca são cortados por k; k limita só os demais
    return diretos + hibridos[: max(0, k - len(diretos))]
