import io
import json
import os

import pytest
from docx import Document
from fastapi.testclient import TestClient

from seinfra.agente.agente import Agente
from seinfra.agente.harness import HARNESS_PADRAO, carregar_harness
from seinfra.agente.llm import ChamadaFerramenta, ErroModelo, FimModelo, ModeloFalso, PedidoFerramenta, TextoParcial
from seinfra.busca.embeddings import FakeEmbedder
from seinfra.config import Settings
from seinfra.web.app import criar_app
from seinfra.web.auth import criar_usuario

SENHA = "senha-correta-1"
PERGUNTA = "qual o limite do aditivo de obra?"


def _pedir(nome, **args):
    return [PedidoFerramenta(ChamadaFerramenta(nome, args, id="x")), FimModelo()]


ROTEIRO_125 = [_pedir("ler_dispositivo", norma_id="lei-14133-2021", artigo="125"),
               [TextoParcial("O limite é 25%, art. 125 da Lei 14.133."), FimModelo()]]


@pytest.fixture
def settings_teste():
    s = Settings()
    s.database_url = os.environ["SEINFRA_TEST_DATABASE_URL"]
    s.cookie_seguro = False
    return s


@pytest.fixture
def cliente_com(db_mini, settings_teste):
    criar_usuario(db_mini, "servidor@seinfra.br", "Servidor", SENHA)

    def fabrica(roteiro, logar=True):
        modelo = ModeloFalso(roteiro)
        app = criar_app(settings_teste, fabrica_agente=lambda conn: Agente(
            modelo, carregar_harness(HARNESS_PADRAO), conn, FakeEmbedder(), settings_teste))
        c = TestClient(app)
        if logar:
            assert c.post("/api/login", json={"email": "servidor@seinfra.br", "senha": SENHA}).status_code == 200
        return c
    return fabrica


def _perguntar(c, cid, texto=PERGUNTA, modo=None):
    with c.stream("POST", f"/api/conversas/{cid}/mensagens", json={"texto": texto, "modo": modo}) as r:
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
        return "".join(r.iter_text())


def _eventos(corpo):
    ev = []
    for bloco in corpo.strip().split("\n\n"):
        linhas = dict(l.split(": ", 1) for l in bloco.splitlines())
        ev.append((linhas["event"], json.loads(linhas["data"])))
    return ev


def test_saude_e_rotas_protegidas(cliente_com):
    c = cliente_com([], logar=False)
    assert c.get("/api/saude").json() == {"ok": True}
    r = c.get("/api/conversas")
    assert r.status_code == 401 and r.json()["detail"] == "Faça login."


def test_login_errado_e_cookie_http_only(cliente_com):
    c = cliente_com([], logar=False)
    r = c.post("/api/login", json={"email": "servidor@seinfra.br", "senha": "errada-errada"})
    assert r.status_code == 401 and r.json()["detail"] == "E-mail ou senha incorretos."
    r = c.post("/api/login", json={"email": "servidor@seinfra.br", "senha": SENHA})
    assert r.status_code == 200 and "httponly" in r.headers["set-cookie"].lower()
    assert c.get("/api/me").json()["email"] == "servidor@seinfra.br"
    assert c.post("/api/logout").status_code == 204 and c.get("/api/me").status_code == 401


def test_login_bloqueia_apos_5_falhas(cliente_com):
    c = cliente_com([], logar=False)
    for _ in range(5):
        assert c.post("/api/login", json={"email": "servidor@seinfra.br", "senha": "errada-errada"}).status_code == 401
    r = c.post("/api/login", json={"email": "servidor@seinfra.br", "senha": SENHA})
    assert r.status_code == 429 and r.json()["detail"] == "Muitas tentativas. Aguarde 15 minutos."


def test_fluxo_de_pergunta_com_sse_e_persistencia(cliente_com):
    c = cliente_com(ROTEIRO_125)
    cid = c.post("/api/conversas", json={}).json()["id"]
    ev = _eventos(_perguntar(c, cid))
    tipos = [t for t, _ in ev]
    assert "ferramenta" in tipos and "texto" in tipos and tipos[-1] == "fim" and ev[-1][1]["completa"] is True
    conv = c.get(f"/api/conversas/{cid}").json()
    assert [m["papel"] for m in conv["mensagens"]] == ["usuario", "assistente"]
    assert conv["mensagens"][1]["citacoes"][0]["artigo"] == "125"
    assert conv["titulo"] == PERGUNTA  # título vira a primeira pergunta (até 60 caracteres)
    assert [x["id"] for x in c.get("/api/conversas").json()] == [cid]


