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
    monkeypatch.setenv("GEMINI_API_KEY", "via-proxy")  # a configuração é validada antes do embedder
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


# --- revisão final: configuração validada antes de criar qualquer cliente; erros sem traceback ---
import httpx
import openai
import pytest

from seinfra.busca.identidade import identidade_gravada


def _sem_cliente(monkeypatch):
    import seinfra.agente.openai_compat as oc

    def proibido(*a, **kw):
        raise AssertionError("cliente criado com a configuração inválida")

    monkeypatch.setattr(oc, "criar_cliente_openai", proibido)


def _sem_traceback(r):
    assert r.exception is None or isinstance(r.exception, SystemExit), r.exception


@pytest.mark.parametrize("comando", [["indexar"], ["pendentes"], ["buscar", "medição"], ["avaliar"], ["reindexar"]])
def test_cli_sem_endereco_do_omniroute_recusa_sem_criar_cliente(db, monkeypatch, tmp_path, comando):
    monkeypatch.setenv("SEINFRA_DATABASE_URL", os.environ["SEINFRA_TEST_DATABASE_URL"])
    monkeypatch.setenv("SEINFRA_EMBEDDINGS", "omniroute")
    monkeypatch.setenv("SEINFRA_OMNIROUTE_EMBED_MODEL", "baai/bge-m3")
    monkeypatch.setenv("SEINFRA_EMBED_DIM", "1024")
    monkeypatch.setenv("OMNIROUTE_API_KEY", "nao-e-uma-chave")
    monkeypatch.delenv("SEINFRA_OMNIROUTE_BASE_URL", raising=False)
    _sem_cliente(monkeypatch)
    corpus = [] if comando[0] == "buscar" else ["--corpus", str(tmp_path)]
    r = runner.invoke(app, comando + corpus)
    assert r.exit_code == 1, r.output
    assert "SEINFRA_EMBEDDINGS=omniroute exige SEINFRA_OMNIROUTE_BASE_URL." in r.output
    _sem_traceback(r)
    db.rollback()
    assert identidade_gravada(db) is None
    assert db.execute("select count(*) n from reindexacao").fetchone()["n"] == 0


def test_cli_sem_modelo_de_embeddings_nao_grava_identidade(db, monkeypatch, tmp_path):
    monkeypatch.setenv("SEINFRA_DATABASE_URL", os.environ["SEINFRA_TEST_DATABASE_URL"])
    monkeypatch.setenv("SEINFRA_EMBEDDINGS", "omniroute")
    monkeypatch.setenv("SEINFRA_OMNIROUTE_BASE_URL", "http://omniroute:20128/v1")
    monkeypatch.setenv("OMNIROUTE_API_KEY", "nao-e-uma-chave")
    monkeypatch.delenv("SEINFRA_OMNIROUTE_EMBED_MODEL", raising=False)
    _sem_cliente(monkeypatch)
    for comando in (["indexar", "--corpus", str(tmp_path)], ["reindexar", "--corpus", str(tmp_path)]):
        r = runner.invoke(app, comando)
        assert r.exit_code == 1 and "SEINFRA_EMBEDDINGS=omniroute exige SEINFRA_OMNIROUTE_EMBED_MODEL." in r.output
        _sem_traceback(r)
    db.rollback()
    assert identidade_gravada(db) is None


def test_cli_gemini_sem_chave_recusa_com_a_mensagem_fixa(db, monkeypatch, tmp_path):
    monkeypatch.setenv("SEINFRA_DATABASE_URL", os.environ["SEINFRA_TEST_DATABASE_URL"])
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    r = runner.invoke(app, ["buscar", "medição"])
    assert r.exit_code == 1 and "A busca do acervo usa os embeddings do Gemini: defina GEMINI_API_KEY." in r.output
    _sem_traceback(r)


def _erro_api(status, mensagem="Incorrect API key provided: sk-abc***********XYZW"):
    req = httpx.Request("POST", "https://api.openai.com/v1/embeddings")
    return openai.APIStatusError(mensagem, response=httpx.Response(status, request=req), body=None)


class _Quebrado:
    def __init__(self, erro, dim=768):
        self.erro, self.dim = erro, dim

    def embed_documentos(self, textos):
        raise self.erro

    def embed_consulta(self, texto):
        raise self.erro


def test_cli_indexar_nao_mostra_o_texto_do_erro_da_api(tmp_path, db, monkeypatch):
    from seinfra import cli

    monkeypatch.setenv("SEINFRA_FAKE_EMBEDDER", "1")
    monkeypatch.setenv("SEINFRA_DATABASE_URL", os.environ["SEINFRA_TEST_DATABASE_URL"])
    _manifesto(tmp_path, "Art. 1º Fica instituído o Sistema de Controle Interno.")
    assert runner.invoke(app, ["montar", "--corpus", str(tmp_path)]).exit_code == 0
    monkeypatch.setattr(cli, "_embedder_base", lambda s: _Quebrado(_erro_api(401)))
    r = runner.invoke(app, ["indexar", "--corpus", str(tmp_path)])
    assert r.exit_code == 1 and "APIStatusError" in r.output and "401" in r.output
    assert "XYZW" not in r.output and "Incorrect" not in r.output
    _sem_traceback(r)


