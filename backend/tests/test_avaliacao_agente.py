import os

from typer.testing import CliRunner

from seinfra.agente.agente import Agente
from seinfra.agente.avaliacao import avaliar_agente
from seinfra.agente.harness import HARNESS_PADRAO, carregar_harness
from seinfra.agente.llm import ChamadaFerramenta, FimModelo, ModeloFalso, PedidoFerramenta, TextoParcial
from seinfra.busca.embeddings import FakeEmbedder
from seinfra.config import Settings

PERGUNTAS = [
    {"pergunta": "Qual o limite de acréscimo?", "esperado": [{"norma": "lei-14133-2021", "artigo": "125"}]},
    {"pergunta": "O que é empreitada?", "esperado": [{"norma": "lei-14133-2021", "artigo": "6"}]},
]
ROTEIRO = [
    [PedidoFerramenta(ChamadaFerramenta("ler_dispositivo", {"norma_id": "lei-14133-2021", "artigo": "125"})), FimModelo()],
    [TextoParcial("O limite está no art. 125 da Lei 14.133."), FimModelo()],
    [TextoParcial("Veja o art. 6 da Lei 14.133."), FimModelo()],  # cita sem ter lido
]


def _agente(db, roteiro):
    return Agente(ModeloFalso(roteiro), carregar_harness(HARNESS_PADRAO), db, FakeEmbedder(), Settings())


def test_avaliar_agente_conta_acertos_e_avisos(db_mini):
    rel = avaliar_agente(_agente(db_mini, ROTEIRO), PERGUNTAS, espera_s=0)
    assert rel.acertos_citacao == 0.5 and rel.com_aviso_nao_verificada == 1 and rel.incompletas == 0
    assert rel.detalhes[0]["acertou"] is True and rel.detalhes[1]["acertou"] is False
    assert any("não verificada" in a for a in rel.detalhes[1]["avisos"])


def test_cli_avaliar_agente_grava_relatorio(db_mini, tmp_path, monkeypatch):
    import yaml

    import seinfra.admin_cli as cli

    (tmp_path / "perguntas-gabarito.yaml").write_text(yaml.safe_dump(PERGUNTAS, allow_unicode=True), encoding="utf-8")
    monkeypatch.setenv("SEINFRA_DATABASE_URL", os.environ["SEINFRA_TEST_DATABASE_URL"])
    monkeypatch.setenv("SEINFRA_FAKE_EMBEDDER", "1")
    monkeypatch.setenv("GEMINI_API_KEY", "via-proxy")  # a configuração é validada antes de tudo
    monkeypatch.setattr(cli, "_criar_agente", lambda s, conn: _agente(conn, ROTEIRO))
    r = CliRunner().invoke(cli.app, ["avaliar-agente", "--corpus", str(tmp_path), "--espera-s", "0"])
    assert r.exit_code == 0, r.output
    assert "Acerto de citação: 50%" in r.output
    md = (tmp_path / "_relatorios" / "avaliacao-agente.md").read_text(encoding="utf-8")
    assert "# Avaliação do agente" in md and "O que é empreitada?" in md


def test_cli_avaliar_agente_valida_a_configuracao_antes_de_tudo(db, tmp_path, monkeypatch):
    """Revisão final: nada de identidade gravada nem cliente criado com a configuração incompleta."""
    import yaml

    import seinfra.admin_cli as cli
    import seinfra.agente.openai_compat as oc
    from seinfra.busca.identidade import identidade_gravada

    def proibido(*a, **kw):
        raise AssertionError("cliente criado com a configuração inválida")

    (tmp_path / "perguntas-gabarito.yaml").write_text(yaml.safe_dump(PERGUNTAS, allow_unicode=True), encoding="utf-8")
    monkeypatch.setenv("SEINFRA_DATABASE_URL", os.environ["SEINFRA_TEST_DATABASE_URL"])
    monkeypatch.setenv("GEMINI_API_KEY", "via-proxy")
    monkeypatch.setenv("SEINFRA_EMBEDDINGS", "omniroute")
    monkeypatch.setenv("SEINFRA_OMNIROUTE_EMBED_MODEL", "baai/bge-m3")
    monkeypatch.setenv("SEINFRA_EMBED_DIM", "1024")
    monkeypatch.setenv("OMNIROUTE_API_KEY", "nao-e-uma-chave")
    monkeypatch.delenv("SEINFRA_OMNIROUTE_BASE_URL", raising=False)
    monkeypatch.setattr(oc, "criar_cliente_openai", proibido)
    r = CliRunner().invoke(cli.app, ["avaliar-agente", "--corpus", str(tmp_path), "--espera-s", "0"])
    assert r.exit_code == 1 and "SEINFRA_EMBEDDINGS=omniroute exige SEINFRA_OMNIROUTE_BASE_URL." in r.output
    assert r.exception is None or isinstance(r.exception, SystemExit), r.exception
    db.rollback()
    assert identidade_gravada(db) is None
