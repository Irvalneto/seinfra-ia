from seinfra.busca.embeddings import GeminiEmbedder, OmniRouteEmbedder
from seinfra.busca.identidade import IDENTIDADE_LEGADA, criar_embedder, identidade_embeddings
from seinfra.config import Settings


def cfg(**kw):
    return Settings(_env_file=None, **kw)


def omni(**kw):
    base = dict(SEINFRA_EMBEDDINGS="omniroute", SEINFRA_OMNIROUTE_BASE_URL="http://o:1/v1",
                SEINFRA_OMNIROUTE_EMBED_MODEL="BGE/M3:v1", SEINFRA_EMBED_DIM=1024)
    return cfg(**{**base, **kw})


def test_identidade_do_gemini_mantem_a_pasta_do_cache():
    i = identidade_embeddings(cfg())
    assert i.pasta_cache == "gemini-embedding-001" and i.chave == "gemini:gemini-embedding-001:768"
    assert (IDENTIDADE_LEGADA.modelo, IDENTIDADE_LEGADA.dim) == ("gemini-embedding-001", 768)
    assert IDENTIDADE_LEGADA.chave == i.chave


def test_gemini_com_outra_dimensao_muda_a_pasta():
    i = identidade_embeddings(cfg(SEINFRA_EMBED_DIM=1536))
    assert i.pasta_cache == "gemini-embedding-001-1536" and i.chave.endswith(":1536")


def test_prefixos_mudam_a_chave_e_a_pasta():
    a, b = identidade_embeddings(omni()), identidade_embeddings(omni(SEINFRA_EMBED_PREFIXO_CONSULTA="query: "))
    c = identidade_embeddings(omni(SEINFRA_OMNIROUTE_EMBED_PEDIR_DIMENSAO="true"))
    assert len({a.chave, b.chave, c.chave}) == 3 and len({a.pasta_cache, b.pasta_cache, c.pasta_cache}) == 3
    assert a.chave.startswith("omniroute:BGE/M3:v1:1024:") and a.dim == 1024
    assert a.pasta_cache.startswith("bge-m3-v1-1024-")


def test_identidade_falsa(monkeypatch):
    monkeypatch.setenv("SEINFRA_FAKE_EMBEDDER", "1")
    i = identidade_embeddings(cfg())
    assert i.chave == "fake:768" and i.pasta_cache == "fake-768"


def test_criar_embedder_omniroute():
    s = omni(SEINFRA_EMBED_PREFIXO_DOCUMENTO="passage: ", SEINFRA_OMNIROUTE_EMBED_PEDIR_DIMENSAO="true")
    e = criar_embedder(s, cliente_omniroute=object())
    assert isinstance(e, OmniRouteEmbedder) and (e.modelo, e.dim) == ("BGE/M3:v1", 1024)
    assert e._prefixo_documento == "passage: " and e._pedir_dimensao is True


def test_criar_embedder_gemini():
    e = criar_embedder(cfg(), cliente_gemini=object())
    assert isinstance(e, GeminiEmbedder) and e.dim == 768 and e.modelo == "gemini-embedding-001"


# --- identidade no banco (Postgres de teste) ---
import pytest  # noqa: E402

from seinfra.busca.embeddings import FakeEmbedder  # noqa: E402
from seinfra.busca.identidade import (  # noqa: E402
    IdentidadeDiferente,
    IdentidadeEmbeddings,
    ajustar_dimensao,
    conferir_identidade,
    dimensao_das_colunas,
    identidade_gravada,
    recriar_indice,
)


def ident(modelo="jina", dim=1024):
    return IdentidadeEmbeddings(modelo, dim, f"omniroute:{modelo}:{dim}:x", f"{modelo}-{dim}")


def _tem_hnsw(conn):
    return conn.execute("select count(*) n from pg_indexes where indexname='dispositivos_emb'").fetchone()["n"] == 1


