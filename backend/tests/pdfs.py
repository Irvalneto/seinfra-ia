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
