"""Embeddings para a busca semântica: Gemini em produção, falso e determinístico nos testes."""

import hashlib
from pathlib import Path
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


class CotaDiariaEsgotada(Exception):
    """A cota de embeddings acabou (diária no Gemini; limite ou crédito no OmniRoute): esperar minutos não adianta."""


_RETRY_DELAY = re.compile(r"retryDelay'?\"?:\s*'?\"?(\d+(?:\.\d+)?)s")


class GeminiEmbedder:
    """Embeddings Gemini em lotes limitados por quantidade e por tamanho (cota de tokens/minuto).

    Em erro 429 espera o retryDelay informado pela API; em 5xx, backoff exponencial."""

    LOTE = 100

    def __init__(
        self,
        client,
        modelo: str,
        dim: int = DIMENSAO_EMBEDDING,
        tentativas: int = 12,
        espera_s: float = 2.0,
        max_chars: int = 40_000,  # ~10 mil tokens por lote (cota gratuita: 30 mil tokens/min)
        dormir=time.sleep,
    ):
        self._client, self._modelo, self.dim = client, modelo, dim
        self.modelo = modelo
        self._tentativas, self._espera_s, self._max_chars, self._dormir = tentativas, espera_s, max_chars, dormir

    def _chamar(self, textos: list[str], task_type: str) -> list[list[float]]:
        from google.genai import types

        config = types.EmbedContentConfig(task_type=task_type, output_dimensionality=self.dim)
        for n in range(self._tentativas):
            try:
                resp = self._client.models.embed_content(model=self._modelo, contents=textos, config=config)
                return [_normalizar(list(e.values)) for e in resp.embeddings]
            except Exception as e:  # noqa: BLE001 — erros da API Gemini trazem .code
                codigo = getattr(e, "code", None)
                if codigo == 429 and "PerDay" in str(e):
                    raise CotaDiariaEsgotada(str(e)[:300]) from e
                temporario = codigo == 429 or (isinstance(codigo, int) and codigo >= 500)
                if not temporario or n == self._tentativas - 1:
                    raise
                m = _RETRY_DELAY.search(str(e))
                # cotas por minuto zeram em até 60 s; retryDelay enorme (cota diária) não pode travar o processo
                espera = min(65.0, float(m.group(1)) + 1) if m else min(60.0, self._espera_s * 2**n)
                self._dormir(espera)
        raise RuntimeError("inalcançável")

    def _lotes(self, textos: list[str]):
        lote: list[str] = []
        tamanho = 0
        for t in textos:
            if lote and (len(lote) >= self.LOTE or tamanho + len(t) > self._max_chars):
                yield lote
                lote, tamanho = [], 0
            lote.append(t)
            tamanho += len(t)
        if lote:
            yield lote

    def embed_documentos(self, textos: list[str]) -> list[list[float]]:
        vetores: list[list[float]] = []
        for lote in self._lotes(textos):
            vetores.extend(self._chamar(lote, "RETRIEVAL_DOCUMENT"))
        return vetores

    def embed_consulta(self, texto: str) -> list[float]:
        return self._chamar([texto], "RETRIEVAL_QUERY")[0]


class DimensaoInesperada(ValueError):
    def __init__(self, modelo: str, n: int, dim: int):
        super().__init__(f"O modelo de embeddings {modelo} devolveu {n} dimensões; SEINFRA_EMBED_DIM={dim}.")


