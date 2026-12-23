import os

import pytest
from fastapi.testclient import TestClient

from seinfra.agente.agente import Agente
from seinfra.agente.harness import HARNESS_PADRAO, carregar_harness
from seinfra.agente.llm import ChamadaFerramenta, FimModelo, ModeloFalso, PedidoFerramenta, TextoParcial
from seinfra.busca.embeddings import FakeEmbedder
from seinfra.config import Settings
from seinfra.processos.extracao import Pagina
from seinfra.processos.indice import gravar_paginas
from seinfra.web.app import criar_app
from seinfra.web.auth import criar_usuario
from tests.pdfs import pdf_com_senha, pdf_com_textos
from tests.test_api import _eventos, _perguntar

SENHA = "senha-correta-1"
LONGO = "Texto da página do processo com conteúdo suficiente para não precisar de OCR. " * 2


class ProcessadorFalso:
    def __init__(self):
        self.fila, self.reprocessados = [], []

    def iniciar(self): ...

    def parar(self): ...

    def enfileirar(self, did):
        self.fila.append(did)

    def enfileirar_reprocessamento(self, did):
        self.reprocessados.append(did)


@pytest.fixture
def api(db_mini, tmp_path):
    s = Settings()
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    s.database_url, s.cookie_seguro, s.uploads_dir, s.max_upload_mb = os.environ["SEINFRA_TEST_DATABASE_URL"], False, uploads, 1
    criar_usuario(db_mini, "servidor@seinfra.br", "Servidor", SENHA)
    proc = ProcessadorFalso()

    def cliente(roteiro=(), email="servidor@seinfra.br"):
        modelo = ModeloFalso(list(roteiro))
        app = criar_app(s, fabrica_agente=lambda conn: Agente(modelo, carregar_harness(HARNESS_PADRAO), conn, FakeEmbedder(), s),
                        processador=proc)
        c = TestClient(app)
        assert c.post("/api/login", json={"email": email, "senha": SENHA}).status_code == 200
        return c
    return cliente, proc, uploads


def _enviar(c, cid, conteudo, nome="processo.pdf"):
    return c.post(f"/api/conversas/{cid}/documentos", files={"arquivo": (nome, conteudo, "application/pdf")})


def test_upload_pdf_valido_enfileira_e_lista(api, db_mini):
    cliente, proc, pasta = api
    c = cliente()
    cid = c.post("/api/conversas", json={}).json()["id"]
    r = _enviar(c, cid, pdf_com_textos([LONGO] * 3))
    assert r.status_code == 201
    d = r.json()
    assert d["tipo"] == "pdf" and d["paginas_total"] == 3 and d["status"] == "recebido" and d["nome_original"] == "processo.pdf"
    assert proc.fila == [d["id"]] and (pasta / f"{d['id']}.pdf").exists()
    assert [x["id"] for x in c.get(f"/api/conversas/{cid}/documentos").json()] == [d["id"]]
    assert db_mini.execute("select acao from auditoria where acao='documento_enviado'").fetchone()


@pytest.mark.parametrize("conteudo,nome,codigo,trecho", [
    (b"%PDF-1.4 quebrado", "a.pdf", 422, "corrompido"),
    (b"MZ\x90\x00 executavel", "contrato.pdf", 422, "PDF ou DOCX"),
    ("SENHA", "a.pdf", 422, "senha"),
    (b"%PDF" + b"0" * (2 * 2**20), "grande.pdf", 413, "limite"),
])
def test_upload_invalido_nao_grava_nada(api, db_mini, conteudo, nome, codigo, trecho):  # Review Focus 3
    cliente, proc, pasta = api
    c = cliente()
    cid = c.post("/api/conversas", json={}).json()["id"]
    r = _enviar(c, cid, pdf_com_senha() if conteudo == "SENHA" else conteudo, nome)
    assert r.status_code == codigo and trecho in r.json()["detail"]
    assert list(pasta.iterdir()) == [] and proc.fila == []
    assert db_mini.execute("select count(*) n from documentos_enviados").fetchone()["n"] == 0


