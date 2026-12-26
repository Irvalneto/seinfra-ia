def test_schema_cria_tabelas_e_extensoes(db):
    nomes = {r["tablename"] for r in db.execute("select tablename from pg_tables where schemaname='public'")}
    assert {"normas", "dispositivos"} <= nomes
    exts = {r["extname"] for r in db.execute("select extname from pg_extension")}
    assert {"vector", "unaccent"} <= exts


def test_schema_e_idempotente(db):
    from seinfra.db.conn import aplicar_schema

    aplicar_schema(db)
    aplicar_schema(db)  # não levanta


def test_migracao_recria_tsv_antigo_com_f_normalizar(db):
    db.execute("ALTER TABLE dispositivos DROP COLUMN tsv")
    db.execute("""ALTER TABLE dispositivos ADD COLUMN tsv tsvector
                  GENERATED ALWAYS AS (to_tsvector('portuguese', f_unaccent(rotulo || ' ' || texto))) STORED""")
    db.commit()
    from seinfra.db.conn import aplicar_schema

    aplicar_schema(db)
    expr = db.execute("""SELECT pg_get_expr(d.adbin, d.adrelid) e FROM pg_attribute a
                         JOIN pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum
                         WHERE a.attrelid = 'dispositivos'::regclass AND a.attname = 'tsv'""").fetchone()["e"]
    assert "f_normalizar" in expr
    assert db.execute("SELECT count(*) n FROM pg_indexes WHERE indexname = 'dispositivos_tsv'").fetchone()["n"] == 1


TABELAS_APP = {"usuarios", "sessoes", "tentativas_login", "conversas", "mensagens", "auditoria", "documentos_gerados"}


def test_schema_cria_tabelas_da_aplicacao(db):
    nomes = {r["tablename"] for r in db.execute("select tablename from pg_tables where schemaname='public'")}
    assert TABELAS_APP <= nomes


def test_mensagem_papel_invalido_falha(db):
    import psycopg
    import pytest

    uid = db.execute("insert into usuarios (email, nome, senha_hash) values ('a@x.br','A','h') returning id").fetchone()["id"]
    cid = db.execute("insert into conversas (usuario_id, titulo) values (%s,'t') returning id", (uid,)).fetchone()["id"]
    with pytest.raises(psycopg.errors.CheckViolation):
        db.execute("insert into mensagens (conversa_id, papel, conteudo) values (%s,'sistema','x')", (cid,))


def test_settings_modelos_e_sessao(monkeypatch):
    from seinfra.config import Settings

    monkeypatch.setenv("SEINFRA_GEMINI_CHAT_MODEL", "gemini-x")
    s = Settings()
    assert s.chat_model == "gemini-x" and s.parecer_model == "gemini-3.8-flash"
    assert s.sessao_horas == 12 and s.cookie_seguro is True


def test_schema_documentos_enviados(db):
    import psycopg
    import pytest

    from seinfra.config import Settings

    nomes = {r["tablename"] for r in db.execute("select tablename from pg_tables where schemaname='public'")}
    assert {"documentos_enviados", "paginas_documento"} <= nomes
    uid = db.execute("insert into usuarios (email, nome, senha_hash) values ('d@x.br','D','h') returning id").fetchone()["id"]
    with pytest.raises(psycopg.errors.CheckViolation):
        db.execute("""insert into documentos_enviados (usuario_id, nome_original, tipo, tamanho_bytes, sha256, status, expira_em)
                      values (%s, 'a.pdf', 'pdf', 1, 'h', 'invalido', now())""", (uid,))
    s = Settings()
    assert s.retencao_dias == 90 and s.ocr == "gemini" and s.max_upload_mb == 200 and s.max_paginas == 2000
    assert s.uploads_dir.name == "uploads"


def _pagina(db, origem):
    uid = db.execute("insert into usuarios (email, nome, senha_hash) values (%s,'O','h') returning id",
                     (f"{origem}@x.br",)).fetchone()["id"]
    did = db.execute("""insert into documentos_enviados (usuario_id, nome_original, tipo, tamanho_bytes, sha256, status, expira_em)
                        values (%s, 'a.pdf', 'pdf', 1, 'h', 'pronto', now()) returning id""", (uid,)).fetchone()["id"]
    db.execute("insert into paginas_documento (documento_id, numero, texto, origem) values (%s, 1, 't', %s)", (did, origem))


def test_schema_aceita_ocr_claude_e_e_idempotente(db):
    import psycopg
    import pytest

    from seinfra.db.conn import aplicar_schema
    aplicar_schema(db)
    aplicar_schema(db)
    _pagina(db, "ocr_claude")
    with pytest.raises(psycopg.errors.CheckViolation):
        _pagina(db, "xyz")


def test_schema_migra_check_antigo(db):
    from seinfra.db.conn import aplicar_schema
    db.execute("ALTER TABLE paginas_documento DROP CONSTRAINT paginas_documento_origem_check")
    db.execute("""ALTER TABLE paginas_documento ADD CONSTRAINT paginas_documento_origem_check
                  CHECK (origem IN ('texto', 'ocr_gemini', 'ocr_tesseract', 'pendente_ocr', 'vazia'))""")
    aplicar_schema(db)
    _pagina(db, "ocr_claude")


def test_origem_ocr_omniroute_aceita(db):
    from seinfra.db.conn import aplicar_schema
    aplicar_schema(db)
    _pagina(db, "ocr_omniroute")


def test_migracao_da_origem_e_idempotente(db):
    from seinfra.db.conn import aplicar_schema
    aplicar_schema(db)
    aplicar_schema(db)
    _pagina(db, "ocr_omniroute")


def test_migracao_de_banco_com_ocr_claude_sem_omniroute(db):
    from seinfra.db.conn import aplicar_schema
    db.execute("ALTER TABLE paginas_documento DROP CONSTRAINT paginas_documento_origem_check")
    db.execute("""ALTER TABLE paginas_documento ADD CONSTRAINT paginas_documento_origem_check
                  CHECK (origem IN ('texto', 'ocr_gemini', 'ocr_tesseract', 'ocr_claude', 'pendente_ocr', 'vazia'))""")
    aplicar_schema(db)
    _pagina(db, "ocr_omniroute")
