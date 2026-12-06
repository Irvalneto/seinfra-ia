"""Gestão de usuários pela administração: papéis, contas desativadas, senhas e travas do último admin."""

import os

import pytest
from fastapi.testclient import TestClient

from seinfra.config import Settings
from seinfra.db.conn import aplicar_schema
from seinfra.web.app import criar_app
from seinfra.web.auth import criar_usuario

SENHA = "senha-correta-1"
ADMIN = "admin@seinfra.br"
COMUM = "comum@seinfra.br"


@pytest.fixture
def settings_teste():
    s = Settings()
    s.database_url = os.environ["SEINFRA_TEST_DATABASE_URL"]
    s.cookie_seguro = False
    return s


@pytest.fixture
def app_(db, settings_teste):
    return criar_app(settings_teste, fabrica_agente=lambda conn: None)


@pytest.fixture
def ids(db):
    return {"admin": criar_usuario(db, ADMIN, "Admin", SENHA, admin=True),
            "comum": criar_usuario(db, COMUM, "Comum", SENHA)}


def entrar(app_, email, senha=SENHA):
    c = TestClient(app_)
    r = c.post("/api/login", json={"email": email, "senha": senha})
    assert r.status_code == 200, r.text
    return c


def test_usuario_comum_recebe_403_em_toda_rota_admin(db, app_, ids):
    c = entrar(app_, COMUM)
    antes = db.execute("SELECT count(*) n FROM usuarios").fetchone()["n"]
    assert c.get("/api/admin/usuarios").status_code == 403
    assert c.post("/api/admin/usuarios", json={"email": "x@seinfra.br", "nome": "X", "senha": SENHA}).status_code == 403
    assert c.patch(f"/api/admin/usuarios/{ids['comum']}", json={"admin": True}).status_code == 403
    assert c.post(f"/api/admin/usuarios/{ids['admin']}/senha", json={"senha": "outra-senha-123"}).status_code == 403
    db.rollback()
    assert db.execute("SELECT count(*) n FROM usuarios").fetchone()["n"] == antes
    assert db.execute("SELECT admin FROM usuarios WHERE id = %s", (ids["comum"],)).fetchone()["admin"] is False
    assert TestClient(app_).get("/api/admin/usuarios").status_code == 401


def test_me_informa_admin(app_, ids):
    assert entrar(app_, ADMIN).get("/api/me").json()["admin"] is True
    assert entrar(app_, COMUM).get("/api/me").json()["admin"] is False


def test_admin_cria_usuario_comum_por_padrao_e_sem_hash_na_resposta(app_, ids):
    c = entrar(app_, ADMIN)
    r = c.post("/api/admin/usuarios", json={"email": "Novo@Seinfra.br", "nome": "Novo", "senha": "senha-do-novo-1"})
    assert r.status_code == 201, r.text
    assert r.json()["admin"] is False and r.json()["ativo"] is True and r.json()["email"] == "novo@seinfra.br"
    lista = c.get("/api/admin/usuarios").json()
    assert {u["email"] for u in lista} == {ADMIN, COMUM, "novo@seinfra.br"}
    for corpo in (r.text, c.get("/api/admin/usuarios").text):
        assert "senha_hash" not in corpo and "senha-do-novo-1" not in corpo and "argon2" not in corpo
    assert entrar(app_, "novo@seinfra.br", "senha-do-novo-1").get("/api/me").status_code == 200


def test_criar_usuario_com_senha_curta_ou_email_repetido_422(app_, ids):
    c = entrar(app_, ADMIN)
    r = c.post("/api/admin/usuarios", json={"email": "y@seinfra.br", "nome": "Y", "senha": "curta"})
    assert r.status_code == 422 and "pelo menos" in r.json()["detail"]
    r = c.post("/api/admin/usuarios", json={"email": COMUM, "nome": "Y", "senha": SENHA})
    assert r.status_code == 422 and "já existe" in r.json()["detail"]


