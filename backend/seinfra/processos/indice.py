"""Índice das páginas de um processo enviado: texto (sempre) e embeddings (quando houver cota)."""

import logging
import re
from dataclasses import dataclass

import numpy as np
import psycopg

from ..busca.embeddings import Embedder
from ..busca.hibrida import RRF_K, preparar_consulta_textual
from ..busca.identidade import IdentidadeDiferente, embedder_confere
from .extracao import Pagina

logger = logging.getLogger(__name__)

MAX_PAGINAS_LEITURA = 10
TOP_CANDIDATOS = 30
_RE_FOLHA = re.compile(r"\b(?:fls?\.?|folhas?|p[áa]g(?:ina)?s?\.?|p\.)\s*(\d+)", re.IGNORECASE)


@dataclass
class TrechoProcesso:
    documento_id: int
    numero: int
    texto: str
    origem: str
    score: float = 0.0


def texto_embedding_pagina(numero: int, texto: str) -> str:
    """Texto enviado ao modelo de embeddings para uma página (o mesmo no envio e no reindexar)."""
    return f"pág. {numero}\n{texto}"


def gravar_paginas(conn: psycopg.Connection, documento_id: int, paginas: list[Pagina], embedder: Embedder | None) -> bool:
    """Grava (ou substitui) as páginas; devolve False se os embeddings não puderam ser calculados."""
    com_texto = [p for p in paginas if p.origem not in ("pendente_ocr", "vazia") and p.texto.strip()]
    vetores: dict[int, list[float]] = {}
    ok = True
    if embedder is not None and com_texto:
        try:
            vs = embedder.embed_documentos([texto_embedding_pagina(p.numero, p.texto) for p in com_texto])
            vetores = {p.numero: v for p, v in zip(com_texto, vs)}
        except Exception as e:  # noqa: BLE001 — cota do Gemini etc.: a busca textual continua funcionando
            logger.warning("embeddings das páginas indisponíveis (%s)", e.__class__.__name__)
            ok = False
    sql = """INSERT INTO paginas_documento (documento_id, numero, texto, origem, embedding)
               VALUES (%s, %s, %s, %s, %s)
               ON CONFLICT (documento_id, numero) DO UPDATE
               SET texto = EXCLUDED.texto, origem = EXCLUDED.origem, embedding = EXCLUDED.embedding"""

    def _linhas(com_vetor: bool):
        return [(documento_id, p.numero, p.texto, p.origem,
                 np.array(vetores[p.numero], dtype=np.float32) if com_vetor and p.numero in vetores else None)
                for p in paginas]

    try:
        with conn.transaction(), conn.cursor() as cur:
            if vetores and not embedder_confere(conn, embedder, "paginas_documento", escrita=True):
                # troca para outro modelo feita com esta aplicação no ar: grava o texto sem vetor; o
                # `seinfra-corpus reindexar` com a configuração nova completa depois
                logger.warning("embeddings das páginas são de outro modelo que o indexado; gravadas sem embedding")
                vetores, ok = {}, False
            cur.executemany(sql, _linhas(True))
    except psycopg.errors.DataException as e:  # dimensão do banco mudou: grava o texto sem vetor
        logger.warning("vetores das páginas incompatíveis com o banco (%s); gravadas sem embedding", e.__class__.__name__)
        with conn.transaction(), conn.cursor() as cur:
            cur.executemany(sql, _linhas(False))
        ok = False
    conn.commit()
    return ok


def _trecho(linha: dict, score: float = 0.0) -> TrechoProcesso:
    return TrechoProcesso(linha["documento_id"], linha["numero"], linha["texto"], linha["origem"], score)


def ler_paginas(conn: psycopg.Connection, documento_id: int, inicio: int, fim: int) -> list[TrechoProcesso]:
    if fim < inicio:
        inicio, fim = fim, inicio
    if fim - inicio + 1 > MAX_PAGINAS_LEITURA:
        raise ValueError(f"Leia no máximo {MAX_PAGINAS_LEITURA} páginas por vez.")
    linhas = conn.execute(
        """SELECT documento_id, numero, texto, origem FROM paginas_documento
           WHERE documento_id = %s AND numero BETWEEN %s AND %s ORDER BY numero""",
        (documento_id, inicio, fim),
    ).fetchall()
    return [_trecho(l, 1.0) for l in linhas]


def buscar_no_processo(conn: psycopg.Connection, embedder: Embedder, documento_id: int, consulta: str,
                       k: int = 6) -> list[TrechoProcesso]:
    diretos: list[TrechoProcesso] = []
    for m in _RE_FOLHA.finditer(consulta):
        diretos += [t for t in ler_paginas(conn, documento_id, int(m.group(1)), int(m.group(1))) if t not in diretos]
    ja = {t.numero for t in diretos}

    textuais = conn.execute(
        f"""SELECT documento_id, numero, texto, origem, ts_rank(tsv, q, 1) AS r FROM paginas_documento,
              (SELECT NULLIF(replace(plainto_tsquery('portuguese', f_normalizar(%s))::text, '&', '|'), '')::tsquery AS q) qq
            WHERE documento_id = %s AND q IS NOT NULL AND tsv @@ q ORDER BY r DESC LIMIT {TOP_CANDIDATOS}""",
        (preparar_consulta_textual(consulta), documento_id),
    ).fetchall()
    try:
        vetor = np.array(embedder.embed_consulta(consulta), dtype=np.float32)
        with conn.transaction():
            if not embedder_confere(conn, embedder, "paginas_documento", escrita=False):
                raise IdentidadeDiferente("embedder de outro modelo que o indexado")
            vetoriais = conn.execute(
                f"""SELECT documento_id, numero, texto, origem FROM paginas_documento
                    WHERE documento_id = %s AND embedding IS NOT NULL ORDER BY embedding <=> %s LIMIT {TOP_CANDIDATOS}""",
                (documento_id, vetor),
            ).fetchall()
    except Exception as e:  # noqa: BLE001
        logger.warning("embedding da consulta indisponível (%s); busca no processo só textual", e.__class__.__name__)
        vetoriais = []

    pontos: dict[int, float] = {}
    linhas: dict[int, dict] = {}
    for lista in (textuais, vetoriais):
        for pos, l in enumerate(lista, start=1):
            pontos[l["numero"]] = pontos.get(l["numero"], 0.0) + 1.0 / (RRF_K + pos)
            linhas[l["numero"]] = l
    hibridos = [_trecho(linhas[n], pontos[n]) for n in sorted(pontos, key=pontos.get, reverse=True) if n not in ja]
    return diretos + hibridos[: max(0, k - len(diretos))]
