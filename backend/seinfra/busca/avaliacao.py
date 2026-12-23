"""Avaliação da busca por perguntas-gabarito: recall@k."""

import psycopg

from .embeddings import Embedder
from .hibrida import buscar


def _acertou(resultados, esperados: list[dict]) -> bool:
    return any(
        r.norma_id == e["norma"] and (e.get("artigo") is None or r.artigo == str(e["artigo"]))
        for r in resultados
        for e in esperados
    )


def avaliar(conn: psycopg.Connection, embedder: Embedder, perguntas: list[dict], k: int) -> tuple[float, list[str]]:
    if not perguntas:
        return 0.0, []
    falhas = [p["pergunta"] for p in perguntas if not _acertou(buscar(conn, embedder, p["pergunta"], k=k), p["esperado"])]
    return (len(perguntas) - len(falhas)) / len(perguntas), falhas
