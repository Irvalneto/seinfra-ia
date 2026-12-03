"""Geração de PDFs de teste com PyMuPDF."""
import pymupdf as fitz


def pdf_com_textos(paginas: list[str]) -> bytes:
    doc = fitz.open()
    for texto in paginas:
        pg = doc.new_page()
        if texto:
            pg.insert_textbox(fitz.Rect(50, 50, 550, 800), texto, fontsize=11, fontname="helv")
    return doc.tobytes()


def pdf_sem_texto() -> bytes:
    doc = fitz.open()
    pg = doc.new_page()
    pg.draw_rect(fitz.Rect(100, 100, 300, 200), color=(0, 0, 0), fill=(0.5, 0.5, 0.5))  # "imagem" sem texto
    return doc.tobytes()


def pdf_escaneado(textos: list[str], cabecalho: str | None = None, carimbo: str | None = None,
                  tamanho: tuple[float, float] | None = None) -> bytes:
    """Cada página vira uma imagem (como um scanner); opcionalmente com um cabeçalho digital por cima."""
    saida = fitz.open()
    for texto in textos:
        origem = fitz.open()
        pg = origem.new_page(**({"width": tamanho[0], "height": tamanho[1]} if tamanho else {}))
        pg.insert_textbox(fitz.Rect(50, 80, 550, 800), texto, fontsize=14, fontname="helv")
        pix = pg.get_pixmap(dpi=150)
        nova = saida.new_page(width=pg.rect.width, height=pg.rect.height)
        nova.insert_image(nova.rect, pixmap=pix)
        if cabecalho:
            nova.insert_text((40, 30), cabecalho, fontsize=9, fontname="helv")
        if carimbo:  # carimbo de assinatura eletrônica sobre a página escaneada
            nova.insert_textbox(fitz.Rect(30, nova.rect.height - 60, nova.rect.width - 30, nova.rect.height - 5), carimbo,
                                fontsize=6, fontname="helv")
    return saida.tobytes()


def pdf_com_senha() -> bytes:
    doc = fitz.open()
    doc.new_page().insert_text((50, 50), "segredo " * 20)
    return doc.tobytes(encryption=fitz.PDF_ENCRYPT_AES_256, user_pw="x", owner_pw="y")


def docx_com_paragrafos(paragrafos: list[str]) -> bytes:
    import io

    from docx import Document

    d = Document()
    for p in paragrafos:
        d.add_paragraph(p)
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()
