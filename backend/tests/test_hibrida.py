from seinfra.busca.embeddings import FakeEmbedder
from seinfra.busca.hibrida import Filtros, buscar, ler_dispositivo, listar_normas


def test_referencia_explicita_vem_primeiro(db_mini):
    r = buscar(db_mini, FakeEmbedder(), "o que diz o art. 125 da Lei 14.133?")
    assert (r[0].norma_id, r[0].artigo, r[0].origem, r[0].score) == ("lei-14133-2021", "125", "referencia", 1.0)
    assert sum(1 for x in r if x.norma_id == "lei-14133-2021" and x.artigo == "125") == 1  # sem duplicar


def test_referencia_so_a_norma_restringe_busca(db_mini):
    r = buscar(db_mini, FakeEmbedder(), "o que a IN 22/2021 diz sobre medição?")
    assert r and all(x.norma_id == "in-22-2021-tcmpa" for x in r)
    assert r[0].artigo == "5"


def test_busca_sem_acento_igual_com_acento(db_mini):
    e = FakeEmbedder()
    com = [x.rotulo for x in buscar(db_mini, e, "medição GEO-Obras")]
    sem = [x.rotulo for x in buscar(db_mini, e, "medicao geo-obras")]
    assert com[0] == sem[0] and com[0].startswith("Art.")


def test_pergunta_longa_em_linguagem_natural_encontra(db_mini):
    r = buscar(db_mini, FakeEmbedder(), "qual é o limite de acréscimos que posso fazer num contrato de obra?")
    assert ("lei-14133-2021", "125") in [(x.norma_id, x.artigo) for x in r[:3]]


def test_filtro_exclui_revogadas(db_mini):
    r = buscar(db_mini, FakeEmbedder(), "contratos alterados", Filtros(incluir_revogadas=False))
    assert r and all(x.situacao != "revogada" for x in r)


def test_filtro_por_orgao(db_mini):
    r = buscar(db_mini, FakeEmbedder(), "obras", Filtros(orgaos=["TCM-PA"]))
    assert r and {x.norma_id for x in r} == {"in-22-2021-tcmpa"}


def test_resultado_traz_vigencia(db_mini):
    r = buscar(db_mini, FakeEmbedder(), "contratos regidos por esta Lei poderão ser alterados")
    revogada = next(x for x in r if x.norma_id == "lei-8666-1993")
    assert revogada.situacao == "revogada" and revogada.nota_vigencia.startswith("Revogada pela Lei 14.133")
    assert revogada.norma_titulo == "Lei nº 8.666, de 21 de junho de 1993" and revogada.fonte_url == "https://x"


def test_k_limita_resultados(db_mini):
    assert len(buscar(db_mini, FakeEmbedder(), "obra contrato lei", k=2)) == 2


def test_ler_dispositivo(db_mini):
    [r] = ler_dispositivo(db_mini, "lei-14133-2021", "125")
    assert r.texto.startswith("Art. 125.") and r.parte == 1 and r.origem == "referencia"


def test_ler_dispositivo_inexistente(db_mini):
    assert ler_dispositivo(db_mini, "lei-14133-2021", "999") == []


def test_listar_normas(db_mini):
    assert [n["id"] for n in listar_normas(db_mini, orgao="TCM-PA")] == ["in-22-2021-tcmpa"]
    assert len(listar_normas(db_mini)) == 3 and {"situacao", "nota_vigencia", "ementa"} <= set(listar_normas(db_mini)[0])


def test_busca_textual_nao_favorece_trecho_longo(db, tmp_path):
    from seinfra.busca.indexador import indexar_norma
    from tests.conftest import escrever_md

    tabela = "\n\n".join(f"| contrato {i} | obra | acréscimo | valor | aditivo |" for i in range(300))
    indexar_norma(db, FakeEmbedder(), escrever_md(tmp_path, "ANEXO I\n" + tabela, id_="ra-tabela"))
    indexar_norma(db, FakeEmbedder(), escrever_md(
        tmp_path, "Art. 125. O contratado aceitará acréscimos de até 25% do valor do contrato de obra.", id_="lei-curta"))

    from seinfra.busca.hibrida import buscar_textual

    assert buscar_textual(db, "limite de acréscimo em contrato de obra")[0].norma_id == "lei-curta"


