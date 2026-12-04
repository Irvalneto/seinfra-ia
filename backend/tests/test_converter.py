from pathlib import Path

import pytest

from seinfra.corpus.converter import Convertido, converter
from seinfra.corpus.fontes import Obtido
from seinfra.corpus.modelos import Fonte
from tests.pdfs import pdf_com_textos, pdf_sem_texto

FIX = Path(__file__).parent / "fixtures"
LONGO = " Texto de preenchimento para a página ter conteúdo suficiente."


def _ob(conteudo: bytes, ext: str) -> Obtido:
    return Obtido(conteudo, ext, "u", "h")


def test_html_planalto_remove_texto_revogado_e_decodifica():
    c = converter(_ob((FIX / "planalto_trecho.htm").read_bytes(), "htm"), Fonte(tipo="url_html", url="u"), None)
    assert "Art. 75. É dispensável a licitação" in c.markdown  # acento correto
    assert "TEXTO REVOGADO DE TESTE" not in c.markdown
    assert "trecho revogado" not in c.markdown and "inciso apagado" not in c.markdown
    assert "var x" not in c.markdown and "Presidência da República" not in c.markdown
    assert "CAPÍTULO VIII" in c.markdown and "R$ 100.000,00" in c.markdown


def test_html_artigo_fica_no_inicio_da_linha():
    c = converter(_ob((FIX / "planalto_trecho.htm").read_bytes(), "htm"), Fonte(tipo="url_html", url="u"), None)
    assert any(l.startswith("Art. 75.") for l in c.markdown.splitlines())


def test_pdf_digital_extrai_texto():
    c = converter(_ob(pdf_com_textos(["Art. 1º Texto um." + LONGO, "Art. 2º Texto dois." + LONGO]), "pdf"), Fonte(tipo="url_pdf", url="u"), None)
    assert "Texto um" in c.markdown and "Texto dois" in c.markdown and c.paginas_sem_texto == []


def test_pdf_respeita_intervalo_de_paginas():
    pdf = pdf_com_textos([t + LONGO for t in ["Página A fora.", "Art. 1º Página B dentro.", "Art. 2º Página C dentro.", "Página D fora."]])
    c = converter(_ob(pdf, "pdf"), Fonte(tipo="url_pdf", url="u", paginas="2-3"), None)
    assert "Página B" in c.markdown and "Página C" in c.markdown
    assert "Página A" not in c.markdown and "Página D" not in c.markdown


def test_pdf_sem_texto_sem_ocr_registra_paginas():
    c = converter(_ob(pdf_sem_texto(), "pdf"), Fonte(tipo="url_pdf", url="u"), None)
    assert c.paginas_sem_texto == [1]


def test_pdf_sem_texto_com_ocr_usa_ocr():
    class OcrFalso:
        def texto_da_pagina(self, png: bytes) -> str:
            assert png.startswith(b"\x89PNG")
            return "Art. 1º Texto via OCR."

    c = converter(_ob(pdf_sem_texto(), "pdf"), Fonte(tipo="url_pdf", url="u"), OcrFalso())
    assert "Texto via OCR" in c.markdown and c.paginas_sem_texto == []


def test_recorte_inicio_fim():
    pdf = pdf_com_textos(["DOE TCM-PA\nINSTRUÇÃO NORMATIVA Nº 05/2025\nArt. 1º Fica instituído.\nRESOLUÇÃO Nº 99\nOutro ato."])
    c = converter(_ob(pdf, "pdf"), Fonte(tipo="url_pdf", url="u", inicio="INSTRUÇÃO NORMATIVA Nº 05/2025", fim="RESOLUÇÃO Nº 99"), None)
    assert c.markdown.startswith("INSTRUÇÃO NORMATIVA Nº 05/2025")
    assert "RESOLUÇÃO Nº 99" not in c.markdown and "DOE TCM-PA" not in c.markdown


def test_recorte_marcador_ausente_erro_claro():
    pdf = pdf_com_textos(["Art. 1º Nada aqui."])
    with pytest.raises(ValueError, match="INSTRUÇÃO NORMATIVA Nº 77"):
        converter(_ob(pdf, "pdf"), Fonte(tipo="url_pdf", url="u", inicio="INSTRUÇÃO NORMATIVA Nº 77"), None)


def test_repo_leis_remove_frontmatter_e_le_ementa():
    c = converter(_ob((FIX / "repo_leis_exemplo.md").read_bytes(), "md"), Fonte(tipo="repo_leis", caminho="x"), None)
    assert c.markdown.startswith("# Lei nº 6.496") and "revogada:" not in c.markdown
    assert c.ementa_detectada == "Institui a Anotação de Responsabilidade Técnica."
    assert isinstance(c, Convertido)


def test_remove_mark_e_quebra_artigo_em_negrito_no_meio_da_linha():
    from seinfra.corpus.converter import limpar_markdown_pdf

    md = "**<mark>Art. 1º.</mark>** <mark>Texto destacado.</mark>\nParágrafo único. Fim. **Art. 24.** A integridade, nos termos do art. 4º."
    limpo = limpar_markdown_pdf(md)
    assert "<mark>" not in limpo and "</mark>" not in limpo
    linhas = limpo.splitlines()
    assert linhas[0] == "**Art. 1º.** Texto destacado."
    assert any(l.startswith("**Art. 24.**") for l in linhas)
    assert "nos termos do art. 4º." in limpo  # menção não vira quebra


