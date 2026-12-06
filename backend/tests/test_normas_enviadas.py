"""Normas enviadas pela administração: registro, conversão, aprovação, indexação e fila."""

import os
import time

import pytest

from seinfra.admin.normas import (EstadoInvalido, FichaNorma, FilaNormas, IdEmUso, SemArtigos, aprovar,
                                  converter_enviada, descartar, id_sugerido, indexar_enviada, markdown_completo,
                                  registrar)
from seinfra.busca.embeddings import CotaDiariaEsgotada, FakeEmbedder
from seinfra.busca.indexador import indexar_norma
from tests.pdfs import pdf_com_textos, pdf_sem_texto

PDF_OK = pdf_com_textos(["INSTRUÇÃO NORMATIVA Nº 9/2026\n\nArt. 1º Fica instituído o controle de medições.\n\n"
                         "Art. 2º Esta Instrução entra em vigor na data de sua publicação."])


def ficha(id_="in-9-2026-tcmpa", **kw):
    dados = dict(id=id_, titulo="Instrução Normativa nº 9/2026/TCMPA", tipo="Instrução Normativa", numero="9",
                 ano=2026, orgao="TCM-PA", situacao="vigente", apelidos=["IN 9"])
    dados.update(kw)
    return FichaNorma(**dados)


def status(db, id_):
    db.rollback()
    return db.execute("SELECT * FROM normas_enviadas WHERE id = %s", (id_,)).fetchone()


def convertida(db, tmp_path, pdf=PDF_OK, **kw):
    f = ficha(**kw)
    registrar(db, f, pdf, "in.pdf", None, tmp_path)
    converter_enviada(db, f.id, tmp_path, None)
    return f.id


class CotaEsgotada(FakeEmbedder):
    def embed_documentos(self, textos):
        raise CotaDiariaEsgotada()


def test_id_sugerido():
    assert id_sugerido("Instrução Normativa", "22/2021", 2021) == "instrucao-normativa-22-2021"
    assert id_sugerido("Instrução Normativa", "22", 2021) == "instrucao-normativa-22-2021"
    assert id_sugerido("Lei Complementar", "131", 2009) == "lei-complementar-131-2009"
    assert id_sugerido("Decreto", "1.234", 2020) == "decreto-1-234-2020"


def test_ficha_recusa_id_fora_do_padrao():
    with pytest.raises(ValueError):
        ficha(id_="IN 9/2026")


def test_registrar_grava_pdf_e_recusa_id_do_acervo_e_id_enviado(db_mini, tmp_path):
    r = registrar(db_mini, ficha(), PDF_OK, "in.pdf", None, tmp_path)
    assert r["status"] == "convertendo" and (tmp_path / "normas" / "in-9-2026-tcmpa.pdf").read_bytes() == PDF_OK
    with pytest.raises(IdEmUso):
        registrar(db_mini, ficha(), PDF_OK, "in.pdf", None, tmp_path)
    with pytest.raises(IdEmUso):
        registrar(db_mini, ficha(id_="lei-14133-2021"), PDF_OK, "in.pdf", None, tmp_path)


def test_converter_pdf_com_artigos_fica_aguardando_aprovacao(db, tmp_path):
    id_ = convertida(db, tmp_path)
    linha = status(db, id_)
    assert linha["status"] == "aguardando_aprovacao", linha["erro"]
    assert linha["relatorio"]["n_artigos"] == 2
    art1 = next(d for d in linha["dispositivos"] if d["rotulo"].startswith("Art. 1"))
    assert "controle de medições" in art1["inicio"]
    assert "Art. 2º" in linha["markdown"]


def test_pdf_sem_texto_sem_ocr_bloqueia_aprovacao(db, tmp_path):
    id_ = convertida(db, tmp_path, pdf=pdf_sem_texto())
    linha = status(db, id_)
    assert linha["status"] == "aguardando_aprovacao"
    assert "Nenhum artigo detectado" in linha["relatorio"]["alertas"]
    assert not any("--ocr" in a for a in linha["relatorio"]["alertas"])
    with pytest.raises(SemArtigos):
        aprovar(db, id_)
    assert status(db, id_)["status"] == "aguardando_aprovacao"


def test_pdf_corrompido_vira_erro_com_mensagem_fixa(db, tmp_path):
    id_ = convertida(db, tmp_path, pdf=b"%PDF-lixo")
    linha = status(db, id_)
    assert linha["status"] == "erro"
    assert linha["erro"] in ("Não foi possível ler o PDF.", "Falha na conversão. Confira o arquivo e envie de novo.")


def test_aprovar_e_indexar_entra_no_acervo(db, tmp_path):
    id_ = convertida(db, tmp_path)
    aprovar(db, id_)
    assert status(db, id_)["status"] == "indexando"
    indexar_enviada(db, id_, FakeEmbedder())
    assert status(db, id_)["status"] == "aprovada"
    n = db.execute("SELECT * FROM normas WHERE id = %s", (id_,)).fetchone()
    assert n["fonte_url"] == f"/api/normas/{id_}/original" and n["orgao"] == "TCM-PA" and n["apelidos"] == ["IN 9"]
    assert db.execute("SELECT count(*) c FROM dispositivos WHERE norma_id = %s AND artigo IS NOT NULL",
                      (id_,)).fetchone()["c"] == 2
    with pytest.raises(EstadoInvalido):
        aprovar(db, id_)


