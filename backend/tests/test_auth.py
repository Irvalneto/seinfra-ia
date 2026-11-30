import hashlib
import os

import pytest
from typer.testing import CliRunner

from seinfra.web.auth import (MuitasTentativas, abrir_sessao, autenticar, criar_usuario, fechar_sessao,
                              usuario_da_sessao)

SENHA = "senha-correta-1"


def test_cria_usuario_e_autentica(db):
    uid = criar_usuario(db, "Servidor@Belem.PA.gov.br", "Servidor", SENHA)
    assert autenticar(db, "servidor@belem.pa.gov.br", SENHA) == uid
    assert autenticar(db, "servidor@belem.pa.gov.br", "outra-senha-1") is None
    assert autenticar(db, "ninguem@x.br", SENHA) is None
    h = db.execute("select senha_hash from usuarios").fetchone()["senha_hash"]
    assert h.startswith("$argon2") and SENHA not in h


def test_senha_curta_recusada(db):
    with pytest.raises(ValueError, match="pelo menos 10 caracteres"):
        criar_usuario(db, "a@x.br", "A", "curta")


def test_email_repetido_recusado(db):
    criar_usuario(db, "a@x.br", "A", SENHA)
    with pytest.raises(ValueError, match="já existe"):
        criar_usuario(db, "A@x.br", "B", SENHA)


def test_cinco_falhas_bloqueiam_por_15_minutos(db):
    criar_usuario(db, "a@x.br", "A", SENHA)
    for _ in range(5):
        assert autenticar(db, "a@x.br", "errada-errada") is None
    with pytest.raises(MuitasTentativas):
        autenticar(db, "a@x.br", SENHA)
    db.execute("update tentativas_login set quando = now() - interval '16 minutes'")
    db.commit()
    assert autenticar(db, "a@x.br", SENHA) is not None


def test_sessao_valida_expirada_forjada_e_fechada(db):
    uid = criar_usuario(db, "a@x.br", "A", SENHA)
    token = abrir_sessao(db, uid, horas=12)
    assert usuario_da_sessao(db, token)["email"] == "a@x.br"
    assert db.execute("select token_hash from sessoes").fetchone()["token_hash"] == hashlib.sha256(token.encode()).hexdigest()
    assert usuario_da_sessao(db, "token-forjado") is None and usuario_da_sessao(db, None) is None
    vencido = abrir_sessao(db, uid, horas=0)
    assert usuario_da_sessao(db, vencido) is None
    fechar_sessao(db, token)
    assert usuario_da_sessao(db, token) is None


def test_cli_criar_usuario(db, monkeypatch):
    from seinfra.admin_cli import app

    monkeypatch.setenv("SEINFRA_DATABASE_URL", os.environ["SEINFRA_TEST_DATABASE_URL"])
    r = CliRunner().invoke(app, ["criar-usuario", "--email", "b@x.br", "--nome", "B"], input=f"{SENHA}\n{SENHA}\n")
    assert r.exit_code == 0, r.output
    assert "Usuário criado" in r.output and autenticar(db, "b@x.br", SENHA) is not None
