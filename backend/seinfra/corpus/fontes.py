"""Obtenção do conteúdo bruto de cada norma, com cópia do original e sha256."""

import hashlib
import time
from dataclasses import dataclass
from pathlib import Path

import httpx

from .modelos import EntradaManifesto

USER_AGENT = "seinfra-ia/0.1"
_EXT = {"url_html": "htm", "url_pdf": "pdf", "repo_leis": "md"}
_EXT_LOCAL = {".pdf": "pdf", ".htm": "htm", ".html": "htm", ".md": "md"}


@dataclass
class Obtido:
    conteudo: bytes
    extensao: str
    fonte_url: str
    sha256: str


def novo_cliente_http() -> httpx.Client:
    return httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=60, follow_redirects=True)


def _baixar(http: httpx.Client, url: str, tentativas: int, espera_s: float) -> bytes:
    ultimo: Exception | None = None
    for n in range(tentativas):
        try:
            r = http.get(url, headers={"User-Agent": USER_AGENT})
            if r.status_code == 429 or r.status_code >= 500:
                ultimo = httpx.HTTPStatusError(f"HTTP {r.status_code}", request=r.request, response=r)
            else:
                r.raise_for_status()
                return r.content
        except httpx.TransportError as e:
            ultimo = e
        if n < tentativas - 1:
            time.sleep(espera_s * (n + 1))
    raise RuntimeError(f"Falha ao baixar {url} após {tentativas} tentativas: {ultimo}")


def obter(
    entrada: EntradaManifesto,
    raiz_corpus: Path,
    leis_repo: Path | None,
    http: httpx.Client | None,
    tentativas: int = 3,
    espera_s: float = 5.0,
) -> Obtido:
    f = entrada.fonte
    if f.tipo == "repo_leis":
        if leis_repo is None or not f.caminho:
            raise ValueError(f"{entrada.id}: fonte repo_leis exige --leis-repo e 'caminho'")
        conteudo = (leis_repo / f.caminho).read_bytes()
        ext, url = "md", f"https://github.com/ctresb/leis/blob/main/{f.caminho}"
    elif f.tipo == "arquivo_local":
        if not f.caminho:
            raise ValueError(f"{entrada.id}: fonte arquivo_local exige 'caminho'")
        caminho = raiz_corpus / "_entrada" / f.caminho
        ext = _EXT_LOCAL.get(caminho.suffix.lower())
        if ext is None:
            raise ValueError(f"{entrada.id}: formato não suportado: {caminho.suffix}")
        # url (opcional) = origem oficial de uma cópia baixada manualmente
        conteudo, url = caminho.read_bytes(), f.url or f"arquivo fornecido pelo usuário: {f.caminho}"
    else:
        if not f.url or http is None:
            raise ValueError(f"{entrada.id}: fonte {f.tipo} exige 'url'")
        conteudo, ext, url = _baixar(http, f.url, tentativas, espera_s), _EXT[f.tipo], f.url

    if ext == "pdf" and not conteudo.lstrip()[:5].startswith(b"%PDF"):
        raise ValueError(f"{entrada.id}: o conteúdo obtido de {url} não é um PDF (início: {conteudo[:40]!r})")
    destino = raiz_corpus / "_originais" / f"{entrada.id}.{ext}"
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(conteudo)
    return Obtido(conteudo, ext, url, hashlib.sha256(conteudo).hexdigest())