def test_cota_no_meio_da_indexacao_nao_deixa_nada_pela_metade(db, tmp_path):
    id_ = convertida(db, tmp_path)
    aprovar(db, id_)
    indexar_enviada(db, id_, CotaEsgotada())
    assert status(db, id_)["status"] == "erro_cota"
    assert db.execute("SELECT count(*) c FROM normas WHERE id = %s", (id_,)).fetchone()["c"] == 0
    assert db.execute("SELECT count(*) c FROM dispositivos WHERE norma_id = %s", (id_,)).fetchone()["c"] == 0
    aprovar(db, id_)
    indexar_enviada(db, id_, FakeEmbedder())
    assert status(db, id_)["status"] == "aprovada"


def test_descartar_apaga_pdf_e_linha_e_recusa_aprovada(db, tmp_path):
    id_ = convertida(db, tmp_path)
    descartar(db, id_, tmp_path)
    assert status(db, id_) is None and not (tmp_path / "normas" / f"{id_}.pdf").exists()
    id2 = convertida(db, tmp_path, id_="in-10-2026-tcmpa")
    aprovar(db, id2)
    with pytest.raises(EstadoInvalido):
        descartar(db, id2, tmp_path)
    indexar_enviada(db, id2, FakeEmbedder())
    with pytest.raises(EstadoInvalido):
        descartar(db, id2, tmp_path)
    assert (tmp_path / "normas" / f"{id2}.pdf").exists()


def test_fila_retoma_convertendo_e_indexando_ao_iniciar(db, tmp_path):
    from seinfra.db.conn import connect

    registrar(db, ficha(), PDF_OK, "in.pdf", None, tmp_path)
    id2 = convertida(db, tmp_path, id_="in-10-2026-tcmpa")
    aprovar(db, id2)
    url = os.environ["SEINFRA_TEST_DATABASE_URL"]
    fila = FilaNormas(lambda: connect(url), tmp_path, lambda: None, FakeEmbedder())
    fila.iniciar()
    try:
        limite = time.time() + 10
        while time.time() < limite:
            a, b = status(db, "in-9-2026-tcmpa")["status"], status(db, id2)["status"]
            if (a, b) == ("aguardando_aprovacao", "aprovada"):
                break
            time.sleep(0.1)
        assert (a, b) == ("aguardando_aprovacao", "aprovada")
    finally:
        fila.parar()


def test_indexar_do_git_nao_apaga_norma_enviada(db, tmp_path, md_exemplo):
    id_ = convertida(db, tmp_path)
    aprovar(db, id_)
    indexar_enviada(db, id_, FakeEmbedder())
    indexar_norma(db, FakeEmbedder(), md_exemplo)
    assert db.execute("SELECT count(*) c FROM normas WHERE id = %s", (id_,)).fetchone()["c"] == 1


def test_markdown_completo_tem_frontmatter_e_corpo(db, tmp_path):
    id_ = convertida(db, tmp_path)
    md = markdown_completo(status(db, id_))
    assert md.startswith("---\nid: in-9-2026-tcmpa\n") and "orgao: TCM-PA" in md and "Art. 1º" in md


def test_descartar_e_reenviar_durante_a_conversao_nao_mistura_as_versoes(db, tmp_path, monkeypatch):
    """O trabalho atrasado do PDF descartado não pode gravar o resultado dele na norma reenviada."""
    from seinfra.admin import normas as mod
    from seinfra.db.conn import connect

    pdf_a = pdf_com_textos(["Art. 1º Texto ERRADO da norma A.\n\nArt. 2º Vigência A."])
    pdf_b = pdf_com_textos(["Art. 1º Texto CERTO da norma B.\n\nArt. 2º Vigência B.\n\nArt. 3º Mais B."])
    url = os.environ["SEINFRA_TEST_DATABASE_URL"]
    registrar(db, ficha(titulo="A errada"), pdf_a, "a.pdf", None, tmp_path)
    original = mod.converter

    def converter_e_reenviar(*a, **k):
        r = original(*a, **k)  # A já foi convertido; enquanto isso o admin descarta e reenvia B
        with connect(url) as c2:
            descartar(c2, "in-9-2026-tcmpa", tmp_path)
            registrar(c2, ficha(titulo="B certa"), pdf_b, "b.pdf", None, tmp_path)
        return r

    monkeypatch.setattr(mod, "converter", converter_e_reenviar)
    converter_enviada(db, "in-9-2026-tcmpa", tmp_path, None)  # trabalho atrasado de A
    monkeypatch.setattr(mod, "converter", original)
    assert status(db, "in-9-2026-tcmpa")["status"] == "convertendo"  # B continua esperando a vez dele
    converter_enviada(db, "in-9-2026-tcmpa", tmp_path, None)  # trabalho de B
    linha = status(db, "in-9-2026-tcmpa")
    assert linha["ficha"]["titulo"] == "B certa" and "CERTO" in linha["markdown"] and "ERRADO" not in linha["markdown"]
    assert linha["relatorio"]["n_artigos"] == 3


def test_alertas_do_relatorio_falam_a_lingua_da_tela_e_nao_da_linha_de_comando():
    from seinfra.admin.normas import alertas_web

    web = alertas_web(["Artigos fora de ordem: 3, 2 (texto em colunas? use colunas: auto)",
                       "Páginas sem texto: 1, 2 (use --ocr)",
                       "Numeração reiniciada sem nome de bloco: defina 'nomes_blocos' no manifesto",
                       "Nenhum artigo detectado"])
    assert not any(x in a for a in web for x in ("colunas: auto", "--ocr", "nomes_blocos", "manifesto"))
    assert "Diário oficial em duas colunas" in web[0] and web[0].startswith("Artigos fora de ordem: 3, 2")
    assert "leitura de páginas escaneadas" in web[1]
    assert web[2].startswith("A numeração dos artigos recomeça")
    assert web[3] == "Nenhum artigo detectado"