def test_banco_novo_adota_a_configuracao(db):
    conferir_identidade(db, ident(dim=1024))
    assert dimensao_das_colunas(db) == 1024 and identidade_gravada(db).dim == 1024


def test_banco_antigo_com_vetores_e_tratado_como_gemini_768(db_mini):
    db_mini.execute("TRUNCATE identidade_busca")
    db_mini.commit()
    with pytest.raises(IdentidadeDiferente, match=r"gemini-embedding-001 \(768\).*Rode `seinfra-corpus reindexar`"):
        conferir_identidade(db_mini, ident(modelo="jina", dim=1024))
    assert identidade_gravada(db_mini).modelo == "gemini-embedding-001"


def test_mesma_identidade_passa(db):
    conferir_identidade(db, ident())
    conferir_identidade(db, ident())
    assert dimensao_das_colunas(db) == 1024


def test_outra_identidade_recusa(db):
    conferir_identidade(db, ident())
    with pytest.raises(IdentidadeDiferente, match=r"jina \(1024\).*bge \(1024\)"):
        conferir_identidade(db, ident(modelo="bge"))


def test_ate_2000_com_indice_hnsw(db):
    conferir_identidade(db, ident(dim=2000))
    assert _tem_hnsw(db)


def test_acima_de_2000_sem_indice_e_a_busca_funciona(db, tmp_path):
    from seinfra.busca.hibrida import buscar
    from seinfra.busca.indexador import indexar_norma
    from tests.conftest import escrever_md

    conferir_identidade(db, ident(dim=2048))
    assert not _tem_hnsw(db)
    e = FakeEmbedder(2048)
    indexar_norma(db, e, escrever_md(tmp_path, "Art. 1º Primeiro artigo sobre medição de obra."))
    assert buscar(db, e, "medição de obra")[0].artigo == "1"


def test_aplicar_schema_com_coluna_de_2048_nao_falha(db):
    from seinfra.db.conn import aplicar_schema

    conferir_identidade(db, ident(dim=2048))
    aplicar_schema(db)
    aplicar_schema(db)
    assert dimensao_das_colunas(db) == 2048 and not _tem_hnsw(db)


def test_recriar_indice_volta_hnsw(db):
    ajustar_dimensao(db, 1024)
    recriar_indice(db, 1024)
    assert _tem_hnsw(db)


# --- revisão final ---
def test_criar_embedder_guarda_a_chave_da_configuracao():
    assert criar_embedder(omni(), cliente_omniroute=object()).chave == identidade_embeddings(omni()).chave
    assert criar_embedder(cfg(), cliente_gemini=object()).chave == "gemini:gemini-embedding-001:768"


def test_identidade_sem_modelo_nunca_e_gravada(db):
    with pytest.raises(ValueError):
        conferir_identidade(db, IdentidadeEmbeddings("", 1024, "omniroute::1024:x", "-1024-x"))
    db.rollback()
    assert identidade_gravada(db) is None


def test_primeira_subida_espera_a_outra_terminar(db):
    """Duas primeiras subidas num banco vazio não adotam, cada uma, uma identidade diferente."""
    import os

    import psycopg

    from seinfra.busca.identidade import TRAVA_IDENTIDADE

    with psycopg.connect(os.environ["SEINFRA_TEST_DATABASE_URL"]) as outra:
        outra.execute("SELECT pg_advisory_xact_lock(%s)", (TRAVA_IDENTIDADE,))  # a outra subida no meio da conferência
        db.execute("SET lock_timeout = '200ms'")
        db.commit()
        with pytest.raises(psycopg.errors.LockNotAvailable):
            conferir_identidade(db, ident())
        db.rollback()
        outra.rollback()
    db.execute("SET lock_timeout = 0")
    db.commit()
    assert identidade_gravada(db) is None
    conferir_identidade(db, ident())
    assert identidade_gravada(db).chave == ident().chave
