"""Conversão de HTML (Planalto), PDF (TCM-PA/DOE) e Markdown (repo ctresb/leis) para Markdown limpo."""

import re
from dataclasses import dataclass

import pymupdf as fitz
import pymupdf4llm
from bs4 import BeautifulSoup
from markdownify import markdownify

from ..ocr import Ocr
from .fontes import Obtido
from .frontmatter import separar_frontmatter
from .modelos import Fonte

MIN_CHARS_PAGINA = 50
_CABECALHOS_PLANALTO = ("Presidência da República", "Casa Civil", "Subchefia para Assuntos Jurídicos")


@dataclass
class Convertido:
    markdown: str
    paginas_sem_texto: list[int]
    ementa_detectada: str | None


def _normalizar(texto: str) -> str:
    texto = texto.replace("\r\n", "\n").replace("\r", "\n").replace("\xa0", " ")
    texto = "\n".join(l.rstrip() for l in texto.split("\n"))
    return re.sub(r"\n{3,}", "\n\n", texto).strip()


def _charset(conteudo: bytes) -> str:
    m = re.search(rb"charset\s*=\s*[\"']?([\w-]+)", conteudo[:4096], re.IGNORECASE)
    return m.group(1).decode("ascii").lower() if m else "windows-1252"


def _html(conteudo: bytes) -> str:
    try:
        texto = conteudo.decode(_charset(conteudo))
    except (LookupError, UnicodeDecodeError):
        texto = conteudo.decode("windows-1252", errors="replace")
    soup = BeautifulSoup(texto, "html.parser")
    for tag in soup(["script", "style", "strike", "s", "del", "head"]):
        tag.decompose()  # <strike>/<s>/<del> = texto revogado no Planalto
    for tag in soup.find_all(style=re.compile(r"text-decoration\s*:\s*line-through", re.IGNORECASE)):
        tag.decompose()  # o Planalto também risca com <span style="text-decoration:line-through">
    for no in soup.find_all(string=lambda t: t and t.strip() in _CABECALHOS_PLANALTO):
        alvo = no.find_parent(["table", "p"]) or no.parent
        if alvo is not None:
            alvo.decompose()
    # o HTML do Planalto quebra linhas no meio do texto ("Art. \r\n\t125."): colapsa espaços em cada nó
    for no in soup.find_all(string=True):
        if no.parent is not None and no.parent.name not in ("pre", "code"):
            no.replace_with(re.sub(r"\s+", " ", str(no)))
    md = markdownify(str(soup), heading_style="ATX", strip=["a", "img"])
    return "\n".join(l.strip() for l in md.split("\n"))


def _intervalo(paginas: str | None, total: int) -> list[int]:
    if not paginas:
        return list(range(total))
    ini, _, fim = paginas.partition("-")
    return list(range(int(ini) - 1, min(int(fim or ini), total)))


def _divisao_colunas(pagina) -> float | None:
    """Posição x do vão entre duas colunas de texto, ou None se a página não for de duas colunas."""
    blocos = [b for b in pagina.get_text("blocks") if b[6] == 0 and b[4].strip()]
    total = sum(len(b[4]) for b in blocos)
    largura = pagina.rect.width
    if total < 200:
        return None
    melhor: tuple[int, float] | None = None
    for x in range(int(largura * 0.35), int(largura * 0.65), 2):
        cruzam = sum(len(b[4]) for b in blocos if b[0] < x - 2 and b[2] > x + 2)
        esquerda = sum(len(b[4]) for b in blocos if b[2] <= x + 2)
        direita = sum(len(b[4]) for b in blocos if b[0] >= x - 2)
        if esquerda > 0.2 * total and direita > 0.2 * total and (melhor is None or cruzam < melhor[0]):
            melhor = (cruzam, float(x))
    return melhor[1] if melhor and melhor[0] < 0.1 * total else None


