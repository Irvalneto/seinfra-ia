import json
import os
import time

import pytest

import seinfra.processos.processador as proc
from seinfra.agente.llm import ErroModelo, FimModelo, ModeloFalso, TextoParcial
from seinfra.busca.embeddings import FakeEmbedder
from seinfra.config import Settings
from seinfra.db.conn import connect
from seinfra.processos.processador import Processador
from tests.conftest import criar_documento
from tests.pdfs import pdf_com_textos, pdf_escaneado

LONGO = "Texto da página digital do processo com conteúdo suficiente para não precisar de OCR. "


class OcrFalso:
    ultimo_motor = "tesseract"

    def texto_da_pagina(self, png):
        return "TEXTO LIDO POR OCR"


def _sumario_ok():
    return [TextoParcial(json.dumps([{"peca": "contrato", "paginas": "1-2", "observacao": ""}])), FimModelo()]


@pytest.fixture
def ambiente(db, tmp_path):
    s = Settings()
    s.uploads_dir = tmp_path
    url = os.environ["SEINFRA_TEST_DATABASE_URL"]

    def novo(pdf: bytes, paginas: int, ocr=OcrFalso, roteiro=None):
        _, did, _ = criar_documento(db, paginas_total=paginas)
        (tmp_path / f"{did}.pdf").write_bytes(pdf)
        p = Processador(lambda: connect(url), s, (lambda: ocr()) if ocr else (lambda: None), FakeEmbedder(),
                        ModeloFalso(roteiro if roteiro is not None else [_sumario_ok()] * 3), "modelo-sumario")
        return did, p
    return novo


def _doc(db, did):
    db.rollback()
    return db.execute("select status, paginas_processadas, erro, sumario from documentos_enviados where id=%s", (did,)).fetchone()


def test_processa_pdf_misto(db, ambiente):
    import pymupdf as fitz

    misto = fitz.open(stream=pdf_com_textos([LONGO * 2] * 3), filetype="pdf")
    misto.insert_pdf(fitz.open(stream=pdf_escaneado(["PAGINA ESCANEADA A", "PAGINA ESCANEADA B"]), filetype="pdf"))
    did, p = ambiente(misto.tobytes(), 5)
    p.processar(did)
    d = _doc(db, did)
    assert d["status"] == "pronto" and d["paginas_processadas"] == 5 and d["sumario"][0]["peca"] == "contrato"
    origens = [r["origem"] for r in db.execute("select origem from paginas_documento where documento_id=%s order by numero", (did,))]
    assert origens == ["texto"] * 3 + ["ocr_tesseract"] * 2
    assert db.execute("select acao from auditoria where acao='documento_processado'").fetchone()


def test_progresso_gravado_por_lote_e_retomada(db, ambiente, monkeypatch):
    did, p = ambiente(pdf_com_textos([f"{i} {LONGO}" for i in range(1, 46)]), 45)
    original, inicios = proc.extrair_paginas, []

    def quebra_na_30(conteudo, tipo, ocr, inicio=1):
        inicios.append(inicio)
        for pg in original(conteudo, tipo, ocr, inicio):
            if pg.numero == 30:
                raise RuntimeError("falha simulada")
            yield pg

    monkeypatch.setattr(proc, "extrair_paginas", quebra_na_30)
    p.processar(did)
    d = _doc(db, did)
    assert d["status"] == "erro" and d["paginas_processadas"] == 20 and "página 21" in d["erro"]
    monkeypatch.setattr(proc, "extrair_paginas", lambda c, t, o, inicio=1: (inicios.append(inicio), original(c, t, o, inicio))[1])
    p.processar(did)
    d = _doc(db, did)
    assert d["status"] == "pronto" and d["paginas_processadas"] == 45 and inicios == [1, 21]


