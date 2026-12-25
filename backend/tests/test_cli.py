import os

from typer.testing import CliRunner

from seinfra.cli import app

runner = CliRunner()


def _manifesto(corpus, corpo_entrada: str):
    (corpus / "_entrada").mkdir(parents=True)
    (corpus / "_entrada" / "lei.md").write_text(corpo_entrada, encoding="utf-8")
    (corpus / "manifesto.yaml").write_text(
        """
- id: lei-8496-2006
  titulo: Lei nº 8.496, de 4 de janeiro de 2006
  tipo: Lei
  numero: "8496"
  ano: 2006
  orgao: Belém
  ementa: Institui o Sistema de Controle Interno.
  situacao: vigente
  destino: belem/lei-8496-2006.md
  fonte: {tipo: arquivo_local, caminho: lei.md}
""",
        encoding="utf-8",
    )


def test_cli_montar_sai_1_com_norma_sem_artigos(tmp_path):
    _manifesto(tmp_path, "Texto sem nenhum artigo.")
    r = runner.invoke(app, ["montar", "--corpus", str(tmp_path)])
    assert r.exit_code == 1 and "Nenhum artigo detectado" in r.output


def test_cli_montar_e_indexar(tmp_path, db, monkeypatch):
    monkeypatch.setenv("SEINFRA_FAKE_EMBEDDER", "1")
    monkeypatch.setenv("SEINFRA_DATABASE_URL", os.environ["SEINFRA_TEST_DATABASE_URL"])
    _manifesto(tmp_path, "Art. 1º Fica instituído o Sistema de Controle Interno.\n\nArt. 2º Compete à AGM.")
    r = runner.invoke(app, ["montar", "--corpus", str(tmp_path)])
    assert r.exit_code == 0, r.output
    assert (tmp_path / "belem" / "lei-8496-2006.md").exists()
    r = runner.invoke(app, ["indexar", "--corpus", str(tmp_path)])
    assert r.exit_code == 0, r.output
    assert "lei-8496-2006" in r.output
    assert db.execute("select count(*) n from dispositivos").fetchone()["n"] == 2


def test_cli_buscar_imprime_rotulo(db_mini, monkeypatch):
    monkeypatch.setenv("SEINFRA_FAKE_EMBEDDER", "1")
    monkeypatch.setenv("SEINFRA_DATABASE_URL", os.environ["SEINFRA_TEST_DATABASE_URL"])
    r = runner.invoke(app, ["buscar", "art. 125 da Lei 14.133"])
    assert r.exit_code == 0, r.output
    assert "Art. 125" in r.output and "lei-14133-2021" in r.output


def test_cli_avaliar(db_mini, monkeypatch, tmp_path):
    monkeypatch.setenv("SEINFRA_FAKE_EMBEDDER", "1")
    monkeypatch.setenv("SEINFRA_DATABASE_URL", os.environ["SEINFRA_TEST_DATABASE_URL"])
    (tmp_path / "perguntas-gabarito.yaml").write_text(
        '- pergunta: "art. 125 da Lei 14.133"\n  esperado: [{norma: lei-14133-2021, artigo: "125"}]\n', encoding="utf-8")
    r = runner.invoke(app, ["avaliar", "--corpus", str(tmp_path)])
    assert r.exit_code == 0, r.output
    assert "recall@8 = 1.00" in r.output


def test_cli_indexar_para_na_cota_diaria_e_pendentes_conta_o_que_falta(tmp_path, db, monkeypatch):
    import seinfra.cli as cli
    from seinfra.busca.embeddings import CotaDiariaEsgotada, FakeEmbedder

    monkeypatch.setenv("SEINFRA_DATABASE_URL", os.environ["SEINFRA_TEST_DATABASE_URL"])
    _manifesto(tmp_path, "Art. 1º Fica instituído o Sistema de Controle Interno.\n\nArt. 2º Compete à AGM.")
    assert runner.invoke(app, ["montar", "--corpus", str(tmp_path)]).exit_code == 0

    class SemCota(FakeEmbedder):
        modelo = "gemini-embedding-001"

        def embed_documentos(self, textos):
            raise CotaDiariaEsgotada("acabou")

    monkeypatch.setattr(cli, "_embedder_base", lambda s: SemCota())
    r = runner.invoke(app, ["indexar", "--corpus", str(tmp_path)])
    assert r.exit_code == 2 and "Cota de embeddings esgotada" in r.output
    r = runner.invoke(app, ["pendentes", "--corpus", str(tmp_path)])
    assert r.exit_code == 0 and "Textos sem embedding: 2" in r.output

    class ComCota(FakeEmbedder):
        modelo = "gemini-embedding-001"

    monkeypatch.setattr(cli, "_embedder_base", lambda s: ComCota())
    assert runner.invoke(app, ["indexar", "--corpus", str(tmp_path)]).exit_code == 0
    assert "Textos sem embedding: 0" in runner.invoke(app, ["pendentes", "--corpus", str(tmp_path)]).output
    assert list((tmp_path / "_embeddings" / "gemini-embedding-001").rglob("*.f16"))


