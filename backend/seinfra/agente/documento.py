"""Gera minutas (parecer, checklist, nota técnica) em DOCX a partir de Markdown simples."""

import io
import re
from datetime import date
from typing import Literal

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt

from .textos import AVISO_MINUTA

TITULOS = {"parecer": "PARECER", "checklist": "CHECKLIST", "nota_tecnica": "NOTA TÉCNICA"}
CABECALHO = ["PREFEITURA MUNICIPAL DE BELÉM", "SECRETARIA MUNICIPAL DE OBRAS E INFRAESTRUTURA – SEINFRA", "CONTROLE INTERNO"]
MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
         "novembro", "dezembro"]

_NEGRITO = re.compile(r"\*\*(.+?)\*\*")
_TITULO = re.compile(r"^(#{1,3})\s+(.*)$")
_LISTA = re.compile(r"^\s*[-*]\s+(.*)$")
_NUMERADA = re.compile(r"^\s*\d+[.)]\s+(.*)$")
_SEPARADOR_TABELA = re.compile(r"^\|?\s*:?-{3,}")


def data_por_extenso(d: date) -> str:
    return f"{d.day} de {MESES[d.month - 1]} de {d.year}"


def _texto_com_negrito(paragrafo, texto: str) -> None:
    pos = 0
    for m in _NEGRITO.finditer(texto):
        if m.start() > pos:
            paragrafo.add_run(texto[pos:m.start()])
        paragrafo.add_run(m.group(1)).bold = True
        pos = m.end()
    if pos < len(texto):
        paragrafo.add_run(texto[pos:])


def _celulas(linha: str) -> list[str]:
    return [c.strip() for c in linha.strip().strip("|").split("|")]


def _tabela(doc, linhas: list[str]) -> None:
    dados = [_celulas(l) for l in linhas if not _SEPARADOR_TABELA.match(l.strip())]
    largura = max(len(l) for l in dados)
    tabela = doc.add_table(rows=len(dados), cols=largura)
    tabela.style = "Table Grid"
    for i, linha in enumerate(dados):
        for j in range(largura):
            celula = tabela.cell(i, j)
            celula.text = ""
            _texto_com_negrito(celula.paragraphs[0], linha[j] if j < len(linha) else "")
            if i == 0:
                for run in celula.paragraphs[0].runs:
                    run.bold = True


def _corpo(doc, markdown: str) -> None:
    linhas = markdown.splitlines()
    i = 0
    while i < len(linhas):
        linha = linhas[i].rstrip()
        if linha.strip().startswith("|"):
            bloco = []
            while i < len(linhas) and linhas[i].strip().startswith("|"):
                bloco.append(linhas[i])
                i += 1
            _tabela(doc, bloco)
            continue
        if not linha.strip():
            i += 1
            continue
        if m := _TITULO.match(linha):
            doc.add_heading(_NEGRITO.sub(r"\1", m.group(2)), level=len(m.group(1)))
        elif m := _LISTA.match(linha):
            _texto_com_negrito(doc.add_paragraph(style="List Bullet"), m.group(1))
        elif m := _NUMERADA.match(linha):
            _texto_com_negrito(doc.add_paragraph(style="List Number"), m.group(1))
        else:
            _texto_com_negrito(doc.add_paragraph(), linha.strip())
        i += 1


_CONTROLE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")  # o XML do Word não aceita


def gerar_docx(tipo: Literal["parecer", "checklist", "nota_tecnica"], titulo: str, conteudo_markdown: str, data: date) -> bytes:
    if tipo not in TITULOS:
        raise ValueError(f"Tipo de documento inválido: {tipo!r}. Use: {', '.join(TITULOS)}")
    titulo, conteudo_markdown = _CONTROLE.sub("", titulo), _CONTROLE.sub("", conteudo_markdown)
    doc = Document()
    doc.styles["Normal"].font.name = "Arial"
    doc.styles["Normal"].font.size = Pt(11)

    for linha in CABECALHO:
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.add_run(linha).bold = True
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.add_run(f"{TITULOS[tipo]} Nº ____/{data.year} – {titulo}").bold = True

    _corpo(doc, conteudo_markdown)

    doc.add_paragraph(f"Belém/PA, {data_por_extenso(data)}.")
    for texto in ("______________________________", "Servidor(a) responsável – Controle Interno/SEINFRA"):
        p = doc.add_paragraph(texto)
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER

    rodape = doc.sections[0].footer.paragraphs[0]
    rodape.text = AVISO_MINUTA
    rodape.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for run in rodape.runs:
        run.font.size = Pt(8)
        run.italic = True

    saida = io.BytesIO()
    doc.save(saida)
    return saida.getvalue()