def test_remove_texto_riscado_revogado_do_pdf():
    from seinfra.corpus.converter import limpar_markdown_pdf

    md = ("**~~Art. 72.~~** ~~As sessões serão na primeira quarta-feira.~~\n"
          "**_Art. 72._** _As sessões serão, preferencialmente, na primeira quarta-feira útil._ (Redação dada pelo Ato 24)\n"
          "O prazo é de ~~10~~ 15 dias.")
    limpo = limpar_markdown_pdf(md)
    assert "~~" not in limpo and "primeira quarta-feira." not in limpo
    assert limpo.splitlines()[0].startswith("**_Art. 72._**")
    assert "O prazo é de 15 dias." in limpo


def test_html_quebras_de_linha_do_fonte_nao_quebram_artigo():
    html = ('<html><head><meta charset="windows-1252"></head><body>'
            '<p align="center"><span>DO \r\n\tÂMBITO DE APLICAÇÃO DESTA LEI</span></p>'
            '<p><span>\r\n\t<a name="art1"></a>Art. 1º</span><span> \r\n\tEsta Lei estabelece normas gerais de licitação e contratação para as \r\n\tAdministrações Públicas</span></p>'
            '<p><span>\r\n\t<a name="art125"></a></span>\r\n\t<span>Art. \r\n\t125. Nas alterações unilaterais</span></p>'
            '</body></html>').encode("cp1252")
    c = converter(_ob(html, "htm"), Fonte(tipo="url_html", url="u"), None)
    linhas = c.markdown.splitlines()
    assert "Art. 1º Esta Lei estabelece normas gerais de licitação e contratação para as Administrações Públicas" in linhas
    assert any(l.startswith("Art. 125. Nas alterações unilaterais") for l in linhas)
    assert "DO ÂMBITO DE APLICAÇÃO DESTA LEI" in linhas


def test_html_remove_span_com_line_through():  # revisão final C1
    html = ('<html><head><meta charset="windows-1252"></head><body>'
            '<p><span style="font-size:10pt; text-decoration:line-through">Art. 191. TEXTO REVOGADO</span></p>'
            '<p><span style="TEXT-DECORATION: line-through">II - após decorridos 2 (dois) anos</span></p>'
            '<p>Art. 191. Texto vigente.</p></body></html>').encode("cp1252")
    c = converter(_ob(html, "htm"), Fonte(tipo="url_html", url="u"), None)
    assert "TEXTO REVOGADO" not in c.markdown and "decorridos 2" not in c.markdown
    assert "Art. 191. Texto vigente." in c.markdown


def test_referencia_em_negrito_no_meio_da_frase_nao_vira_artigo():  # revisão final I7
    from seinfra.corpus.chunker import dividir
    from seinfra.corpus.converter import limpar_markdown_pdf

    md = limpar_markdown_pdf("**Art. 3º** O jurisdicionado enviará, nos termos do **Art. 7º**, desta Resolução, no prazo.")
    assert [d.artigo for d in dividir("x", md)] == ["3"]
    md2 = limpar_markdown_pdf("Parágrafo único. Fim. **Art. 24.** A integridade.")
    assert [d.artigo for d in dividir("x", md2) if d.artigo] == ["24"]


def test_pdf_duas_colunas_do_doe_mantem_ordem_dos_artigos():  # revisão final C2 (trecho real: IN 05/2025, DOE 10/12/2025)
    from seinfra.corpus.chunker import dividir

    fonte = Fonte(tipo="url_pdf", url="u", colunas="auto", inicio="INSTRUÇÃO NORMATIVA Nº 05/2025/TCMPA, DE 27 DE NOVEMBRO")
    c = converter(_ob((FIX / "doe_in05_2025_p4-9.pdf").read_bytes(), "pdf"), fonte, None)
    arts = [int(d.artigo) for d in dividir("in-05-2025-tcmpa", c.markdown) if d.artigo and d.parte == 1]
    assert arts == sorted(arts) and arts[:3] == [1, 2, 3] and len(arts) >= 20
    art3 = next(d for d in dividir("x", c.markdown) if d.artigo == "3")
    assert "atividade permanente e própria da Administração Pública Municipal" not in art3.texto


def test_pdf_colunas_1_padrao_nao_divide():
    assert Fonte(tipo="url_pdf", url="u").colunas == 1


def test_remove_comentarios_html_do_pymupdf4llm():
    from seinfra.corpus.converter import limpar_markdown_pdf

    md = "<!-- Start of picture text -->\nDOE TCMPA<br><!-- End of picture text -->\n**Art. 1º** Texto."
    limpo = limpar_markdown_pdf(md)
    assert "<!--" not in limpo and "picture text" not in limpo and "**Art. 1º** Texto." in limpo


def test_artigo_em_negrito_apos_parentese_de_nota_quebra_linha():
    from seinfra.corpus.chunker import dividir
    from seinfra.corpus.converter import limpar_markdown_pdf

    md = limpar_markdown_pdf("**Art. 14º.** A implantação. ( **Resolução nº 29/2017** ) **Art. 15º.** Os demais atos.")
    assert [d.artigo for d in dividir("x", md)] == ["14", "15"]
