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
