"""Identidade dos embeddings: modelo, dimensão e o que mais muda o vetor. Vetores de identidades
diferentes nunca se misturam (banco e cache em disco)."""

import hashlib
import json
import os
import re
from dataclasses import dataclass

import psycopg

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
    """O embedder leva a `chave` da identidade configurada: a busca e a gravação conferem com a do banco."""
    if settings.embeddings == "omniroute":
        from ..agente.openai_compat import criar_cliente_openai
        from .embeddings import OmniRouteEmbedder

        cliente = cliente_omniroute or criar_cliente_openai(
            settings.omniroute_base_url, settings.omniroute_api_key, settings.llm_timeout_s)
        emb = OmniRouteEmbedder(cliente, settings.omniroute_embed_model, settings.embed_dim,
                                settings.embed_prefixo_consulta, settings.embed_prefixo_documento,
                                settings.omniroute_embed_pedir_dimensao)
    else:
        from ..agente.llm import criar_cliente_gemini
        from .embeddings import GeminiEmbedder

        emb = GeminiEmbedder(cliente_gemini or criar_cliente_gemini(settings), settings.embed_model, settings.embed_dim)
    emb.chave = identidade_embeddings(settings).chave
    return emb


def embedder_confere(conn: psycopg.Connection, embedder, tabela: str, escrita: bool) -> bool:
    """Os vetores de `embedder` são do modelo indexado? Chamar dentro da transação que lê ou grava os vetores: o
    bloqueio da tabela segura a troca da reindexação até o fim dela, e a identidade lida vale para o que vem
    depois. Depois de uma troca para outro modelo, a aplicação antiga (ainda não reiniciada) não mistura vetores,
    mesmo com a dimensão igual. Embedder sem `chave` (testes) não é conferido."""
    chave = getattr(embedder, "chave", None)
    if chave is None:
        return True
    conn.execute(f"LOCK TABLE {tabela} IN {'ROW EXCLUSIVE' if escrita else 'ACCESS SHARE'} MODE")
    r = conn.execute("SELECT chave FROM identidade_busca").fetchone()
    return r is not None and r["chave"] == chave


LIMITE_HNSW = 2000
TRAVA_IDENTIDADE = 7_150_001  # pg_advisory_xact_lock: uma conferência de identidade por vez


class IdentidadeDiferente(RuntimeError):
    pass


def identidade_gravada(conn: psycopg.Connection) -> IdentidadeEmbeddings | None:
    r = conn.execute("SELECT chave, modelo, dim FROM identidade_busca").fetchone()
    if r is None:
        return None
    # a pasta do cache não é guardada no banco; só a chave e o modelo importam na comparação
    return IdentidadeEmbeddings(r["modelo"], r["dim"], r["chave"], "")


def gravar_identidade(conn: psycopg.Connection, ident: IdentidadeEmbeddings) -> None:
    if not ident.modelo.strip():  # configuração incompleta nunca vira identidade do banco
        raise ValueError("modelo de embeddings não definido")
    conn.execute(
        """INSERT INTO identidade_busca (id, chave, modelo, dim) VALUES (true, %s, %s, %s)
           ON CONFLICT (id) DO UPDATE SET chave = EXCLUDED.chave, modelo = EXCLUDED.modelo,
                                          dim = EXCLUDED.dim, gravado_em = now()""",
        (ident.chave, ident.modelo, ident.dim))


def dimensao_das_colunas(conn: psycopg.Connection) -> int:
    return conn.execute(
        "SELECT atttypmod AS d FROM pg_attribute WHERE attrelid = 'dispositivos'::regclass AND attname = 'embedding'"
    ).fetchone()["d"]


def recriar_indice(conn: psycopg.Connection, dim: int) -> None:
    conn.execute("DROP INDEX IF EXISTS dispositivos_emb")
    if dim <= LIMITE_HNSW:
        conn.execute("CREATE INDEX dispositivos_emb ON dispositivos USING hnsw (embedding vector_cosine_ops)")


def ajustar_dimensao(conn: psycopg.Connection, dim: int) -> None:
    """Muda a dimensão das colunas de vetor; só vale com as colunas sem vetor (o ALTER falha se houver)."""
    if not isinstance(dim, int) or dim <= 0:
        raise ValueError("dimensão inválida")
    conn.execute("DROP INDEX IF EXISTS dispositivos_emb")
    for tabela in ("dispositivos", "paginas_documento"):
        conn.execute(f"ALTER TABLE {tabela} ALTER COLUMN embedding TYPE vector({dim}) USING embedding::vector({dim})")


def _ha_vetores(conn: psycopg.Connection) -> bool:
    return bool(conn.execute(
        """SELECT EXISTS (SELECT 1 FROM dispositivos WHERE embedding IS NOT NULL)
                OR EXISTS (SELECT 1 FROM paginas_documento WHERE embedding IS NOT NULL) AS h""").fetchone()["h"])


def _mensagem(gravada: IdentidadeEmbeddings, pedida: IdentidadeEmbeddings) -> str:
    return (f"Os embeddings indexados são de {gravada.modelo} ({gravada.dim}); a configuração pede "
            f"{pedida.modelo} ({pedida.dim}). Rode `seinfra-corpus reindexar`.")


def conferir_identidade(conn: psycopg.Connection, ident: IdentidadeEmbeddings) -> None:
    """Idempotente. Banco novo adota a configuração; banco antigo com vetores vale como Gemini 768."""
    # duas primeiras subidas num banco vazio não adotam, cada uma, uma identidade
    conn.execute("SELECT pg_advisory_xact_lock(%s)", (TRAVA_IDENTIDADE,))
    gravada = identidade_gravada(conn)
    if gravada is None:
        if _ha_vetores(conn):
            gravada = IDENTIDADE_LEGADA
            gravar_identidade(conn, gravada)
        else:
            if dimensao_das_colunas(conn) != ident.dim:
                ajustar_dimensao(conn, ident.dim)
            recriar_indice(conn, ident.dim)
            gravar_identidade(conn, ident)
            conn.commit()
            return
    conn.commit()
    if gravada.chave != ident.chave:
        raise IdentidadeDiferente(_mensagem(gravada, ident))