def test_historico_vai_para_o_agente_na_segunda_pergunta(cliente_com):
    roteiro = ROTEIRO_125 + [[TextoParcial("Sim."), FimModelo()]]
    c = cliente_com(roteiro)
    cid = c.post("/api/conversas", json={}).json()["id"]
    _perguntar(c, cid)
    _perguntar(c, cid, "e para supressões?")
    msgs = c.get(f"/api/conversas/{cid}").json()["mensagens"]
    assert [m["papel"] for m in msgs] == ["usuario", "assistente", "usuario", "assistente"]


def test_resposta_incompleta_nao_e_gravada(cliente_com):
    c = cliente_com([[TextoParcial("Começo"), ErroModelo("O Gemini não respondeu. Tente de novo.", True)]])
    cid = c.post("/api/conversas", json={}).json()["id"]
    ev = _eventos(_perguntar(c, cid))
    assert ("erro", {"mensagem": "O Gemini não respondeu. Tente de novo.", "temporario": True, "tipo": "erro"}) in ev
    assert [m["papel"] for m in c.get(f"/api/conversas/{cid}").json()["mensagens"]] == ["usuario"]


def test_conversa_e_documento_de_outro_usuario_dao_404(cliente_com, db_mini):
    c = cliente_com([])
    outro = criar_usuario(db_mini, "outro@x.br", "Outro", SENHA)
    cid = db_mini.execute("insert into conversas (usuario_id, titulo) values (%s,'alheia') returning id", (outro,)).fetchone()["id"]
    did = db_mini.execute("insert into documentos_gerados (usuario_id, tipo, titulo, conteudo) values (%s,'parecer','x','\\x00') returning id",
                          (outro,)).fetchone()["id"]
    db_mini.commit()
    assert c.get(f"/api/conversas/{cid}").status_code == 404
    assert c.delete(f"/api/conversas/{cid}").status_code == 404
    assert c.post(f"/api/conversas/{cid}/mensagens", json={"texto": "x"}).status_code == 404
    assert c.get(f"/api/documentos/{did}").status_code == 404
    assert cid not in [x["id"] for x in c.get("/api/conversas").json()]


def test_documento_gerado_e_baixado(cliente_com):
    roteiro = [_pedir("gerar_documento", tipo="parecer", titulo="Aditivo 2", conteudo_markdown="## Ementa\nRegular."),
               [TextoParcial("Minuta gerada."), FimModelo()]]
    c = cliente_com(roteiro)
    cid = c.post("/api/conversas", json={}).json()["id"]
    ev = _eventos(_perguntar(c, cid, "gere o parecer em word", modo="parecer"))
    [doc] = [d for t, d in ev if t == "documento"]
    assert doc["tipo"] == "parecer" and doc["titulo"] == "Aditivo 2"
    r = c.get(doc["url"])
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    assert any("PARECER Nº" in p.text for p in Document(io.BytesIO(r.content)).paragraphs)


def test_auditoria_sem_texto_da_pergunta(cliente_com, db_mini):
    c = cliente_com(ROTEIRO_125)
    cid = c.post("/api/conversas", json={}).json()["id"]
    _perguntar(c, cid)
    linhas = db_mini.execute("select acao, normas_citadas, detalhe from auditoria order by id").fetchall()
    assert [l["acao"] for l in linhas] == ["login_ok", "pergunta"]
    assert linhas[1]["normas_citadas"] == ["lei-14133-2021"] and linhas[1]["detalhe"]["completa"] is True
    assert PERGUNTA not in json.dumps([dict(l) for l in linhas], default=str)
    assert linhas[1]["detalhe"]["provedor"] == "gemini" and linhas[1]["detalhe"]["modelo"]


