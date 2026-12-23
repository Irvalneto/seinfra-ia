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
