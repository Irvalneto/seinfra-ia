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
