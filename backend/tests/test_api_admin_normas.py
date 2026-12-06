"""API de envio, conferência e aprovação de normas (administração)."""

import json
import os

import pytest
from fastapi.testclient import TestClient

from seinfra.admin.normas import FilaNormas
from seinfra.busca.embeddings import FakeEmbedder
from seinfra.config import Settings
from seinfra.db.conn import connect
from seinfra.web.app import criar_app
from seinfra.web.auth import criar_usuario
from tests.pdfs import docx_com_paragrafos, pdf_com_textos, pdf_sem_texto

SENHA = "senha-correta-1"
PDF_OK = pdf_com_textos(["Art. 1º Fica instituído o controle de medições.\n\nArt. 2º Esta Instrução entra em vigor."])
FICHA = {"id": "in-9-2026-tcmpa", "titulo": "Instrução Normativa nº 9/2026/TCMPA", "tipo": "Instrução Normativa",
         "numero": "9", "ano": 2026, "orgao": "TCM-PA", "situacao": "vigente", "apelidos": ["IN 9"]}
ROTAS = [("get", "/api/admin/normas"), ("get", "/api/admin/normas/x"), ("post", "/api/admin/normas/x/aprovar"),
         ("delete", "/api/admin/normas/x"), ("get", "/api/admin/normas/x/markdown"),
         ("get", "/api/admin/normas/sugerir-id?tipo=Lei&numero=1&ano=2020")]


class FilaSincrona(FilaNormas):
    """Roda cada passo na hora, para o teste não depender de thread."""

    def iniciar(self):
        pass

    def parar(self):
        pass

    def enfileirar(self, norma_id):
        self.processar(norma_id)


@pytest.fixture
def app_(db_mini, tmp_path):
    s = Settings()
    s.database_url = os.environ["SEINFRA_TEST_DATABASE_URL"]
    s.cookie_seguro = False
    s.uploads_dir = tmp_path
    criar_usuario(db_mini, "admin@seinfra.br", "Admin", SENHA, admin=True)
    criar_usuario(db_mini, "comum@seinfra.br", "Comum", SENHA)
    fila = FilaSincrona(lambda: connect(s.database_url), tmp_path, lambda: None, FakeEmbedder())
    app = criar_app(s, fabrica_agente=lambda conn: None, fila_normas=fila)
    app.state.settings_teste = s
    return app


def entrar(app_, email):
    c = TestClient(app_)
    assert c.post("/api/login", json={"email": email, "senha": SENHA}).status_code == 200
    return c


def enviar(c, pdf=PDF_OK, ficha=FICHA, nome="in.pdf"):
    return c.post("/api/admin/normas", files={"arquivo": (nome, pdf, "application/pdf")},
                  data={"ficha": json.dumps(ficha)})


def contar(db):
    db.rollback()
    return db.execute("SELECT count(*) c FROM normas_enviadas").fetchone()["c"]


def test_usuario_comum_403_e_nada_gravado(db_mini, app_):
    c = entrar(app_, "comum@seinfra.br")
    assert enviar(c).status_code == 403
    for metodo, rota in ROTAS:
        assert getattr(c, metodo)(rota).status_code == 403, rota
    assert contar(db_mini) == 0
    assert TestClient(app_).get("/api/admin/normas").status_code == 401


def test_fluxo_enviar_conferir_aprovar(db_mini, app_):
    c = entrar(app_, "admin@seinfra.br")
    r = enviar(c)
    assert r.status_code == 201, r.text
    assert "markdown" not in r.json()
    d = c.get("/api/admin/normas/in-9-2026-tcmpa").json()
    assert d["status"] == "aguardando_aprovacao" and d["relatorio"]["n_artigos"] == 2 and "markdown" not in d
    assert any(x["rotulo"].startswith("Art. 1") for x in d["dispositivos"])
    assert [n["id"] for n in c.get("/api/admin/normas").json()] == ["in-9-2026-tcmpa"]
    assert c.post("/api/admin/normas/in-9-2026-tcmpa/aprovar").status_code == 202
    assert c.get("/api/admin/normas/in-9-2026-tcmpa").json()["status"] == "aprovada"
    n = c.get("/api/normas/in-9-2026-tcmpa")
    assert n.status_code == 200 and len([x for x in n.json()["dispositivos"] if x["artigo"]]) == 2
    comum = entrar(app_, "comum@seinfra.br")
    o = comum.get("/api/normas/in-9-2026-tcmpa/original")
    assert o.status_code == 200 and o.headers["content-type"] == "application/pdf" and o.content == PDF_OK
    assert comum.get("/api/normas/lei-14133-2021/original").status_code == 404
    db_mini.rollback()
    acoes = {l["acao"] for l in db_mini.execute("SELECT acao FROM auditoria").fetchall()}
    assert {"norma_enviada", "norma_aprovada"} <= acoes