def test_desativar_encerra_sessao_e_bloqueia_login(app_, ids):
    b = entrar(app_, COMUM)
    assert b.get("/api/me").status_code == 200
    a = entrar(app_, ADMIN)
    r = a.patch(f"/api/admin/usuarios/{ids['comum']}", json={"ativo": False})
    assert r.status_code == 200 and r.json()["ativo"] is False
    assert b.get("/api/me").status_code == 401
    errada = TestClient(app_).post("/api/login", json={"email": COMUM, "senha": "senha-errada-99"})
    inativo = TestClient(app_).post("/api/login", json={"email": COMUM, "senha": SENHA})
    assert inativo.status_code == 401 and inativo.json() == errada.json()
    assert a.patch(f"/api/admin/usuarios/{ids['comum']}", json={"ativo": True}).status_code == 200
    assert entrar(app_, COMUM).get("/api/me").status_code == 200


def test_ultimo_admin_nao_se_rebaixa_nem_se_desativa(db, app_, ids):
    a = entrar(app_, ADMIN)
    for campos in ({"admin": False}, {"ativo": False}):
        r = a.patch(f"/api/admin/usuarios/{ids['admin']}", json=campos)
        assert r.status_code == 409, r.text
    db.rollback()
    linha = db.execute("SELECT admin, ativo FROM usuarios WHERE id = %s", (ids["admin"],)).fetchone()
    assert linha["admin"] is True and linha["ativo"] is True


def test_admin_nao_altera_a_si_mesmo_mesmo_havendo_outro_admin(app_, ids):
    a = entrar(app_, ADMIN)
    assert a.patch(f"/api/admin/usuarios/{ids['comum']}", json={"admin": True}).status_code == 200
    r = a.patch(f"/api/admin/usuarios/{ids['admin']}", json={"ativo": False})
    assert r.status_code == 409 and "própria conta" in r.json()["detail"]


def test_rebaixar_outro_admin_e_permitido_quando_sobra_admin(app_, ids):
    a = entrar(app_, ADMIN)
    assert a.patch(f"/api/admin/usuarios/{ids['comum']}", json={"admin": True}).status_code == 200
    b = entrar(app_, COMUM)
    assert b.get("/api/admin/usuarios").status_code == 200
    assert a.patch(f"/api/admin/usuarios/{ids['comum']}", json={"admin": False}).status_code == 200
    assert b.get("/api/admin/usuarios").status_code == 403


def test_nao_sobra_zero_admins_ativos(db, app_, ids):
    # B é admin desativado; A é o único admin ativo e não pode ser rebaixado por ninguém
    a = entrar(app_, ADMIN)
    assert a.patch(f"/api/admin/usuarios/{ids['comum']}", json={"admin": True}).status_code == 200
    assert a.patch(f"/api/admin/usuarios/{ids['comum']}", json={"ativo": False}).status_code == 200
    from seinfra.web.usuarios import UltimoAdmin, alterar

    with pytest.raises(UltimoAdmin):
        alterar(db, ids["comum"], ids["admin"], admin=False)
    db.rollback()
    assert db.execute("SELECT admin FROM usuarios WHERE id = %s", (ids["admin"],)).fetchone()["admin"] is True


def test_alterar_usuario_inexistente_404(app_, ids):
    a = entrar(app_, ADMIN)
    assert a.patch("/api/admin/usuarios/9999", json={"ativo": False}).status_code == 404
    assert a.post("/api/admin/usuarios/9999/senha", json={"senha": "outra-senha-123"}).status_code == 404


def test_trocar_senha_encerra_sessoes_do_alvo(app_, ids):
    b = entrar(app_, COMUM)
    a = entrar(app_, ADMIN)
    assert a.post(f"/api/admin/usuarios/{ids['comum']}/senha", json={"senha": "curta"}).status_code == 422
    assert a.post(f"/api/admin/usuarios/{ids['comum']}/senha", json={"senha": "senha-nova-do-b"}).status_code == 204
    assert b.get("/api/me").status_code == 401
    assert entrar(app_, COMUM, "senha-nova-do-b").get("/api/me").status_code == 200


