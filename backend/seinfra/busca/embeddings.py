"""Embeddings para a busca semântica: Gemini em produção, falso e determinístico nos testes."""

import hashlib
import math
import re
import time
import unicodedata
from typing import Protocol

from ..config import DIMENSAO_EMBEDDING

STOPWORDS = {"de", "da", "do", "das", "dos", "a", "o", "as", "os", "e", "em", "no", "na", "para", "por", "com"}


class Embedder(Protocol):
    dim: int

    def embed_documentos(self, textos: list[str]) -> list[list[float]]: ...

    def embed_consulta(self, texto: str) -> list[float]: ...


def _normalizar(v: list[float]) -> list[float]:
    n = math.sqrt(sum(x * x for x in v))
    return [x / n for x in v] if n else v


class GeminiEmbedder:
    LOTE = 100

    def __init__(self, client, modelo: str, dim: int = DIMENSAO_EMBEDDING, tentativas: int = 5, espera_s: float = 2.0):
        self._client, self._modelo, self.dim = client, modelo, dim
        self._tentativas, self._espera_s = tentativas, espera_s

    def _chamar(self, textos: list[str], task_type: str) -> list[list[float]]:
        from google.genai import types

        config = types.EmbedContentConfig(task_type=task_type, output_dimensionality=self.dim)
        for n in range(self._tentativas):
            try:
                resp = self._client.models.embed_content(model=self._modelo, contents=textos, config=config)
                return [_normalizar(list(e.values)) for e in resp.embeddings]
            except Exception as e:  # noqa: BLE001 — erros da API Gemini trazem .code
                codigo = getattr(e, "code", None)
                temporario = codigo == 429 or (isinstance(codigo, int) and codigo >= 500)
                if not temporario or n == self._tentativas - 1:
                    raise
                time.sleep(self._espera_s * 2**n)
        raise RuntimeError("inalcançável")

    def embed_documentos(self, textos: list[str]) -> list[list[float]]:
        vetores: list[list[float]] = []
        for i in range(0, len(textos), self.LOTE):
            vetores.extend(self._chamar(textos[i : i + self.LOTE], "RETRIEVAL_DOCUMENT"))
        return vetores

    def embed_consulta(self, texto: str) -> list[float]:
        return self._chamar([texto], "RETRIEVAL_QUERY")[0]


def _palavras(texto: str) -> list[str]:
    sem_acento = "".join(c for c in unicodedata.normalize("NFD", texto.lower()) if unicodedata.category(c) != "Mn")
    return [p for p in re.findall(r"[a-z0-9]+", sem_acento) if p not in STOPWORDS]


class FakeEmbedder:
    """Bag-of-words com hash: textos com palavras em comum ficam próximos. Só para testes."""

    dim = DIMENSAO_EMBEDDING

    def _vetor(self, texto: str) -> list[float]:
        v = [0.0] * self.dim
        for p in _palavras(texto):
            v[int(hashlib.md5(p.encode()).hexdigest(), 16) % self.dim] += 1.0
        return _normalizar(v)

    def embed_documentos(self, textos: list[str]) -> list[list[float]]:
        return [self._vetor(t) for t in textos]

    def embed_consulta(self, texto: str) -> list[float]:
        return self._vetor(texto)
