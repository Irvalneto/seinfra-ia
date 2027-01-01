"""Validação de arquivos enviados e extração do texto página a página (PDF) ou por trechos (DOCX)."""

import io
import logging
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Literal

import pymupdf as fitz

from ..ocr import CotaOcrEsgotada, Ocr

MIN_CHARS = 50
MAX_CHARS_SOBRE_IMAGEM = 300
FRACAO_IMAGEM = 0.5
TAMANHO_TRECHO = 3000
DPI_OCR = 200
MAX_LADO_OCR = 3000  # px: pranchas A0/A1 escaneadas não estouram o limite da requisição
FRACAO_TEXTO_CARIMBO = 0.15  # texto digital ocupando pouco da página escaneada = carimbo/assinatura

logger = logging.getLogger(__name__)


class ArquivoInvalido(ValueError):
    pass


@dataclass
class Pagina:
    numero: int
    texto: str
    origem: str  # texto | ocr_gemini | ocr_claude | ocr_omniroute | ocr_tesseract | pendente_ocr | vazia


def _eh_docx(conteudo: bytes) -> bool:
    if not conteudo.startswith(b"PK"):
        return False
    try:
        with zipfile.ZipFile(io.BytesIO(conteudo)) as z:
            return "word/document.xml" in z.namelist()
    except zipfile.BadZipFile:
        return False


def _paragrafos_docx(conteudo: bytes) -> list[str]:
    from docx import Document

    doc = Document(io.BytesIO(conteudo))
    paragrafos = [p.text for p in doc.paragraphs if p.text.strip()]
    for tabela in doc.tables:
        for linha in tabela.rows:
            paragrafos.append(" | ".join(c.text.strip() for c in linha.cells))
    return paragrafos


def _trechos(paragrafos: list[str]) -> list[str]:
    trechos, atual = [], ""
    for p in paragrafos:
        while len(p) > TAMANHO_TRECHO:  # parágrafo gigante: corta no limite
            if atual:
                trechos.append(atual)
                atual = ""
            trechos.append(p[:TAMANHO_TRECHO])
            p = p[TAMANHO_TRECHO:]
        candidato = f"{atual}\n{p}" if atual else p
        if len(candidato) > TAMANHO_TRECHO:
            trechos.append(atual)
            atual = p
        else:
            atual = candidato
    if atual:
        trechos.append(atual)
    return trechos


def validar_arquivo(conteudo: bytes, nome: str, max_bytes: int, max_paginas: int) -> tuple[Literal["pdf", "docx"], int]:
    if not conteudo:
        raise ArquivoInvalido("O arquivo está vazio.")
    if len(conteudo) > max_bytes:
        raise ArquivoInvalido(f"O arquivo tem {len(conteudo) / 2**20:.1f} MB; o limite é {max_bytes / 2**20:.0f} MB.")
    if conteudo.lstrip()[:5].startswith(b"%PDF"):
        try:
            doc = fitz.open(stream=conteudo, filetype="pdf")
        except Exception as e:  # noqa: BLE001
            raise ArquivoInvalido("Não foi possível abrir o PDF: arquivo corrompido.") from e
        if doc.needs_pass:
            raise ArquivoInvalido("O PDF está protegido por senha. Envie uma versão sem senha.")
        tipo, total = "pdf", doc.page_count
    elif _eh_docx(conteudo):
        try:
            tipo, total = "docx", len(_trechos(_paragrafos_docx(conteudo)))
        except Exception as e:  # noqa: BLE001
            raise ArquivoInvalido("Não foi possível abrir o DOCX: arquivo corrompido.") from e
    else:
        raise ArquivoInvalido("Formato não suportado. Envie um PDF ou DOCX.")
    if total == 0:
        raise ArquivoInvalido("O arquivo não tem páginas com conteúdo.")
    if total > max_paginas:
        raise ArquivoInvalido(f"O arquivo tem {total} páginas; o limite é {max_paginas} páginas.")
    return tipo, total


def _area_imagens(pagina) -> float:
    area = 0.0
    for info in pagina.get_image_info():
        r = fitz.Rect(info["bbox"]) & pagina.rect
        if not r.is_empty:
            area += r.width * r.height
    return area


def _area_texto(pagina) -> float:
    area = 0.0
    for b in pagina.get_text("blocks"):
        if b[6] == 0:  # bloco de texto
            r = fitz.Rect(b[:4]) & pagina.rect
            if not r.is_empty:
                area += r.width * r.height
    return area


def pagina_precisa_ocr(pagina) -> bool:
    """Escaneada: quase sem texto; ou imagem cobrindo metade da página com pouco texto digital por cima
    (cabeçalho, carimbo de assinatura eletrônica) — pouco em caracteres ou em área ocupada."""
    chars = len("".join(pagina.get_text().split()))
    area_pagina = pagina.rect.width * pagina.rect.height or 1
    area_imagens = _area_imagens(pagina)
    if chars < MIN_CHARS:
        return area_imagens > 0 or bool(pagina.get_drawings())
    if area_imagens / area_pagina < FRACAO_IMAGEM:
        return False
    return chars < MAX_CHARS_SOBRE_IMAGEM or _area_texto(pagina) / area_pagina < FRACAO_TEXTO_CARIMBO


def extrair_paginas(conteudo: bytes, tipo: str, ocr: Ocr | None, inicio: int = 1) -> Iterator[Pagina]:
    if tipo == "docx":
        for n, t in enumerate(_trechos(_paragrafos_docx(conteudo)), start=1):
            if n >= inicio:
                yield Pagina(n, t, "texto")
        return
    doc = fitz.open(stream=conteudo, filetype="pdf")
    for i in range(max(inicio, 1) - 1, doc.page_count):
        pagina, numero = doc[i], i + 1
        if not pagina_precisa_ocr(pagina):
            texto = pagina.get_text("text", sort=True).strip()
            yield Pagina(numero, texto, "texto" if len("".join(texto.split())) else "vazia")
            continue
        if ocr is None:
            yield Pagina(numero, "", "pendente_ocr")
            continue
        maior_lado = max(pagina.rect.width, pagina.rect.height) or 1
        dpi = max(36, min(DPI_OCR, int(MAX_LADO_OCR * 72 / maior_lado)))
        try:
            texto = ocr.texto_da_pagina(pagina.get_pixmap(dpi=dpi).tobytes("png"))
        except CotaOcrEsgotada:
            yield Pagina(numero, "", "pendente_ocr")
            continue
        except Exception as e:  # noqa: BLE001 — uma página ruim não para o processo; reprocessar tenta de novo
            logger.warning("OCR da página %s falhou (%s); fica pendente", numero, e.__class__.__name__)
            yield Pagina(numero, "", "pendente_ocr")
            continue
        digital = pagina.get_text("text", sort=True).strip()
        if len("".join(digital.split())) >= MIN_CHARS:  # carimbo/cabeçalho digital sobre a imagem
            texto = f"{texto}\n\n{digital}"
        yield Pagina(numero, texto, f"ocr_{ocr.ultimo_motor}")
