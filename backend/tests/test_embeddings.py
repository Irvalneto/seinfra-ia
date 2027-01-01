import math
from types import SimpleNamespace

import pytest

from seinfra.busca.embeddings import FakeEmbedder, GeminiEmbedder


def cos(a, b):
    return sum(x * y for x, y in zip(a, b)) / (math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b)))


def test_fake_embedder_similaridade():
    e = FakeEmbedder()
    a, b = e.embed_documentos(["medição de obra", "medicao da obra"])
    c = e.embed_consulta("folha de pagamento")
    assert cos(a, b) > 0.8 and cos(a, c) < 0.3 and len(a) == 768


class ClienteFalso:
    def __init__(self, falhas: int = 0):
        self.chamadas, self.falhas = [], falhas
        self.models = self

    def embed_content(self, model, contents, config):
        if self.falhas:
            self.falhas -= 1
            raise ErroApi(429)
        self.chamadas.append(SimpleNamespace(model=model, contents=contents, config=config))
        return SimpleNamespace(embeddings=[SimpleNamespace(values=[3.0, 4.0] + [0.0] * 766) for _ in contents])


class ErroApi(Exception):
    def __init__(self, code):
        super().__init__(f"HTTP {code}")
        self.code = code


def test_gemini_embedder_lotes_e_task_type():
    cliente = ClienteFalso()
    g = GeminiEmbedder(cliente, "gemini-embedding-001", 768)
    vs = g.embed_documentos([f"t{i}" for i in range(250)])
    assert [len(ch.contents) for ch in cliente.chamadas] == [100, 100, 50]
    assert cliente.chamadas[0].config.task_type == "RETRIEVAL_DOCUMENT"
    assert cliente.chamadas[0].config.output_dimensionality == 768
    assert vs[0][:2] == pytest.approx([0.6, 0.8])  # normalizado L2


def test_gemini_embedder_consulta_e_repeticao():
    cliente = ClienteFalso(falhas=2)
    g = GeminiEmbedder(cliente, "gemini-embedding-001", 768, espera_s=0)
    v = g.embed_consulta("aditivo")
    assert len(v) == 768 and cliente.chamadas[0].config.task_type == "RETRIEVAL_QUERY"


def test_gemini_embedder_lotes_respeitam_tamanho_do_texto():
    cliente = ClienteFalso()
    g = GeminiEmbedder(cliente, "gemini-embedding-001", 768, max_chars=1000)
    g.embed_documentos(["x" * 400] * 5)
    assert [len(ch.contents) for ch in cliente.chamadas] == [2, 2, 1]


class ErroCota(Exception):
    code = 429

    def __str__(self):
        return "429 RESOURCE_EXHAUSTED {'retryDelay': '17s', 'quotaValue': '30000'}"


def test_gemini_embedder_espera_o_retry_delay_informado():
    esperas = []

    class Cliente(ClienteFalso):
        def embed_content(self, model, contents, config):
            if not self.chamadas and not esperas:
                raise ErroCota()
            return super().embed_content(model, contents, config)

    g = GeminiEmbedder(Cliente(), "gemini-embedding-001", 768, dormir=esperas.append)
    g.embed_documentos(["a"])
    assert esperas == [18]  # retryDelay + 1 s de folga


def test_gemini_embedder_limita_espera_a_um_minuto():
    esperas = []

    class ErroCotaDiaria(Exception):
        code = 429

        def __str__(self):
            return "429 RESOURCE_EXHAUSTED {'retryDelay': '57793s'}"

    class Cliente(ClienteFalso):
        def embed_content(self, model, contents, config):
            if not esperas:
                raise ErroCotaDiaria()
            return super().embed_content(model, contents, config)

    GeminiEmbedder(Cliente(), "gemini-embedding-001", 768, dormir=esperas.append).embed_documentos(["a"])
    assert esperas == [65]


def test_cota_diaria_esgotada_falha_na_hora():
    from seinfra.busca.embeddings import CotaDiariaEsgotada

    esperas = []

    class ErroDiario(Exception):
        code = 429

        def __str__(self):
            return ("429 RESOURCE_EXHAUSTED {'quotaId': 'EmbedContentRequestsPerDayPerProjectPerModel-FreeTier', "
                    "'retryDelay': '56103s'}")

    class Cliente(ClienteFalso):
        def embed_content(self, model, contents, config):
            raise ErroDiario()

    with pytest.raises(CotaDiariaEsgotada):
        GeminiEmbedder(Cliente(), "gemini-embedding-001", 768, dormir=esperas.append).embed_documentos(["a"])
    assert esperas == []


def test_cache_em_disco_evita_chamadas_repetidas(tmp_path):
    from seinfra.busca.embeddings import CacheEmbedder

    interno = FakeEmbedder()
    chamadas = []
    original = interno.embed_documentos
    interno.embed_documentos = lambda textos: (chamadas.append(list(textos)), original(textos))[1]
    c = CacheEmbedder(interno, tmp_path / "cache")
    v1 = c.embed_documentos(["art. 1", "art. 2"])
    v2 = CacheEmbedder(interno, tmp_path / "cache").embed_documentos(["art. 2", "art. 3", "art. 1"])
    assert chamadas == [["art. 1", "art. 2"], ["art. 3"]]
    assert v2[0] == pytest.approx(v1[1], abs=1e-3) and v2[2] == pytest.approx(v1[0], abs=1e-3)


