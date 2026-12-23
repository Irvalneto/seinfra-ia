import pytest

from seinfra.busca.embeddings import FakeEmbedder
from seinfra.busca.indexador import NormaVaziaError, indexar_norma
from tests.conftest import escrever_md


def test_indexa_e_reindexa_sem_duplicar(db, md_exemplo):
    e = FakeEmbedder()
    assert indexar_norma(db, e, md_exemplo) == 3
    assert indexar_norma(db, e, md_exemplo) == 3
    assert db.execute("select count(*) n from dispositivos").fetchone()["n"] == 3
    assert db.execute("select count(*) n from normas").fetchone()["n"] == 1
    linha = db.execute("select rotulo, artigo, embedding from dispositivos where artigo='2'").fetchone()
    assert linha["rotulo"] == "Art. 2" and len(linha["embedding"].to_list()) == 768


def test_recusa_norma_sem_artigos(db, tmp_path):
    p = escrever_md(tmp_path, "Texto sem nenhum artigo.")
    with pytest.raises(NormaVaziaError, match="norma-teste"):
        indexar_norma(db, FakeEmbedder(), p)
    assert db.execute("select count(*) n from normas").fetchone()["n"] == 0


def test_aceita_norma_so_com_anexo(db, tmp_path):
    p = escrever_md(tmp_path, "ANEXO III\nDocumentos mínimos do Mural.", id_="res-43-2017-tcmpa")
    assert indexar_norma(db, FakeEmbedder(), p) == 1


def test_grava_metadados_e_blocos(db, tmp_path):
    p = escrever_md(tmp_path, "Art. 1º A.\nArt. 2º B.\nArt. 1º Transitório.", id_="ce-pa-1989",
                    nomes_blocos=["ADCT"], apelidos=["Constituição do Pará"], situacao="vigente")
    indexar_norma(db, FakeEmbedder(), p)
    assert db.execute("select apelidos from normas").fetchone()["apelidos"] == ["Constituição do Pará"]
    assert [r["artigo"] for r in db.execute("select artigo from dispositivos order by ordem")] == ["1", "2", "ADCT-1"]


def test_nota_por_artigo_vai_para_o_texto_indexado(db, tmp_path):  # revisão final I8
    p = escrever_md(tmp_path, "Art. 18. Prazo até 31/10/2025.\n\nArt. 19. Outro.", id_="in-05-2025-tcmpa",
                    notas_dispositivos={"18": "Caput alterado pela IN 10/2025/TCMPA: prazo até 30/04/2026."})
    indexar_norma(db, FakeEmbedder(), p)
    t18 = db.execute("select texto from dispositivos where artigo='18'").fetchone()["texto"]
    t19 = db.execute("select texto from dispositivos where artigo='19'").fetchone()["texto"]
    assert t18.endswith("[Nota de vigência: Caput alterado pela IN 10/2025/TCMPA: prazo até 30/04/2026.]")
    assert "Nota de vigência" not in t19


def test_nota_para_artigo_inexistente_falha(db, tmp_path):
    p = escrever_md(tmp_path, "Art. 1º Único.", notas_dispositivos={"99": "x"})
    with pytest.raises(ValueError, match="99"):
        indexar_norma(db, FakeEmbedder(), p)