def test_trocar_propria_senha_pede_a_atual_e_mantem_a_sessao_atual(app_, ids):
    outra = entrar(app_, COMUM)
    c = entrar(app_, COMUM)
    r = c.post("/api/me/senha", json={"atual": "senha-errada-99", "nova": "minha-senha-nova"})
    assert r.status_code == 422 and r.json()["detail"] == "A senha atual não confere."
    assert c.post("/api/me/senha", json={"atual": SENHA, "nova": "curta"}).status_code == 422
    assert c.post("/api/me/senha", json={"atual": SENHA, "nova": "minha-senha-nova"}).status_code == 204
    assert c.get("/api/me").status_code == 200
    assert outra.get("/api/me").status_code == 401
    assert entrar(app_, COMUM, "minha-senha-nova").get("/api/me").status_code == 200


def test_auditoria_sem_senha(db, app_, ids):
    a = entrar(app_, ADMIN)
    a.post("/api/admin/usuarios", json={"email": "z@seinfra.br", "nome": "Z", "senha": "senha-secreta-zz"})
    a.post(f"/api/admin/usuarios/{ids['comum']}/senha", json={"senha": "senha-secreta-yy"})
    a.patch(f"/api/admin/usuarios/{ids['comum']}", json={"ativo": False})
    db.rollback()
    linhas = db.execute("SELECT acao, detalhe::text d FROM auditoria").fetchall()
    acoes = {l["acao"] for l in linhas}
    assert {"usuario_criado", "senha_trocada", "usuario_alterado"} <= acoes
    assert not any("secreta" in l["d"] for l in linhas)


def test_migracao_mantem_admin_dos_usuarios_existentes(db, ids):
    db.execute("UPDATE usuarios SET admin = true WHERE id = %s", (ids["comum"],))
    db.commit()
    aplicar_schema(db)
    linha = db.execute("SELECT admin, ativo FROM usuarios WHERE id = %s", (ids["comum"],)).fetchone()
    assert linha["admin"] is True and linha["ativo"] is True
    novo = db.execute("INSERT INTO usuarios (email, nome, senha_hash) VALUES ('m@x', 'M', 'h') RETURNING admin").fetchone()
    assert novo["admin"] is False
    db.rollback()


def test_atualizacao_de_banco_antigo_deixa_so_o_primeiro_usuario_como_admin(db):
    """Antes do Plano 7 todo usuário nascia com admin = true sem que isso valesse nada; ao ganhar a coluna
    `ativo`, só o primeiro usuário (o criado na instalação) continua administrador."""
    primeiro = criar_usuario(db, "primeiro@seinfra.br", "Primeiro", SENHA, admin=True)
    segundo = criar_usuario(db, "segundo@seinfra.br", "Segundo", SENHA, admin=True)
    db.execute("ALTER TABLE usuarios DROP COLUMN ativo")  # como o banco estava antes do Plano 7
    db.execute("ALTER TABLE usuarios ALTER COLUMN admin SET DEFAULT true")
    db.commit()
    aplicar_schema(db)
    adm = {l["id"]: l["admin"] for l in db.execute("SELECT id, admin FROM usuarios").fetchall()}
    assert adm == {primeiro: True, segundo: False}
    aplicar_schema(db)  # rodar de novo não mexe em quem foi promovido depois
    db.execute("UPDATE usuarios SET admin = true WHERE id = %s", (segundo,))
    db.commit()
    aplicar_schema(db)
    assert db.execute("SELECT admin FROM usuarios WHERE id = %s", (segundo,)).fetchone()["admin"] is True
    db.rollback()
