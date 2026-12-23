import pymupdf as fitz
import pytest

from seinfra.processos.extracao import ArquivoInvalido, extrair_paginas, pagina_precisa_ocr, validar_arquivo
from tests.pdfs import docx_com_paragrafos, pdf_com_senha, pdf_com_textos, pdf_escaneado

LONGO = "Cláusula do contrato de obra com texto suficiente para a página digital. " * 3


class OcrFalso:
    ultimo_motor = "gemini"

    def __init__(self):
        self.chamadas = 0

    def texto_da_pagina(self, png: bytes) -> str:
        assert png.startswith(b"\x89PNG")
        self.chamadas += 1
        return f"TEXTO OCR {self.chamadas}"


def test_valida_pdf_e_conta_paginas():
    assert validar_arquivo(pdf_com_textos([LONGO] * 3), "p.pdf", 10**7, 2000) == ("pdf", 3)


def test_valida_docx_e_conta_trechos():
    assert validar_arquivo(docx_com_paragrafos(["a" * 990] * 10), "p.docx", 10**7, 2000) == ("docx", 4)  # 3 por trecho


@pytest.mark.parametrize("conteudo,trecho", [
    (b"", "vazio"), (b"texto qualquer", "PDF ou DOCX"), (b"PK\x03\x04lixo", "PDF ou DOCX"), (b"%PDF-1.4 quebrado", "corrompido"),
])
def test_recusa_arquivos_invalidos(conteudo, trecho):
    with pytest.raises(ArquivoInvalido, match=trecho):
        validar_arquivo(conteudo, "x.pdf", 10**7, 2000)


def test_recusa_pdf_com_senha():
    with pytest.raises(ArquivoInvalido, match="senha"):
        validar_arquivo(pdf_com_senha(), "x.pdf", 10**7, 2000)


def test_recusa_acima_do_limite_de_tamanho_e_de_paginas():
    pdf = pdf_com_textos([LONGO] * 3)
    with pytest.raises(ArquivoInvalido, match="limite é"):
        validar_arquivo(pdf, "x.pdf", 100, 2000)
    with pytest.raises(ArquivoInvalido, match="páginas"):
        validar_arquivo(pdf, "x.pdf", 10**7, 2)


def test_docx_vira_trechos_de_ate_3000():
    paginas = list(extrair_paginas(docx_com_paragrafos([f"Parágrafo {i} " + "x" * 980 for i in range(10)]), "docx", None))
    assert len(paginas) == 4 and all(len(p.texto) <= 3000 for p in paginas)
    assert [p.numero for p in paginas] == [1, 2, 3, 4] and {p.origem for p in paginas} == {"texto"}
    assert paginas[0].texto.startswith("Parágrafo 0")


def test_pagina_digital_nao_usa_ocr():
    ocr = OcrFalso()
    [p] = list(extrair_paginas(pdf_com_textos([LONGO]), "pdf", ocr))
    assert p.origem == "texto" and "Cláusula do contrato" in p.texto and ocr.chamadas == 0


def test_pagina_escaneada_usa_ocr():
    [p] = list(extrair_paginas(pdf_escaneado(["CONTRATO Nº 12/2025"]), "pdf", OcrFalso()))
    assert (p.origem, p.texto) == ("ocr_gemini", "TEXTO OCR 1")


def test_cabecalho_digital_sobre_imagem_usa_ocr():  # Review Focus 1
    pdf = pdf_escaneado(["CONTRATO"], cabecalho="DIÁRIO OFICIAL ELETRÔNICO DO MUNICÍPIO DE BELÉM — EDIÇÃO 1234 — 10/12/2025")
    pagina = fitz.open(stream=pdf, filetype="pdf")[0]
    assert len("".join(pagina.get_text().split())) >= 50 and pagina_precisa_ocr(pagina)
    [p] = list(extrair_paginas(pdf, "pdf", OcrFalso()))
    assert p.origem == "ocr_gemini"


def test_sem_ocr_pagina_escaneada_fica_pendente():
    [p] = list(extrair_paginas(pdf_escaneado(["CONTRATO"]), "pdf", None))
    assert (p.origem, p.texto) == ("pendente_ocr", "")


def test_pagina_em_branco_fica_vazia():
    [p] = list(extrair_paginas(pdf_com_textos([""]), "pdf", OcrFalso()))
    assert p.origem == "vazia"


def test_retomar_a_partir_da_pagina_3():
    paginas = list(extrair_paginas(pdf_com_textos([f"{i} " + LONGO for i in range(1, 6)]), "pdf", None, inicio=3))
    assert [p.numero for p in paginas] == [3, 4, 5] and paginas[0].texto.startswith("3 ")


CARIMBO = ("Documento assinado eletronicamente por FULANO DE TAL, Fiscal do Contrato, em 10/03/2025, às 14:32, "
           "conforme horário oficial de Brasília, com fundamento no art. 6º do Decreto nº 8.539, de 8 de outubro de 2015. "
           "A autenticidade deste documento pode ser conferida no site informando o código verificador 0123456 "
           "e o código CRC 89ABCDEF. Referência: Processo nº 2025.000123-4 SEI nº 0123456")


def test_pagina_escaneada_com_carimbo_de_assinatura_vai_ao_ocr():  # revisão final #4
    pdf = pdf_escaneado(["CONTRATO DE OBRA CLAUSULA PRIMEIRA DO OBJETO"], carimbo=CARIMBO)
    pagina = fitz.open(stream=pdf, filetype="pdf")[0]
    assert len("".join(pagina.get_text().split())) > 300
    assert pagina_precisa_ocr(pagina)
    [p] = list(extrair_paginas(pdf, "pdf", OcrFalso()))
    assert p.origem.startswith("ocr_") and "TEXTO OCR" in p.texto and "código verificador" in p.texto


def test_falha_de_ocr_numa_pagina_nao_para_o_documento():  # revisão final #2
    class FalhaNaSegunda:
        ultimo_motor, n = "gemini", 0

        def texto_da_pagina(self, png):
            self.n += 1
            if self.n == 2:
                raise RuntimeError("400 imagem grande demais")
            return f"pag {self.n}"

    origens = [p.origem for p in extrair_paginas(pdf_escaneado(["A", "B", "C"]), "pdf", FalhaNaSegunda())]
    assert origens == ["ocr_gemini", "pendente_ocr", "ocr_gemini"]


def test_prancha_grande_e_renderizada_com_tamanho_limitado():  # revisão final #2 (A0 escaneado)
    tamanhos = []

    class Mede:
        ultimo_motor = "gemini"

        def texto_da_pagina(self, png):
            pix = fitz.Pixmap(png)
            tamanhos.append(max(pix.width, pix.height))
            return "prancha"

    list(extrair_paginas(pdf_escaneado(["PRANCHA"], tamanho=(2384, 3370)), "pdf", Mede()))
    assert tamanhos and tamanhos[0] <= 3000


def test_ocr_pelo_claude_grava_origem_ocr_claude():
    ocr = OcrFalso()
    ocr.ultimo_motor = "claude"
    [p] = list(extrair_paginas(pdf_escaneado(["CONTRATO Nº 12/2025"]), "pdf", ocr))
    assert p.origem == "ocr_claude"