class OmniRouteEmbedder:
    """Embeddings por /v1/embeddings (formato OpenAI), em lotes. A dimensão é conferida; só com
    pedir_dimensao o app envia `dimensions`. 429 e 5xx/tempo esgotado repetem com espera crescente."""

    def __init__(self, client, modelo: str, dim: int, prefixo_consulta: str = "", prefixo_documento: str = "",
                 pedir_dimensao: bool = False, lote: int = 64, tentativas: int = 6, dormir=time.sleep):
        self._client, self.modelo, self.dim = client, modelo, dim
        self._prefixo_consulta, self._prefixo_documento = prefixo_consulta, prefixo_documento
        self._pedir_dimensao, self._lote, self._tentativas, self._dormir = pedir_dimensao, lote, tentativas, dormir

    def _chamar(self, textos: list[str]) -> list[list[float]]:
        import openai

        args = {"model": self.modelo, "input": textos, "encoding_format": "float"}
        if self._pedir_dimensao:
            args["dimensions"] = self.dim
        for n in range(self._tentativas):
            try:
                resp = self._client.embeddings.create(**args)
                break
            except openai.APIStatusError as e:
                if e.status_code == 402:
                    raise CotaDiariaEsgotada("Crédito de embeddings esgotado.") from e
                if e.status_code != 429 and e.status_code < 500:
                    raise
                if n == self._tentativas - 1:
                    if e.status_code == 429:
                        raise CotaDiariaEsgotada("Limite de embeddings atingido.") from e
                    raise
            except (openai.APITimeoutError, openai.APIConnectionError):
                if n == self._tentativas - 1:
                    raise
            self._dormir(min(60.0, 2.0 * 2**n))
        itens = sorted(resp.data, key=lambda d: d.index)
        if len(itens) != len(textos):
            raise RuntimeError(f"O modelo de embeddings {self.modelo} devolveu {len(itens)} vetores para {len(textos)} textos.")
        vetores = []
        for d in itens:
            if len(d.embedding) != self.dim:
                raise DimensaoInesperada(self.modelo, len(d.embedding), self.dim)
            vetores.append(_normalizar(list(d.embedding)))
        return vetores

    def embed_documentos(self, textos: list[str]) -> list[list[float]]:
        vetores: list[list[float]] = []
        for i in range(0, len(textos), self._lote):
            vetores.extend(self._chamar([self._prefixo_documento + t for t in textos[i : i + self._lote]]))
        return vetores

    def embed_consulta(self, texto: str) -> list[float]:
        return self._chamar([self._prefixo_consulta + texto])[0]


def _palavras(texto: str) -> list[str]:
    sem_acento = "".join(c for c in unicodedata.normalize("NFD", texto.lower()) if unicodedata.category(c) != "Mn")
    return [p for p in re.findall(r"[a-z0-9]+", sem_acento) if p not in STOPWORDS]


class FakeEmbedder:
    """Bag-of-words com hash: textos com palavras em comum ficam próximos. Só para testes."""

    def __init__(self, dim: int = DIMENSAO_EMBEDDING):
        self.dim = dim

    def _vetor(self, texto: str) -> list[float]:
        v = [0.0] * self.dim
        for p in _palavras(texto):
            v[int(hashlib.md5(p.encode()).hexdigest(), 16) % self.dim] += 1.0
        return _normalizar(v)

    def embed_documentos(self, textos: list[str]) -> list[list[float]]:
        return [self._vetor(t) for t in textos]

    def embed_consulta(self, texto: str) -> list[float]:
        return self._vetor(texto)


class CacheEmbedder:
    """Guarda em disco o embedding de cada texto (sha256 → float16), salvando lote a lote.

    Permite indexar o acervo em várias rodadas (cota diária) sem repetir chamadas:
    o que já foi calculado vem do disco; só o que falta vai para o embedder interno."""

    def __init__(self, interno: Embedder, pasta: Path, lote: int = 50):
        self._interno, self._pasta, self._lote = interno, Path(pasta), lote
        self.dim = interno.dim
        self.chave = getattr(interno, "chave", None)

    def _arquivo(self, texto: str) -> Path:
        h = hashlib.sha256(texto.encode("utf-8")).hexdigest()
        return self._pasta / h[:2] / f"{h}.f16"

    def _ler(self, texto: str) -> list[float] | None:
        import numpy as np

        arq = self._arquivo(texto)
        if not arq.exists():
            return None
        return np.frombuffer(arq.read_bytes(), dtype=np.float16).astype(np.float32).tolist()

    def _gravar(self, texto: str, vetor: list[float]) -> None:
        import numpy as np

        arq = self._arquivo(texto)
        arq.parent.mkdir(parents=True, exist_ok=True)
        arq.write_bytes(np.asarray(vetor, dtype=np.float16).tobytes())

    def pendentes(self, textos: list[str]) -> list[str]:
        vistos: set[str] = set()
        faltam = []
        for t in textos:
            if t not in vistos and not self._arquivo(t).exists():
                faltam.append(t)
            vistos.add(t)
        return faltam

    def embed_documentos(self, textos: list[str]) -> list[list[float]]:
        faltam = self.pendentes(textos)
        for i in range(0, len(faltam), self._lote):
            lote = faltam[i : i + self._lote]
            for t, v in zip(lote, self._interno.embed_documentos(lote)):
                self._gravar(t, v)  # grava a cada lote: nada se perde se a cota acabar no meio
        return [self._ler(t) for t in textos]

    def embed_consulta(self, texto: str) -> list[float]:
        return self._interno.embed_consulta(texto)