def _markdown_pagina(doc, i: int, colunas) -> str:
    pagina = doc[i]
    x = None
    if colunas == 2:
        x = _divisao_colunas(pagina) or pagina.rect.width / 2
    elif colunas == "auto":
        x = _divisao_colunas(pagina)
    if x is None:
        return pymupdf4llm.to_markdown(doc, pages=[i], show_progress=False, use_ocr=False)
    # cada coluna vira uma página virtual (recorte), lida em sequência: esquerda, depois direita
    r = pagina.rect
    colunas_doc = fitz.open()
    for recorte in (fitz.Rect(r.x0, r.y0, x, r.y1), fitz.Rect(x, r.y0, r.x1, r.y1)):
        nova = colunas_doc.new_page(width=recorte.width, height=recorte.height)
        nova.show_pdf_page(nova.rect, doc, i, clip=recorte)
    return "\n\n".join(
        pymupdf4llm.to_markdown(colunas_doc, pages=[k], show_progress=False, use_ocr=False) for k in range(2)
    )


def _pdf(conteudo: bytes, fonte: Fonte, ocr: Ocr | None) -> tuple[str, list[int]]:
    doc = fitz.open(stream=conteudo, filetype="pdf")
    partes, sem_texto = [], []
    for i in _intervalo(fonte.paginas, doc.page_count):
        pagina = doc[i]
        if len("".join(pagina.get_text().split())) >= MIN_CHARS_PAGINA:
            partes.append(_markdown_pagina(doc, i, fonte.colunas))
        elif ocr is not None:
            partes.append(ocr.texto_da_pagina(pagina.get_pixmap(dpi=200).tobytes("png")))
        else:
            sem_texto.append(i + 1)
    return "\n\n".join(partes), sem_texto


_MARK = re.compile(r"</?mark>")
_RISCADO = re.compile(r"~~[^\n]*?~~")  # texto riscado = redação revogada nos consolidados do TCM-PA
_NEGRITO_VAZIO = re.compile(r"\*\*\s*\*\*|(?<!\S)__(?!\S)")
# só quebra quando o texto anterior termina frase e o artigo em negrito não é uma remissão ("**Art. 7º**, desta")
_ART_NEGRITO_NO_MEIO = re.compile(
    r"(?<=[.:;)])(?:\*\*)?[ \t]+(\*\*\s*Art\.?\s*\d+[^*\n]{0,8}\*\*)(?!\s*,)(?!\s*(?:dest[ae]|da|do)\b)"
)


def limpar_markdown_pdf(md: str) -> str:
    """Remove destaques <mark> e texto riscado (revogado); põe em linha própria artigo em negrito colado a outro texto."""
    md = re.sub(r"<!--.*?-->", "", _MARK.sub("", md), flags=re.S)
    linhas = []
    for linha in md.split("\n"):
        nova = re.sub(r"[ \t]{2,}", " ", _NEGRITO_VAZIO.sub("", _RISCADO.sub("", linha))).strip()
        if nova or not linha.strip():  # linha que só tinha texto revogado some
            linhas.append(nova)
    md = "\n".join(linhas)
    return _ART_NEGRITO_NO_MEIO.sub(r"\n\n\1", md)


def _padrao_marcador(marcador: str) -> re.Pattern:
    palavras = [re.escape(p) for p in marcador.split()]
    return re.compile(r"[\s*_#]+".join(palavras))


def _recortar(texto: str, inicio: str | None, fim: str | None) -> str:
    if inicio:
        m = _padrao_marcador(inicio).search(texto)
        if not m:
            raise ValueError(f"Marcador de início não encontrado no texto convertido: {inicio!r}")
        texto = texto[m.start():].lstrip("#*_ \n")
    if fim:
        m = _padrao_marcador(fim).search(texto, 1)
        if not m:
            raise ValueError(f"Marcador de fim não encontrado no texto convertido: {fim!r}")
        texto = texto[: m.start()]
    return texto


def converter(obtido: Obtido, fonte: Fonte, ocr: Ocr | None) -> Convertido:
    ementa, sem_texto = None, []
    if obtido.extensao == "md":
        dados, texto = separar_frontmatter(obtido.conteudo.decode("utf-8"))
        ementa = (dados.get("ementa") or None) if dados else None
    elif obtido.extensao == "htm":
        texto = _html(obtido.conteudo)
    elif obtido.extensao == "pdf":
        texto, sem_texto = _pdf(obtido.conteudo, fonte, ocr)
        texto = limpar_markdown_pdf(texto)
    else:
        raise ValueError(f"Extensão não suportada: {obtido.extensao}")
    texto = _recortar(_normalizar(texto), fonte.inicio, fonte.fim)
    return Convertido(_normalizar(texto), sem_texto, ementa)