def test_preparar_consulta_textual_expande_siglas_e_remove_referencia_a_artigo():
    from seinfra.busca.hibrida import preparar_consulta_textual

    q = preparar_consulta_textual("É obrigatória a ART na execução de obra?")
    assert "anotação de responsabilidade técnica" in q.lower() and " ART " not in f" {q} "
    assert "art" not in preparar_consulta_textual("o que diz o art. 125 sobre prazos?").lower().split()
    assert "acréscimos" in preparar_consulta_textual("limite do aditivo de obra")
    assert "benefícios e despesas indiretas" in preparar_consulta_textual("qual o BDI aceitável?").lower()


def test_sigla_art_encontra_lei_da_art(db, tmp_path):
    from seinfra.busca.indexador import indexar_norma
    from tests.conftest import escrever_md

    indexar_norma(db, FakeEmbedder(), escrever_md(tmp_path, "\n\n".join(
        f"Art. {i}º Disposição sobre execução de obra número {i}." for i in range(1, 40)), id_="outra"))
    indexar_norma(db, FakeEmbedder(), escrever_md(tmp_path,
        "Art. 1º Todo contrato para a execução de obras fica sujeito à Anotação de Responsabilidade Técnica (ART).",
        id_="lei-6496-1977"))

    from seinfra.busca.hibrida import buscar_textual

    assert buscar_textual(db, "É obrigatória a ART na execução de obra?")[0].norma_id == "lei-6496-1977"


def test_artigos_citados_nao_sao_cortados_por_k(db_mini):  # revisão final I3
    r = buscar(db_mini, FakeEmbedder(), "arts. 6 e 125 da Lei 14.133", k=1)
    assert [(x.artigo, x.origem) for x in r[:2]] == [("6", "referencia"), ("125", "referencia")]


def test_busca_vetorial_com_filtro_nao_usa_indice_hnsw(db, db_mini):  # revisão final I4
    # O HNSW (pgvector 0.6) pega ~ef_search vizinhos do acervo inteiro e só depois filtra: com filtro,
    # quase tudo some. Com filtro a busca vetorial deve ser exata (sem o índice dispositivos_emb).
    import numpy as np

    from seinfra.busca.hibrida import _sql_vetorial, _where

    where, params = _where(Filtros(orgaos=["TCM-PA"]))
    db.execute("SET enable_sort = off")  # sem Sort, o planejador só ordena pelo HNSW se puder usá-lo
    plano = " ".join(r["QUERY PLAN"] for r in db_mini.execute(
        "EXPLAIN " + _sql_vetorial(where), [*params, np.zeros(768, dtype=np.float32)]))
    assert "dispositivos_emb" not in plano


def test_singular_e_plural_casam_na_busca_textual(db_mini):  # revisão final I5
    from seinfra.busca.hibrida import buscar_textual

    assert [x.norma_id for x in buscar_textual(db_mini, "medições de obras")][:1] == ["in-22-2021-tcmpa"]
    assert [x.artigo for x in buscar_textual(db_mini, "medicoes")][:1] == ["5"]


def test_busca_continua_so_textual_se_o_embedding_da_consulta_falhar(db_mini):
    from seinfra.busca.embeddings import CotaDiariaEsgotada

    class SemCota(FakeEmbedder):
        def embed_consulta(self, texto):
            raise CotaDiariaEsgotada("acabou")

    r = buscar(db_mini, SemCota(), "medição de obra no GEO-Obras")
    assert r and r[0].norma_id == "in-22-2021-tcmpa"


def test_busca_cai_no_textual_se_a_dimensao_do_banco_mudou(db_mini):
    db_mini.execute("UPDATE dispositivos SET embedding = NULL")
    db_mini.execute("DROP INDEX IF EXISTS dispositivos_emb")
    db_mini.execute("ALTER TABLE dispositivos ALTER COLUMN embedding TYPE vector(1024)")
    db_mini.commit()
    # embedding de 768 na consulta contra coluna de 1024 sem vetores nulos não existe; força um vetor de 1024
    db_mini.execute("UPDATE dispositivos SET embedding = array_fill(0.1::real, ARRAY[1024])::vector")
    db_mini.commit()
    r = buscar(db_mini, FakeEmbedder(768), "medição de obra no GEO-Obras")
    assert r and r[0].norma_id == "in-22-2021-tcmpa"
    db_mini.execute("SELECT 1")  # a conexão segue utilizável