def test_sem_ocr_fica_parcial_e_reprocessa(db, ambiente):  # Review Focus 2
    did, p = ambiente(pdf_escaneado(["A", "B"]), 2, ocr=None)
    p.processar(did)
    assert _doc(db, did)["status"] == "parcial"
    pend = db.execute("select count(*) n from paginas_documento where documento_id=%s and origem='pendente_ocr'", (did,)).fetchone()["n"]
    assert pend == 2
    p._ocr_factory = lambda: OcrFalso()
    p.reprocessar_pendentes(did)
    assert _doc(db, did)["status"] == "pronto"
    assert {r["origem"] for r in db.execute("select origem from paginas_documento where documento_id=%s", (did,))} == {"ocr_tesseract"}


def test_falha_no_sumario_nao_impede_pronto(db, ambiente):
    did, p = ambiente(pdf_com_textos([LONGO * 2] * 2), 2, roteiro=[[ErroModelo("falhou", True)]])
    p.processar(did)
    d = _doc(db, did)
    assert d["status"] == "pronto" and d["sumario"] is None


def test_arquivo_ausente_vira_erro(db, ambiente, tmp_path):
    did, p = ambiente(pdf_com_textos([LONGO]), 1)
    (tmp_path / f"{did}.pdf").unlink()
    p.processar(did)
    assert _doc(db, did)["erro"] == "Arquivo do documento não encontrado."


def test_thread_processa_fila(db, ambiente):
    did, p = ambiente(pdf_com_textos([LONGO * 2] * 2), 2)
    p.iniciar()
    try:
        p.enfileirar(did)
        for _ in range(50):
            if _doc(db, did)["status"] == "pronto":
                break
            time.sleep(0.1)
        assert _doc(db, did)["status"] == "pronto"
    finally:
        p.parar()


def test_iniciar_retoma_documentos_pendentes(db, ambiente):
    did, p = ambiente(pdf_com_textos([LONGO * 2]), 1)
    db.execute("update documentos_enviados set status='processando' where id=%s", (did,))
    db.commit()
    p.iniciar()
    try:
        for _ in range(50):
            if _doc(db, did)["status"] == "pronto":
                break
            time.sleep(0.1)
        assert _doc(db, did)["status"] == "pronto"
    finally:
        p.parar()


def test_reprocessar_documento_interrompido_continua_de_onde_parou(db, ambiente, monkeypatch):
    did, p = ambiente(pdf_com_textos([f"{i} {LONGO}" for i in range(1, 26)]), 25)
    original = proc.extrair_paginas

    def quebra_na_22(conteudo, tipo, ocr, inicio=1):
        for pg in original(conteudo, tipo, ocr, inicio):
            if pg.numero == 22:
                raise RuntimeError("falha simulada")
            yield pg

    monkeypatch.setattr(proc, "extrair_paginas", quebra_na_22)
    p.processar(did)
    monkeypatch.setattr(proc, "extrair_paginas", original)
    p.reprocessar_pendentes(did)
    d = _doc(db, did)
    assert d["status"] == "pronto" and d["paginas_processadas"] == 25


def test_reprocessar_pendentes_com_falha_nao_fica_preso_em_processando(db, ambiente, monkeypatch):  # revisão final #3
    did, p = ambiente(pdf_escaneado(["A", "B"]), 2, ocr=None)
    p.processar(did)
    assert _doc(db, did)["status"] == "parcial"

    def quebra(*a, **k):
        raise RuntimeError("falha no banco")

    monkeypatch.setattr(proc, "gravar_paginas", quebra)
    p._ocr_factory = lambda: OcrFalso()
    p.reprocessar_pendentes(did)
    d = _doc(db, did)
    assert d["status"] == "parcial" and "reprocessar" in d["erro"]


def test_auditoria_registra_o_modelo_do_sumario(db, ambiente):
    did, p = ambiente(pdf_com_textos([LONGO * 2] * 2), 2,
                      roteiro=[[TextoParcial("[]"), FimModelo(modelo="servido/1")]])
    p.processar(did)
    db.rollback()
    d = db.execute("select detalhe from auditoria where acao='documento_processado' order by id desc limit 1").fetchone()
    assert d["detalhe"]["modelo_sumario"] == "servido/1"