def test_cache_guarda_lotes_ja_obtidos_quando_a_cota_acaba(tmp_path):
    from seinfra.busca.embeddings import CacheEmbedder, CotaDiariaEsgotada

    class MeioCaminho(FakeEmbedder):
        LOTE = 2
        n = 0

        def embed_documentos(self, textos):
            self.n += 1
            if self.n > 1:
                raise CotaDiariaEsgotada("acabou")
            return super().embed_documentos(textos)

    c = CacheEmbedder(MeioCaminho(), tmp_path / "cache", lote=2)
    with pytest.raises(CotaDiariaEsgotada):
        c.embed_documentos(["a", "b", "c", "d"])
    assert c.pendentes(["a", "b", "c", "d"]) == ["c", "d"]


# ---- OmniRouteEmbedder ----
import httpx
import openai

from seinfra.busca.embeddings import CotaDiariaEsgotada, DimensaoInesperada, OmniRouteEmbedder


def _erro_status(codigo: int):
    req = httpx.Request("POST", "http://x/v1/embeddings")
    return openai.APIStatusError("falha", response=httpx.Response(codigo, request=req), body=None)


class ClienteOmni:
    def __init__(self, vetor=None, falhas=(), embaralhar=False, quantidade=None):
        self.chamadas, self.falhas, self.embaralhar, self.quantidade = [], list(falhas), embaralhar, quantidade
        self.vetor = vetor or [3.0, 4.0]
        self.embeddings = self

    def create(self, **kw):
        if self.falhas:
            raise self.falhas.pop(0)
        self.chamadas.append(kw)
        n = len(kw["input"]) if self.quantidade is None else self.quantidade
        itens = [SimpleNamespace(index=i, embedding=[self.vetor[0] + i, self.vetor[1]] + [0.0] * (len(self.vetor) - 2))
                 for i in range(n)]
        if self.embaralhar:
            itens.reverse()
        return SimpleNamespace(data=itens)


def _omni(cliente, dim=2, **kw):
    return OmniRouteEmbedder(cliente, "modelo-x", dim, dormir=lambda s: None, **kw)


def test_omniroute_embedder_pede_o_modelo_e_aplica_prefixos():
    c = ClienteOmni()
    e = _omni(c, prefixo_consulta="query: ", prefixo_documento="passage: ")
    e.embed_consulta("art. 125")
    assert c.chamadas[-1]["input"] == ["query: art. 125"] and "dimensions" not in c.chamadas[-1]
    assert c.chamadas[-1]["model"] == "modelo-x" and c.chamadas[-1]["encoding_format"] == "float"
    e.embed_documentos(["a", "b"])
    assert c.chamadas[-1]["input"] == ["passage: a", "passage: b"]
    assert e.modelo == "modelo-x" and e.dim == 2


def test_pedir_dimensao_envia_dimensions():
    c = ClienteOmni()
    _omni(c, pedir_dimensao=True).embed_consulta("x")
    assert c.chamadas[-1]["dimensions"] == 2


def test_itens_fora_de_ordem_sao_ordenados_por_index():
    c = ClienteOmni(embaralhar=True)
    v = _omni(c).embed_documentos(["a", "b", "c"])
    assert v == [pytest.approx([(3 + i) / math.hypot(3 + i, 4), 4 / math.hypot(3 + i, 4)]) for i in range(3)]


def test_quantidade_errada_e_erro():
    with pytest.raises(RuntimeError):
        _omni(ClienteOmni(quantidade=1)).embed_documentos(["a", "b"])


def test_dimensao_diferente_e_erro_claro():
    c = ClienteOmni(vetor=[1.0] * 1024)
    with pytest.raises(DimensaoInesperada, match="devolveu 1024 dimensões; SEINFRA_EMBED_DIM=768"):
        _omni(c, dim=768).embed_consulta("x")


def test_lotes_de_64():
    c = ClienteOmni()
    v = _omni(c).embed_documentos([str(i) for i in range(130)])
    assert [len(x["input"]) for x in c.chamadas] == [64, 64, 2] and len(v) == 130


def test_429_repete_e_depois_vira_cota():
    c = ClienteOmni(falhas=[_erro_status(429)])
    assert _omni(c).embed_consulta("x")
    esperas = []
    c = ClienteOmni(falhas=[_erro_status(429)] * 10)
    e = OmniRouteEmbedder(c, "m", 2, tentativas=3, dormir=esperas.append)
    with pytest.raises(CotaDiariaEsgotada):
        e.embed_consulta("x")
    assert len(esperas) == 2 and esperas[1] > esperas[0] and max(esperas) <= 60


def test_5xx_e_timeout_repetem_e_depois_propagam():
    c = ClienteOmni(falhas=[_erro_status(503), openai.APITimeoutError(request=httpx.Request("POST", "http://x"))])
    assert _omni(c).embed_consulta("x")
    c = ClienteOmni(falhas=[_erro_status(500)] * 10)
    with pytest.raises(openai.APIStatusError):
        OmniRouteEmbedder(c, "m", 2, tentativas=2, dormir=lambda s: None).embed_consulta("x")


def test_402_vira_cota_na_hora():
    c = ClienteOmni(falhas=[_erro_status(402)])
    with pytest.raises(CotaDiariaEsgotada):
        _omni(c).embed_consulta("x")
    assert not c.falhas


def test_outro_4xx_erro_na_hora():
    c = ClienteOmni(falhas=[_erro_status(400), _erro_status(400)])
    with pytest.raises(openai.APIStatusError):
        _omni(c).embed_consulta("x")
    assert len(c.falhas) == 1


def test_vetores_normalizados():
    v = _omni(ClienteOmni()).embed_consulta("x")
    assert math.isclose(math.hypot(*v), 1.0)


def test_fake_embedder_com_outra_dimensao():
    assert len(FakeEmbedder(32).embed_consulta("medição")) == 32
