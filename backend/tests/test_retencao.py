import os

from typer.testing import CliRunner

from seinfra.agente.ferramentas import ContextoFerramentas, executar_ferramenta
from seinfra.agente.harness import HARNESS_PADRAO, carregar_harness
from seinfra.busca.embeddings import FakeEmbedder
from seinfra.processos.extracao import Pagina
from seinfra.processos.indice import gravar_paginas
from seinfra.processos.retencao import apagar_expirados
from seinfra.web.repositorio import adicionar_mensagem, documentos_da_conversa
from tests.conftest import criar_documento


def _vencido(db, pasta):
    uid, did, cid = criar_documento(db, paginas_total=1, status="pronto")
    (pasta / f"{did}.pdf").write_bytes(b"%PDF-1.4")
    gravar_paginas(db, did, [Pagina(1, "texto", "texto")], None)
    db.execute("update documentos_enviados set expira_em = now() - interval '1 day', sumario='[]' where id=%s", (did,))
    adicionar_mensagem(db, cid, "usuario", "pergunta sobre o processo")
    db.commit()
    return uid, did, cid


def test_expira_apaga_arquivo_e_paginas_mas_mantem_conversa(db, tmp_path):
    uid, did, cid = _vencido(db, tmp_path)
    assert apagar_expirados(db, tmp_path) == 1
    d = db.execute("select status, sumario, nome_original from documentos_enviados where id=%s", (did,)).fetchone()
    assert (d["status"], d["sumario"], d["nome_original"]) == ("expirado", None, "processo.pdf")
    assert not (tmp_path / f"{did}.pdf").exists()
    assert db.execute("select count(*) n from paginas_documento").fetchone()["n"] == 0
    assert db.execute("select count(*) n from mensagens where conversa_id=%s", (cid,)).fetchone()["n"] == 1
    assert db.execute("select acao from auditoria where acao='documento_expirado'").fetchone()
    assert apagar_expirados(db, tmp_path) == 0  # idempotente


def test_nao_mexe_nos_validos(db, tmp_path):
    _, did, _ = criar_documento(db, paginas_total=1, status="pronto")
    (tmp_path / f"{did}.pdf").write_bytes(b"%PDF-1.4")
    assert apagar_expirados(db, tmp_path) == 0 and (tmp_path / f"{did}.pdf").exists()


def test_ferramenta_apos_expiracao(db, tmp_path):  # Review Focus 5
    uid, did, cid = _vencido(db, tmp_path)
    apagar_expirados(db, tmp_path)
    ctx = ContextoFerramentas(db, FakeEmbedder(), carregar_harness(HARNESS_PADRAO),
                              documentos_conversa=documentos_da_conversa(db, uid, cid))
    r = executar_ferramenta("ler_paginas", {"documento_id": did, "inicio": 1, "fim": 1}, ctx)
    assert r == {"erro": "O documento processo.pdf expirou e foi apagado (retenção de 90 dias)."}


def test_cli_limpar_expirados(db, tmp_path, monkeypatch):
    from seinfra.admin_cli import app

    _vencido(db, tmp_path)
    monkeypatch.setenv("SEINFRA_DATABASE_URL", os.environ["SEINFRA_TEST_DATABASE_URL"])
    monkeypatch.setenv("SEINFRA_UPLOADS_DIR", str(tmp_path))
    r = CliRunner().invoke(app, ["limpar-expirados"])
    assert r.exit_code == 0, r.output
    assert "1 documento(s) expirado(s) apagado(s)" in r.output


def test_processador_limpa_periodicamente(db, tmp_path):
    import time

    from seinfra.config import Settings
    from seinfra.db.conn import connect
    from seinfra.processos.processador import Processador

    _, did, _ = _vencido(db, tmp_path)
    s = Settings()
    s.uploads_dir = tmp_path
    p = Processador(lambda: connect(os.environ["SEINFRA_TEST_DATABASE_URL"]), s, lambda: None, FakeEmbedder(), None, "m",
                    intervalo_limpeza_s=0.2)
    p.iniciar()
    try:
        for _ in range(30):
            db.rollback()
            if db.execute("select status from documentos_enviados where id=%s", (did,)).fetchone()["status"] == "expirado":
                break
            time.sleep(0.1)
        assert db.execute("select status from documentos_enviados where id=%s", (did,)).fetchone()["status"] == "expirado"
    finally:
        p.parar()
