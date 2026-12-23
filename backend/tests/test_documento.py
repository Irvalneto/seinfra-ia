import io
from datetime import date

import pytest
from docx import Document

from seinfra.agente.documento import gerar_docx
from seinfra.agente.textos import AVISO_MINUTA


def _abrir(b: bytes) -> Document:
    return Document(io.BytesIO(b))


def test_docx_tem_cabecalho_titulo_assinatura_e_aviso():
    doc = _abrir(gerar_docx("parecer", "Aditivo de prazo – Contrato 12/2025",
                            "# Relatório\nTexto **forte** e normal.\n\n- item um\n1. passo", date(2026, 11, 30)))
    textos = [p.text for p in doc.paragraphs]
    assert textos[:3] == ["PREFEITURA MUNICIPAL DE BELÉM", "SECRETARIA MUNICIPAL DE OBRAS E INFRAESTRUTURA – SEINFRA",
                          "CONTROLE INTERNO"]
    assert "PARECER Nº ____/2026 – Aditivo de prazo – Contrato 12/2025" in textos
    assert "Relatório" in textos and "Texto forte e normal." in textos and "item um" in textos and "passo" in textos
    assert "Belém/PA, 30 de novembro de 2026." in textos
    assert "Servidor(a) responsável – Controle Interno/SEINFRA" in textos
    assert AVISO_MINUTA in doc.sections[0].footer.paragraphs[0].text
    negrito = [r.text for p in doc.paragraphs for r in p.runs if r.bold]
    assert "forte" in negrito


def test_titulos_viram_estilos_de_titulo():
    doc = _abrir(gerar_docx("nota_tecnica", "Assunto", "# Um\n## Dois\n### Três", date(2026, 1, 5)))
    estilos = {p.text: p.style.name for p in doc.paragraphs}
    assert estilos["Um"] == "Heading 1" and estilos["Dois"] == "Heading 2" and estilos["Três"] == "Heading 3"
    assert "NOTA TÉCNICA Nº ____/2026 – Assunto" in estilos and "Belém/PA, 5 de janeiro de 2026." in estilos


def test_checklist_markdown_vira_tabela():
    md = "| Item | Base | Situação |\n|---|---|---|\n| ART | Lei 6.496, art. 1º | Atende |\n| Publicação | IN 22/2021 | **A verificar** |"
    doc = _abrir(gerar_docx("checklist", "Medição 3", md, date(2026, 11, 30)))
    t = doc.tables[0]
    assert len(t.rows) == 3 and t.cell(0, 0).text == "Item" and t.cell(1, 0).text == "ART"
    assert t.cell(1, 2).text == "Atende" and t.cell(2, 2).text == "A verificar"


def test_tipo_invalido_falha():
    with pytest.raises(ValueError, match="parecer"):
        gerar_docx("memorando", "x", "y", date(2026, 1, 1))
