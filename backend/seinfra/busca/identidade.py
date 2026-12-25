"""Identidade dos embeddings: modelo, dimensão e o que mais muda o vetor. Vetores de identidades
diferentes nunca se misturam (banco e cache em disco)."""

import hashlib
import json
import os
import re
from dataclasses import dataclass

from ..config import Settings


@dataclass(frozen=True)
class IdentidadeEmbeddings:
    modelo: str
    dim: int
    chave: str
    pasta_cache: str


IDENTIDADE_LEGADA = IdentidadeEmbeddings("gemini-embedding-001", 768, "gemini:gemini-embedding-001:768",
                                         "gemini-embedding-001")


def _slug(modelo: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", modelo.lower()).strip("-")


def identidade_embeddings(settings: Settings) -> IdentidadeEmbeddings:
    dim = settings.embed_dim
    if os.environ.get("SEINFRA_FAKE_EMBEDDER") == "1":  # só a CLI, em testes
        return IdentidadeEmbeddings("fake", dim, f"fake:{dim}", f"fake-{dim}")
    if settings.embeddings == "omniroute":
        modelo = settings.omniroute_embed_model or ""
        h = hashlib.sha256(json.dumps([settings.embed_prefixo_consulta, settings.embed_prefixo_documento,
                                       settings.omniroute_embed_pedir_dimensao]).encode()).hexdigest()[:12]
        return IdentidadeEmbeddings(modelo, dim, f"omniroute:{modelo}:{dim}:{h}", f"{_slug(modelo)}-{dim}-{h}")
    modelo = settings.embed_model
    return IdentidadeEmbeddings(modelo, dim, f"gemini:{modelo}:{dim}", modelo if dim == 768 else f"{modelo}-{dim}")


def criar_embedder(settings: Settings, cliente_gemini=None, cliente_omniroute=None):
    if settings.embeddings == "omniroute":
        from ..agente.openai_compat import criar_cliente_openai
        from .embeddings import OmniRouteEmbedder

        cliente = cliente_omniroute or criar_cliente_openai(
            settings.omniroute_base_url, settings.omniroute_api_key, settings.llm_timeout_s)
        return OmniRouteEmbedder(cliente, settings.omniroute_embed_model, settings.embed_dim,
                                 settings.embed_prefixo_consulta, settings.embed_prefixo_documento,
                                 settings.omniroute_embed_pedir_dimensao)
    from ..agente.llm import criar_cliente_gemini
    from .embeddings import GeminiEmbedder

    return GeminiEmbedder(cliente_gemini or criar_cliente_gemini(settings), settings.embed_model, settings.embed_dim)