def test_status_sumario_e_reprocessar(api, db_mini):
    cliente, proc, _ = api
    c = cliente()
    cid = c.post("/api/conversas", json={}).json()["id"]
    did = _enviar(c, cid, pdf_com_textos([LONGO])).json()["id"]
    assert c.post(f"/api/documentos-enviados/{did}/reprocessar").status_code == 409
    db_mini.execute("update documentos_enviados set status='parcial', paginas_processadas=1, sumario='[]' where id=%s", (did,))
    db_mini.commit()
    d = c.get(f"/api/documentos-enviados/{did}").json()
    assert d["status"] == "parcial" and d["paginas_processadas"] == 1 and d["sumario"] == []
    assert c.post(f"/api/documentos-enviados/{did}/reprocessar").status_code == 202 and proc.reprocessados == [did]


def test_documento_de_outro_usuario_404(api, db_mini):  # Review Focus 5
    cliente, _, _ = api
    c = cliente()
    cid = c.post("/api/conversas", json={}).json()["id"]
    did = _enviar(c, cid, pdf_com_textos([LONGO])).json()["id"]
    criar_usuario(db_mini, "outro@x.br", "Outro", SENHA)
    o = cliente(email="outro@x.br")
    assert o.get(f"/api/documentos-enviados/{did}").status_code == 404
    assert o.delete(f"/api/documentos-enviados/{did}").status_code == 404
    assert o.post(f"/api/conversas/{cid}/documentos", files={"arquivo": ("a.pdf", pdf_com_textos([LONGO]), "application/pdf")}).status_code == 404


def test_apagar_remove_arquivo_e_paginas(api, db_mini):
    cliente, _, pasta = api
    c = cliente()
    cid = c.post("/api/conversas", json={}).json()["id"]
    did = _enviar(c, cid, pdf_com_textos([LONGO])).json()["id"]
    gravar_paginas(db_mini, did, [Pagina(1, "texto", "texto")], None)
    assert c.delete(f"/api/documentos-enviados/{did}").status_code == 204
    assert not (pasta / f"{did}.pdf").exists()
    assert db_mini.execute("select count(*) n from paginas_documento").fetchone()["n"] == 0
    assert db_mini.execute("select acao from auditoria order by id desc limit 1").fetchone()["acao"] == "documento_apagado"


def test_pergunta_com_documento_usa_ferramentas_do_processo(api, db_mini):
    cliente, _, _ = api
    c0 = cliente()
    cid = c0.post("/api/conversas", json={}).json()["id"]
    did = _enviar(c0, cid, pdf_com_textos([LONGO] * 2)).json()["id"]
    gravar_paginas(db_mini, did, [Pagina(1, "Contrato nº 12/2025.", "texto"), Pagina(2, "ART do engenheiro.", "texto")], None)
    db_mini.execute("update documentos_enviados set status='pronto', paginas_processadas=2 where id=%s", (did,))
    db_mini.commit()
    roteiro = [[PedidoFerramenta(ChamadaFerramenta("ler_paginas", {"documento_id": did, "inicio": 2, "fim": 2})), FimModelo()],
               [TextoParcial("A ART está nas fls. 2."), FimModelo()]]
    c = cliente(roteiro)
    ev = _eventos(_perguntar(c, cid, "onde está a ART?"))
    assert ("ferramenta", {"nome": "ler_paginas", "args": {"documento_id": did, "inicio": 2, "fim": 2}, "tipo": "ferramenta"}) in ev
    fim = ev[-1][1]
    assert fim["completa"] and {"documento_id": did, "nome": "processo.pdf", "pagina": 2} in fim["citacoes"] and fim["avisos"] == []


def test_apagar_conversa_apaga_os_documentos_dela(api, db_mini):  # revisão final #6 (LGPD)
    cliente, _, pasta = api
    c = cliente()
    cid = c.post("/api/conversas", json={}).json()["id"]
    did = _enviar(c, cid, pdf_com_textos([LONGO])).json()["id"]
    gravar_paginas(db_mini, did, [Pagina(1, "texto", "texto")], None)
    assert c.delete(f"/api/conversas/{cid}").status_code == 204
    assert not (pasta / f"{did}.pdf").exists()
    db_mini.rollback()
    assert db_mini.execute("select count(*) n from documentos_enviados").fetchone()["n"] == 0
    assert db_mini.execute("select count(*) n from paginas_documento").fetchone()["n"] == 0