def test_apagar_conversa(cliente_com, db_mini):
    c = cliente_com([])
    cid = c.post("/api/conversas", json={"titulo": "Teste"}).json()["id"]
    assert c.delete(f"/api/conversas/{cid}").status_code == 204 and c.get(f"/api/conversas/{cid}").status_code == 404
    assert db_mini.execute("select acao from auditoria order by id desc limit 1").fetchone()["acao"] == "conversa_apagada"


def test_normas_e_dispositivo(cliente_com):
    c = cliente_com([])
    assert {n["id"] for n in c.get("/api/normas", params={"orgao": "TCM-PA"}).json()} == {"in-22-2021-tcmpa"}
    r = c.get("/api/normas/lei-14133-2021/dispositivos/125")
    assert r.status_code == 200 and r.json()[0]["texto"].startswith("Art. 125.")
    assert c.get("/api/normas/lei-14133-2021/dispositivos/999").status_code == 404


def test_mensagem_vazia_recusada(cliente_com):
    c = cliente_com([])
    cid = c.post("/api/conversas", json={}).json()["id"]
    assert c.post(f"/api/conversas/{cid}/mensagens", json={"texto": "   "}).status_code == 422


def test_modo_invalido_recusado_antes_de_gravar(cliente_com):  # revisão final I3
    c = cliente_com([])
    cid = c.post("/api/conversas", json={}).json()["id"]
    assert c.post(f"/api/conversas/{cid}/mensagens", json={"texto": "oi", "modo": "xyz"}).status_code == 422
    conv = c.get(f"/api/conversas/{cid}").json()
    assert conv["mensagens"] == [] and conv["titulo"] == "Nova conversa"


def test_erro_inesperado_no_fluxo_termina_com_erro_e_fim(cliente_com):  # revisão final I3
    c = cliente_com([[RuntimeError("falha qualquer")]])
    cid = c.post("/api/conversas", json={}).json()["id"]
    ev = _eventos(_perguntar(c, cid))
    assert ev[-2][0] == "erro" and ev[-2][1]["mensagem"] == "Erro interno ao gerar a resposta. Tente de novo."
    assert ev[-1][0] == "fim" and ev[-1][1]["completa"] is False


def test_conversa_continua_utilizavel_depois_de_erro(cliente_com):  # Review Focus 3
    roteiro = [[ErroModelo("O Gemini não respondeu. Tente de novo.", True)]] + ROTEIRO_125
    c = cliente_com(roteiro)
    cid = c.post("/api/conversas", json={}).json()["id"]
    _perguntar(c, cid)
    ev = _eventos(_perguntar(c, cid))
    assert ev[-1][1]["completa"] is True


def test_documento_com_caractere_de_controle_e_avisos_no_evento(cliente_com):  # revisão final I3 / C2
    md = "## Ementa\nRegular\x01. Nos termos do art. 999 da Lei 14.133."
    roteiro = [_pedir("gerar_documento", tipo="parecer", titulo="T\x02", conteudo_markdown=md),
               [TextoParcial("Segue a minuta."), FimModelo()]]
    c = cliente_com(roteiro)
    cid = c.post("/api/conversas", json={}).json()["id"]
    ev = _eventos(_perguntar(c, cid, "gere o parecer", modo="parecer"))
    [doc] = [d for t, d in ev if t == "documento"]
    assert any("art. 999" in a for a in doc["avisos"]) and ev[-1][1]["completa"] is True
    assert c.get(doc["url"]).status_code == 200


def test_app_nao_sobe_sem_a_chave_do_provedor(settings_teste, monkeypatch):
    from seinfra.agente.provedores import ConfiguracaoInvalida
    settings_teste.provedor = "claude"
    settings_teste.anthropic_api_key = None
    settings_teste.gemini_api_key = "via-proxy"
    with pytest.raises(ConfiguracaoInvalida, match="ANTHROPIC_API_KEY"):
        criar_app(settings_teste)


def test_app_nao_sobe_com_outro_modelo(db_mini, settings_teste):
    from seinfra.busca.identidade import IdentidadeDiferente
    settings_teste.embed_dim = 1024
    settings_teste.gemini_api_key = "via-proxy"
    with pytest.raises(IdentidadeDiferente, match="Rode `seinfra-corpus reindexar`"):
        criar_app(settings_teste)