def test_cli_buscar_com_outro_modelo_recusa_sem_traceback(db_mini, monkeypatch):
    monkeypatch.setenv("SEINFRA_FAKE_EMBEDDER", "1")
    monkeypatch.setenv("SEINFRA_DATABASE_URL", os.environ["SEINFRA_TEST_DATABASE_URL"])
    monkeypatch.setenv("SEINFRA_EMBED_DIM", "1024")
    r = runner.invoke(app, ["buscar", "art. 125 da Lei 14.133"])
    assert r.exit_code == 1
    assert "Rode `seinfra-corpus reindexar`" in r.output and "fake (768)" in r.output
    assert r.exception is None or isinstance(r.exception, SystemExit)


def _env_reindexar(monkeypatch, dim="1024"):
    monkeypatch.setenv("SEINFRA_FAKE_EMBEDDER", "1")
    monkeypatch.setenv("SEINFRA_DATABASE_URL", os.environ["SEINFRA_TEST_DATABASE_URL"])
    monkeypatch.setenv("SEINFRA_EMBED_DIM", dim)


def test_cli_reindexar_troca_e_depois_nada_a_fazer(db_mini, monkeypatch, tmp_path):
    from seinfra.busca.identidade import dimensao_das_colunas

    _env_reindexar(monkeypatch)
    r = runner.invoke(app, ["reindexar", "--corpus", str(tmp_path)])
    assert r.exit_code == 0, r.output
    assert "Troca feita: a busca agora usa fake (1024). Reinicie a aplicação com a configuração nova." in r.output
    assert dimensao_das_colunas(db_mini) == 1024
    assert list((tmp_path / "_embeddings" / "fake-1024").rglob("*.f16"))  # o acervo passa pelo cache
    r = runner.invoke(app, ["reindexar", "--corpus", str(tmp_path)])
    assert r.exit_code == 0 and "Os embeddings já são de fake (1024); nada a fazer." in r.output
    r = runner.invoke(app, ["buscar", "art. 125 da Lei 14.133"])
    assert r.exit_code == 0 and "Art. 125" in r.output


def test_cli_reindexar_para_na_cota_e_cancelar_volta_tudo(db_mini, monkeypatch, tmp_path):
    from seinfra import cli
    from seinfra.busca.embeddings import CotaDiariaEsgotada, FakeEmbedder
    from seinfra.busca.reindexacao import em_andamento

    _env_reindexar(monkeypatch)

    class SemCota(FakeEmbedder):
        def embed_documentos(self, textos):
            raise CotaDiariaEsgotada("acabou")

    monkeypatch.setattr(cli, "_embedder_base", lambda s: SemCota(1024))
    r = runner.invoke(app, ["reindexar", "--corpus", str(tmp_path)])
    assert r.exit_code == 2, r.output
    assert ("Cota de embeddings esgotada: 5 textos ainda sem o embedding novo. O que já foi calculado está salvo; "
            "rode seinfra-corpus reindexar de novo para continuar.") in r.output
    assert em_andamento(db_mini) is not None
    db_mini.rollback()

    r = runner.invoke(app, ["reindexar", "--cancelar"])
    assert r.exit_code == 0 and "Reindexação cancelada; nada mudou na busca." in r.output
    assert em_andamento(db_mini) is None
    db_mini.rollback()
    monkeypatch.setenv("SEINFRA_EMBED_DIM", "768")
    r = runner.invoke(app, ["buscar", "art. 125 da Lei 14.133"])
    assert r.exit_code == 0 and "Art. 125" in r.output


def test_cli_reindexar_recusa_outra_em_andamento(db_mini, monkeypatch, tmp_path):
    from seinfra.busca.identidade import IdentidadeEmbeddings
    from seinfra.busca.reindexacao import iniciar_ou_retomar

    iniciar_ou_retomar(db_mini, IdentidadeEmbeddings("jina", 512, "omniroute:jina:512:x", "jina-512"))
    _env_reindexar(monkeypatch)
    r = runner.invoke(app, ["reindexar", "--corpus", str(tmp_path)])
    assert r.exit_code == 1
    assert "Há uma reindexação para jina (512) em andamento; cancele com seinfra-corpus reindexar --cancelar." in r.output