@pytest.mark.parametrize("erro, esperado", [
    (_erro_api(400), "APIStatusError, código 400"),
    (openai.APIConnectionError(request=httpx.Request("POST", "http://o/v1/embeddings")), "APIConnectionError"),
])
def test_cli_reindexar_erro_da_api_sem_traceback_e_sem_o_texto(db_mini, monkeypatch, tmp_path, erro, esperado):
    from seinfra import cli

    _env_reindexar(monkeypatch)
    monkeypatch.setattr(cli, "_embedder_base", lambda s: _Quebrado(erro, 1024))
    r = runner.invoke(app, ["reindexar", "--corpus", str(tmp_path)])
    assert r.exit_code == 1 and esperado in r.output and "XYZW" not in r.output
    assert "rode seinfra-corpus reindexar de novo" in r.output
    _sem_traceback(r)


def test_cli_reindexar_dimensao_errada_sem_traceback(db_mini, monkeypatch, tmp_path):
    from seinfra import cli
    from seinfra.busca.embeddings import DimensaoInesperada

    _env_reindexar(monkeypatch)
    monkeypatch.setattr(cli, "_embedder_base", lambda s: _Quebrado(DimensaoInesperada("baai/bge-m3", 768, 1024), 1024))
    r = runner.invoke(app, ["reindexar", "--corpus", str(tmp_path)])
    assert r.exit_code == 1
    assert "O modelo de embeddings baai/bge-m3 devolveu 768 dimensões; SEINFRA_EMBED_DIM=1024." in r.output
    assert "seinfra-corpus reindexar --cancelar" in r.output
    _sem_traceback(r)


def test_cli_reindexar_troca_recusada_sem_traceback(db_mini, monkeypatch, tmp_path):
    from seinfra.busca import reindexacao

    _env_reindexar(monkeypatch)

    def recusa(*a, **kw):
        raise RuntimeError("2 textos ficaram sem o embedding novo; nada foi trocado.")

    monkeypatch.setattr(reindexacao, "trocar", recusa)
    r = runner.invoke(app, ["reindexar", "--corpus", str(tmp_path)])
    assert r.exit_code == 1 and "2 textos ficaram sem o embedding novo; nada foi trocado." in r.output
    _sem_traceback(r)


def test_cli_reindexar_cancelar_com_tabelas_ocupadas_sem_traceback(db_mini, monkeypatch):
    from seinfra.busca import reindexacao

    _env_reindexar(monkeypatch)

    def ocupadas(*a, **kw):
        raise reindexacao.TabelasOcupadas("A aplicação está usando as tabelas da busca; rode seinfra-corpus "
                                          "reindexar --cancelar de novo.")

    monkeypatch.setattr(reindexacao, "cancelar", ocupadas)
    r = runner.invoke(app, ["reindexar", "--cancelar"])
    assert r.exit_code == 1 and "rode seinfra-corpus reindexar --cancelar de novo." in r.output
    _sem_traceback(r)


def test_cli_reindexar_completa_as_paginas_enviadas_entre_a_troca_e_o_reinicio(db_mini, monkeypatch, tmp_path):
    from seinfra.busca.embeddings import FakeEmbedder
    from seinfra.processos.extracao import Pagina
    from seinfra.processos.indice import gravar_paginas
    from tests.conftest import criar_documento

    _env_reindexar(monkeypatch)
    assert runner.invoke(app, ["reindexar", "--corpus", str(tmp_path)]).exit_code == 0
    antigo = FakeEmbedder(768)
    antigo.chave = "fake:768"  # a aplicação antiga, ainda não reiniciada
    db_mini.rollback()
    _, did, _ = criar_documento(db_mini, paginas_total=2)
    assert gravar_paginas(db_mini, did, [Pagina(1, "contrato assinado", "texto"), Pagina(2, "medição", "texto")],
                          antigo) is False
    r = runner.invoke(app, ["reindexar", "--corpus", str(tmp_path)])
    assert r.exit_code == 0, r.output
    assert "Embeddings de fake (1024) completados em 2 página(s) sem vetor." in r.output
    assert db_mini.execute("select count(*) n from paginas_documento where embedding is null").fetchone()["n"] == 0
    db_mini.rollback()
    r = runner.invoke(app, ["reindexar", "--corpus", str(tmp_path)])
    assert r.exit_code == 0 and "Os embeddings já são de fake (1024); nada a fazer." in r.output


def test_cli_montar_ocr_sem_endereco_do_omniroute_recusa_sem_criar_cliente(monkeypatch, tmp_path):
    monkeypatch.setenv("SEINFRA_OCR", "omniroute")
    monkeypatch.setenv("SEINFRA_OMNIROUTE_OCR_MODEL", "visao")
    monkeypatch.setenv("OMNIROUTE_API_KEY", "nao-e-uma-chave")
    monkeypatch.delenv("SEINFRA_OMNIROUTE_BASE_URL", raising=False)
    _sem_cliente(monkeypatch)
    _manifesto(tmp_path, "Art. 1º Fica instituído o Sistema de Controle Interno.")
    r = runner.invoke(app, ["montar", "--ocr", "--corpus", str(tmp_path)])
    assert r.exit_code == 1 and "SEINFRA_OCR=omniroute exige SEINFRA_OMNIROUTE_BASE_URL." in r.output
    _sem_traceback(r)