def test_id_em_uso_409(app_):
    c = entrar(app_, "admin@seinfra.br")
    r = enviar(c, ficha={**FICHA, "id": "lei-14133-2021"})
    assert r.status_code == 409 and r.json()["detail"] == "Já existe uma norma com este identificador."
    assert enviar(c).status_code == 201
    assert enviar(c).status_code == 409


@pytest.mark.parametrize("ficha", [{**FICHA, "id": "IN 9/2026"}, {**FICHA, "orgao": "Marte"}, {"id": "x"}])
def test_ficha_invalida_422(db_mini, app_, ficha):
    c = entrar(app_, "admin@seinfra.br")
    r = enviar(c, ficha=ficha)
    assert r.status_code == 422 and r.json()["detail"] == "Confira os campos da ficha."
    assert contar(db_mini) == 0


def test_ficha_que_nao_e_json_422(app_):
    c = entrar(app_, "admin@seinfra.br")
    r = c.post("/api/admin/normas", files={"arquivo": ("in.pdf", PDF_OK, "application/pdf")}, data={"ficha": "{"})
    assert r.status_code == 422 and r.json()["detail"] == "Confira os campos da ficha."


def test_pdf_acima_do_limite_413(db_mini, app_):
    app_.state.settings_teste.max_upload_mb = 1
    c = entrar(app_, "admin@seinfra.br")
    assert enviar(c, pdf=PDF_OK + b"0" * (2**20)).status_code == 413
    assert contar(db_mini) == 0


def test_docx_e_lixo_422(db_mini, app_):
    c = entrar(app_, "admin@seinfra.br")
    r = enviar(c, pdf=docx_com_paragrafos(["Art. 1º Teste."]), nome="in.docx")
    assert r.status_code == 422 and "PDF" in r.json()["detail"]
    assert enviar(c, pdf=b"%PDF-lixo").status_code == 422
    assert contar(db_mini) == 0


def test_aprovar_sem_artigos_409_e_descartar(db_mini, app_, tmp_path):
    c = entrar(app_, "admin@seinfra.br")
    assert enviar(c, pdf=pdf_sem_texto()).status_code == 201
    r = c.post("/api/admin/normas/in-9-2026-tcmpa/aprovar")
    assert r.status_code == 409 and "não encontrou artigos" in r.json()["detail"]
    assert c.delete("/api/admin/normas/in-9-2026-tcmpa").status_code == 204
    assert contar(db_mini) == 0 and not (tmp_path / "normas" / "in-9-2026-tcmpa.pdf").exists()
    assert c.get("/api/admin/normas/in-9-2026-tcmpa").status_code == 404
    assert c.post("/api/admin/normas/in-9-2026-tcmpa/aprovar").status_code == 404


def test_descartar_aprovada_409(app_):
    c = entrar(app_, "admin@seinfra.br")
    enviar(c)
    c.post("/api/admin/normas/in-9-2026-tcmpa/aprovar")
    r = c.delete("/api/admin/normas/in-9-2026-tcmpa")
    assert r.status_code == 409 and r.json()["detail"] == "Uma norma aprovada não pode ser descartada."
    r = c.post("/api/admin/normas/in-9-2026-tcmpa/aprovar")
    assert r.status_code == 409 and r.json()["detail"] == "Esta norma não pode ser aprovada agora."


def test_markdown_download(app_):
    c = entrar(app_, "admin@seinfra.br")
    enviar(c)
    r = c.get("/api/admin/normas/in-9-2026-tcmpa/markdown")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/markdown")
    assert 'filename="in-9-2026-tcmpa.md"' in r.headers["content-disposition"]
    assert r.text.startswith("---\nid: in-9-2026-tcmpa\n") and "Art. 2º" in r.text


def test_sugerir_id(app_):
    c = entrar(app_, "admin@seinfra.br")
    r = c.get("/api/admin/normas/sugerir-id", params={"tipo": "Instrução Normativa", "numero": "22/2021", "ano": 2021})
    assert r.json() == {"id": "instrucao-normativa-22-2021"}
