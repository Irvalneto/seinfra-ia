from fastapi.testclient import TestClient

from seinfra.processos.extracao import Pagina
from seinfra.processos.indice import gravar_paginas
from tests.test_api_documentos import LONGO, _enviar, api  # noqa: F401 — fixture reutilizada
from tests.pdfs import pdf_com_textos


def test_norma_com_lista_de_dispositivos(api):
    cliente, _, _ = api
    r = cliente().get("/api/normas/lei-14133-2021")
    assert r.status_code == 200
    n = r.json()
    assert n["titulo"] == "Lei nº 14.133, de 1º de abril de 2021" and n["fonte_url"] == "https://x"
    assert n["situacao"] == "vigente" and "ementa" in n
    rotulos = [d["rotulo"] for d in n["dispositivos"]]
    assert rotulos[0] == "Art. 6" and len(rotulos) == len(set(rotulos))
    assert [d["artigo"] for d in n["dispositivos"]] == ["6", "125"]


def test_norma_inexistente_404(api):
    cliente, _, _ = api
    r = cliente().get("/api/normas/nao-existe")
    assert r.status_code == 404 and r.json()["detail"] == "Norma não encontrada."


def _doc_com_paginas(c, db):
    cid = c.post("/api/conversas", json={}).json()["id"]
    did = _enviar(c, cid, pdf_com_textos([LONGO] * 2)).json()["id"]
    gravar_paginas(db, did, [Pagina(1, "Folha um.", "texto"), Pagina(2, "Folha dois lida por OCR.", "ocr_gemini")], None)
    return did


def test_pagina_do_processo_do_dono(api, db_mini):
    cliente, _, _ = api
    c = cliente()
    did = _doc_com_paginas(c, db_mini)
    r = c.get(f"/api/documentos-enviados/{did}/paginas/2")
    assert r.status_code == 200
    assert r.json() == {"documento_id": did, "numero": 2, "texto": "Folha dois lida por OCR.", "origem": "ocr_gemini"}
    r = c.get(f"/api/documentos-enviados/{did}/paginas/9")
    assert r.status_code == 404 and r.json()["detail"] == "Página não encontrada."


def test_pagina_de_outro_usuario_404(api, db_mini):
    from seinfra.web.auth import criar_usuario

    cliente, _, _ = api
    did = _doc_com_paginas(cliente(), db_mini)
    criar_usuario(db_mini, "outro@seinfra.br", "Outro", "senha-correta-1")
    r = cliente(email="outro@seinfra.br").get(f"/api/documentos-enviados/{did}/paginas/1")
    assert r.status_code == 404


def test_pagina_de_documento_expirado_410(api, db_mini):
    cliente, _, _ = api
    c = cliente()
    did = _doc_com_paginas(c, db_mini)
    db_mini.execute("UPDATE documentos_enviados SET status = 'expirado' WHERE id = %s", (did,))
    db_mini.commit()
    r = c.get(f"/api/documentos-enviados/{did}/paginas/1")
    assert r.status_code == 410 and r.json()["detail"] == "O documento expirou e foi apagado."


def test_rotas_exigem_login(api):
    cliente, _, _ = api
    c = cliente()
    anon = TestClient(c.app)
    assert anon.get("/api/normas/lei-14133-2021").status_code == 401
    assert anon.get("/api/documentos-enviados/1/paginas/1").status_code == 401
