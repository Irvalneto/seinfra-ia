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
