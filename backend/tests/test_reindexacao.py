"""Reindexação para outro modelo de embeddings com a aplicação no ar (Postgres de teste)."""

import logging

import numpy as np
import psycopg
import pytest

from seinfra.busca.embeddings import CotaDiariaEsgotada, FakeEmbedder
from seinfra.busca.hibrida import Filtros, buscar
from seinfra.busca.identidade import (
    IdentidadeDiferente,
    IdentidadeEmbeddings,
    conferir_identidade,
    dimensao_das_colunas,
    identidade_gravada,
)
from seinfra.busca.indexador import (
    indexar_norma,
    preparar_norma,
    texto_embedding_dispositivo,
)
from seinfra.busca.reindexacao import (
    ReindexacaoDeOutroModelo,
    calcular,
    cancelar,
    em_andamento,
    iniciar_ou_retomar,
    pendentes,
    trocar,
)
from seinfra.processos.extracao import Pagina
from seinfra.processos.indice import (
    buscar_no_processo,
    gravar_paginas,
    texto_embedding_pagina,
)
from tests.conftest import criar_documento, escrever_md

ANTIGA = IdentidadeEmbeddings("fake", 768, "fake:768", "fake-768")


def novo(dim=1024, modelo="novo"):
    return IdentidadeEmbeddings(modelo, dim, f"omniroute:{modelo}:{dim}:x", f"{modelo}-{dim}")


def _tem_hnsw(conn):
    indices = conn.execute("select indexname, indexdef from pg_indexes where indexdef ilike '%hnsw%'").fetchall()
    assert all(i["indexname"] == "dispositivos_emb" and "(embedding vector_cosine_ops)" in i["indexdef"]
               for i in indices), indices
    return len(indices) == 1


def _colunas_sombra(conn):
    return conn.execute(
        """select count(*) n from pg_attribute where attname = 'embedding_novo' and not attisdropped
           and attrelid in ('dispositivos'::regclass, 'paginas_documento'::regclass)""").fetchone()["n"]


def _gatilho(conn):
    return conn.execute("select count(*) n from pg_trigger where tgname = 'paginas_texto_mudou'").fetchone()["n"]


def _reindexar(conn, ident, emb):
    iniciar_ou_retomar(conn, ident)
    calcular(conn, emb, emb)
    trocar(conn, ident, emb, emb)


def _vetor_da_pagina(conn, did, numero):
    return conn.execute("select embedding from paginas_documento where documento_id=%s and numero=%s",
                        (did, numero)).fetchone()["embedding"]


def _paginas(textos):
    return [Pagina(i + 1, t, "texto") for i, t in enumerate(textos)]


class Contador(FakeEmbedder):
    def __init__(self, dim, limite=None):
        super().__init__(dim)
        self.textos: list[str] = []
        self.limite = limite

    def embed_documentos(self, textos):
        if self.limite is not None and len(self.textos) + len(textos) > self.limite:
            raise CotaDiariaEsgotada("acabou")
        self.textos += textos
        return super().embed_documentos(textos)


def test_reindexa_e_troca_para_1024(db_mini):
    db = db_mini
    _, did, _ = criar_documento(db, paginas_total=2)
    gravar_paginas(db, did, _paginas(["contrato assinado pelas partes", "medição da obra"]), FakeEmbedder(768))
    e = FakeEmbedder(1024)
    _reindexar(db, novo(), e)
    assert dimensao_das_colunas(db) == 1024 and identidade_gravada(db).chave == novo().chave
    assert em_andamento(db) is None and _colunas_sombra(db) == 0 and _gatilho(db) == 0 and _tem_hnsw(db)
    assert db.execute("select count(*) n from dispositivos where embedding is null").fetchone()["n"] == 0
    assert db.execute("select count(*) n from paginas_documento where embedding is null").fetchone()["n"] == 0
    v = np.array(e.embed_consulta("medição de obra GEO-Obras 30 dias"), dtype=np.float32)
    topo = db.execute("select rotulo, norma_id from dispositivos order by embedding <=> %s limit 1", (v,)).fetchone()
    assert topo["norma_id"] == "in-22-2021-tcmpa"
    assert buscar(db, e, "art. 1")
    assert buscar(db, e, "medição de obra", Filtros(orgaos=["TCM-PA"]))[0].norma_id == "in-22-2021-tcmpa"
    assert buscar_no_processo(db, e, did, "contrato assinado")[0].numero == 1
    conferir_identidade(db, novo())  # a configuração nova sobe
    with pytest.raises(IdentidadeDiferente):  # a antiga deixa de subir
        conferir_identidade(db, ANTIGA)


def test_vetores_novos_sao_os_do_modelo_novo(db_mini):
    db = db_mini
    _, did, _ = criar_documento(db, paginas_total=1)
    gravar_paginas(db, did, [Pagina(7, "texto da página sete", "texto")], FakeEmbedder(768))
    e = FakeEmbedder(1024)
    _reindexar(db, novo(), e)
    esperado = e.embed_documentos([texto_embedding_pagina(7, "texto da página sete")])[0]
    assert np.allclose(_vetor_da_pagina(db, did, 7).to_numpy(), esperado, atol=1e-6)
    linha = db.execute(
        """select n.titulo, d.rotulo, d.hierarquia, d.texto, d.embedding from dispositivos d
           join normas n on n.id = d.norma_id order by d.id limit 1""").fetchone()
    esperado = e.embed_documentos([texto_embedding_dispositivo(linha["titulo"], linha["rotulo"], linha["hierarquia"],
                                                               linha["texto"])])[0]
    assert np.allclose(linha["embedding"].to_numpy(), esperado, atol=1e-6)


def test_antes_da_troca_a_busca_antiga_funciona(db_mini):
    db = db_mini
    iniciar_ou_retomar(db, novo())
    calcular(db, FakeEmbedder(1024), FakeEmbedder(1024))
    assert pendentes(db) == 0 and em_andamento(db).chave == novo().chave
    conferir_identidade(db, ANTIGA)  # a aplicação antiga continua subindo
    antigo = FakeEmbedder(768)
    assert buscar(db, antigo, "medição de obra GEO-Obras", Filtros(orgaos=["TCM-PA"]))[0].norma_id == "in-22-2021-tcmpa"
    v = np.array(antigo.embed_consulta("medição de obra GEO-Obras 30 dias"), dtype=np.float32)
    assert db.execute("select norma_id from dispositivos order by embedding <=> %s limit 1", (v,)).fetchone()[
        "norma_id"] == "in-22-2021-tcmpa"
    _, did, _ = criar_documento(db, paginas_total=1)
    assert gravar_paginas(db, did, [Pagina(1, "contrato assinado", "texto")], antigo) is True
    assert dimensao_das_colunas(db) == 768 and identidade_gravada(db).chave == ANTIGA.chave


def test_antes_da_troca_a_configuracao_nova_nao_sobe(db_mini):
    iniciar_ou_retomar(db_mini, novo())
    calcular(db_mini, FakeEmbedder(1024), FakeEmbedder(1024))
    with pytest.raises(IdentidadeDiferente):
        conferir_identidade(db_mini, novo())


def test_retoma_depois_da_cota(db_mini):
    db = db_mini
    _, did, _ = criar_documento(db, paginas_total=2)
    gravar_paginas(db, did, _paginas(["página um", "página dois"]), FakeEmbedder(768))
    total = 5 + 2
    iniciar_ou_retomar(db, novo())
    assert pendentes(db) == total
    primeiro = Contador(1024, limite=2)
    with pytest.raises(CotaDiariaEsgotada):
        calcular(db, primeiro, primeiro, lote=1)
    assert pendentes(db) == total - 2  # o feito ficou salvo
    db.rollback()
    iniciar_ou_retomar(db, novo())  # retomar não apaga o que já foi calculado
    assert pendentes(db) == total - 2
    segundo = Contador(1024)
    calcular(db, segundo, segundo)
    assert len(segundo.textos) == total - 2 and not set(segundo.textos) & set(primeiro.textos)
    trocar(db, novo(), segundo, segundo)
    assert len(segundo.textos) == total - 2 and dimensao_das_colunas(db) == 1024


def test_cota_na_troca_nao_troca_nada(db_mini):
    db = db_mini
    iniciar_ou_retomar(db, novo())
    with pytest.raises(CotaDiariaEsgotada):
        trocar(db, novo(), Contador(1024, limite=0), Contador(1024, limite=0))
    db.rollback()
    assert dimensao_das_colunas(db) == 768 and identidade_gravada(db).chave == ANTIGA.chave
    assert em_andamento(db).chave == novo().chave and _colunas_sombra(db) == 2 and pendentes(db) == 5


def test_pagina_enviada_durante_a_reindexacao_entra_na_troca(db):
    conferir_identidade(db, ANTIGA)
    iniciar_ou_retomar(db, novo())
    calcular(db, FakeEmbedder(1024), FakeEmbedder(1024))
    _, did, _ = criar_documento(db, paginas_total=2)  # a aplicação antiga recebe um processo
    assert gravar_paginas(db, did, _paginas(["contrato assinado", "medição"]), FakeEmbedder(768)) is True
    assert pendentes(db) == 2
    e = Contador(1024)
    trocar(db, novo(), e, e)
    assert sorted(e.textos) == sorted([texto_embedding_pagina(1, "contrato assinado"), texto_embedding_pagina(2, "medição")])
    assert db.execute("select count(*) n from paginas_documento where embedding is null").fetchone()["n"] == 0
    assert buscar_no_processo(db, FakeEmbedder(1024), did, "contrato assinado")[0].numero == 1


def test_norma_reindexada_pelo_app_antigo_entra_na_troca(db_mini, tmp_path):
    db = db_mini
    iniciar_ou_retomar(db, novo())
    calcular(db, FakeEmbedder(1024), FakeEmbedder(1024))
    indexar_norma(db, FakeEmbedder(768), escrever_md(tmp_path, "Art. 1º Norma nova sobre pavimentação.", id_="nova"))
    db.commit()
    assert pendentes(db) == 1
    _reindexar(db, novo(), FakeEmbedder(1024))
    assert db.execute("select count(*) n from dispositivos where embedding is null").fetchone()["n"] == 0


def test_pagina_reprocessada_depois_do_vetor_novo_e_recalculada(db):
    conferir_identidade(db, ANTIGA)
    _, did, _ = criar_documento(db, paginas_total=1)
    gravar_paginas(db, did, [Pagina(1, "", "pendente_ocr")], FakeEmbedder(768))
    gravar_paginas(db, did, [Pagina(2, "texto antigo da página", "texto")], FakeEmbedder(768))
    iniciar_ou_retomar(db, novo())
    e = FakeEmbedder(1024)
    calcular(db, e, e)
    assert pendentes(db) == 0
    # o OCR (aplicação antiga) reprocessa as páginas depois que já tinham o vetor novo
    gravar_paginas(db, did, [Pagina(1, "texto lido pelo OCR", "ocr_tesseract"),
                             Pagina(2, "texto novo da página", "ocr_tesseract")], FakeEmbedder(768))
    assert pendentes(db) == 2
    trocar(db, novo(), e, e)
    for numero, texto in ((1, "texto lido pelo OCR"), (2, "texto novo da página")):
        esperado = e.embed_documentos([texto_embedding_pagina(numero, texto)])[0]
        assert np.allclose(_vetor_da_pagina(db, did, numero).to_numpy(), esperado, atol=1e-6)


def test_vetor_calculado_para_texto_que_mudou_no_meio_nao_e_gravado(db):
    """Se a página muda entre a leitura e a gravação do vetor novo, o vetor (do texto velho) é descartado."""
    conferir_identidade(db, ANTIGA)
    _, did, _ = criar_documento(db, paginas_total=1)
    gravar_paginas(db, did, [Pagina(1, "texto velho", "texto")], FakeEmbedder(768))
    iniciar_ou_retomar(db, novo())

    class MudaNoMeio(FakeEmbedder):
        def embed_documentos(self, textos):
            import os

            with psycopg.connect(os.environ["SEINFRA_TEST_DATABASE_URL"], autocommit=True) as outra:
                outra.execute("update paginas_documento set texto = 'texto novo' where documento_id = %s", (did,))
            return super().embed_documentos(textos)

    calcular(db, FakeEmbedder(1024), MudaNoMeio(1024))
    assert pendentes(db) == 1


def test_app_antiga_depois_da_troca_busca_textual_e_grava_sem_embedding(db_mini, caplog):
    db = db_mini
    _reindexar(db, novo(), FakeEmbedder(1024))
    assert _tem_hnsw(db) and dimensao_das_colunas(db) == 1024
    antigo = FakeEmbedder(768)  # a aplicação antiga, ainda não reiniciada
    with caplog.at_level(logging.WARNING):
        r = buscar(db, antigo, "medição de obra GEO-Obras")
        assert r and r[0].norma_id == "in-22-2021-tcmpa"
        assert buscar(db, antigo, "medição de obra", Filtros(orgaos=["TCM-PA"]))[0].norma_id == "in-22-2021-tcmpa"
    assert "busca só textual" in caplog.text
    _, did, _ = criar_documento(db, paginas_total=1)
    assert gravar_paginas(db, did, [Pagina(1, "contrato assinado", "texto")], antigo) is False
    linha = db.execute("select texto, embedding from paginas_documento where documento_id=%s", (did,)).fetchone()
    assert linha["texto"] == "contrato assinado" and linha["embedding"] is None
    assert buscar_no_processo(db, antigo, did, "contrato assinado")[0].numero == 1


def test_cancelar_nao_muda_nada(db_mini):
    db = db_mini
    antes = db.execute("select id, embedding from dispositivos order by id").fetchall()
    iniciar_ou_retomar(db, novo())
    calcular(db, FakeEmbedder(1024), FakeEmbedder(1024))
    cancelar(db)
    assert em_andamento(db) is None and _colunas_sombra(db) == 0 and _gatilho(db) == 0
    assert dimensao_das_colunas(db) == 768 and identidade_gravada(db).chave == ANTIGA.chave and _tem_hnsw(db)
    depois = db.execute("select id, embedding from dispositivos order by id").fetchall()
    assert [(a["id"], a["embedding"].to_list()) for a in antes] == [(d["id"], d["embedding"].to_list()) for d in depois]
    cancelar(db)  # idempotente
    _reindexar(db, novo(2048), FakeEmbedder(2048))  # dá para começar outra depois
    assert dimensao_das_colunas(db) == 2048


def test_outra_reindexacao_em_andamento_recusa(db):
    iniciar_ou_retomar(db, novo(modelo="jina"))
    with pytest.raises(ReindexacaoDeOutroModelo,
                       match=r"Há uma reindexação para jina \(1024\) em andamento; cancele com seinfra-corpus reindexar --cancelar\."):
        iniciar_ou_retomar(db, novo(modelo="bge"))
    with pytest.raises(ReindexacaoDeOutroModelo):
        trocar(db, novo(modelo="bge"), FakeEmbedder(1024), FakeEmbedder(1024))
    assert em_andamento(db).modelo == "jina"
    iniciar_ou_retomar(db, novo(modelo="jina"))  # a mesma retoma


def test_troca_para_2048_fica_sem_indice(db_mini):
    db = db_mini
    e = FakeEmbedder(2048)
    _reindexar(db, novo(2048), e)
    assert dimensao_das_colunas(db) == 2048 and not _tem_hnsw(db)
    assert buscar(db, e, "medição de obra GEO-Obras")[0].norma_id == "in-22-2021-tcmpa"


def test_aplicar_schema_com_colunas_sombra_e_depois_da_troca(db_mini):
    from seinfra.db.conn import aplicar_schema

    db = db_mini
    iniciar_ou_retomar(db, novo(2048))
    aplicar_schema(db)
    assert _colunas_sombra(db) == 2 and _gatilho(db) == 1 and _tem_hnsw(db) and em_andamento(db) is not None
    calcular(db, FakeEmbedder(2048), FakeEmbedder(2048))
    trocar(db, novo(2048), FakeEmbedder(2048), FakeEmbedder(2048))
    aplicar_schema(db)
    aplicar_schema(db)
    assert dimensao_das_colunas(db) == 2048 and not _tem_hnsw(db)


def test_troca_espera_a_aplicacao_e_desiste_sem_mudar_nada(db_mini):
    """Uma transação da aplicação lendo a tabela segura a troca; ela desiste sem travar a aplicação."""
    import os

    db = db_mini
    iniciar_ou_retomar(db, novo())
    calcular(db, FakeEmbedder(1024), FakeEmbedder(1024))
    with psycopg.connect(os.environ["SEINFRA_TEST_DATABASE_URL"]) as app:
        app.execute("select count(*) from dispositivos").fetchone()  # fica "idle in transaction"
        with pytest.raises(RuntimeError, match="rode seinfra-corpus reindexar de novo"):
            trocar(db, novo(), FakeEmbedder(1024), FakeEmbedder(1024), tentativas=2, espera_lock_s=0.2,
                   dormir=lambda s: None)
        app.rollback()
    db.rollback()
    assert dimensao_das_colunas(db) == 768 and em_andamento(db) is not None and _colunas_sombra(db) == 2
    trocar(db, novo(), FakeEmbedder(1024), FakeEmbedder(1024))
    assert dimensao_das_colunas(db) == 1024


def test_texto_do_dispositivo_igual_ao_do_indexador(md_exemplo):
    norma, dispositivos, textos = preparar_norma(md_exemplo)
    assert textos == [texto_embedding_dispositivo(norma.titulo, d.rotulo, d.hierarquia, d.texto) for d in dispositivos]


def test_reindexar_manda_os_mesmos_textos_que_o_indexador(db, tmp_path):
    """O texto de cada dispositivo montado a partir do banco é o do indexar (vale o cache em disco do modelo)."""
    md = escrever_md(tmp_path, "CAPÍTULO I\nDAS DISPOSIÇÕES\n\nArt. 1º Primeiro.\n\nArt. 2º Segundo.",
                     notas_dispositivos={"2": "Revogado em 2024."})
    no_indexar, na_reindexacao = Contador(1024), Contador(1024)
    conferir_identidade(db, ANTIGA)
    indexar_norma(db, Contador(768), md)
    _, _, textos = preparar_norma(md)
    no_indexar.embed_documentos(textos)
    iniciar_ou_retomar(db, novo())
    calcular(db, na_reindexacao, na_reindexacao)
    assert sorted(na_reindexacao.textos) == sorted(no_indexar.textos)
    assert any("[Nota de vigência: Revogado em 2024.]" in t for t in na_reindexacao.textos)


def test_na_troca_a_aplicacao_le_mas_nao_escreve_enquanto_calcula_o_que_falta(db):
    """O que falta é calculado sob SHARE ROW EXCLUSIVE: leituras passam, escritas esperam a troca."""
    import os

    conferir_identidade(db, ANTIGA)
    _, doc_a, _ = criar_documento(db, paginas_total=1)
    _, doc_b, _ = criar_documento(db, paginas_total=1)
    gravar_paginas(db, doc_b, [Pagina(1, "página do processo B", "texto")], FakeEmbedder(768))
    iniciar_ou_retomar(db, novo())
    url = os.environ["SEINFRA_TEST_DATABASE_URL"]

    class Sonda(FakeEmbedder):
        def __init__(self, dim):
            super().__init__(dim)
            self.sondas: list[tuple[bool, bool]] = []

        def embed_documentos(self, textos):
            with psycopg.connect(url, autocommit=True) as app:
                app.execute("set lock_timeout = '300ms'")
                leu = app.execute("select count(*) from paginas_documento").fetchone() is not None
                try:
                    app.execute("update paginas_documento set origem = origem where false")
                    escreveu = True
                except psycopg.errors.LockNotAvailable:
                    escreveu = False
                if not self.sondas:  # chega uma página nova depois da passada de fora do bloqueio
                    app.execute("insert into paginas_documento (documento_id, numero, texto, origem) "
                                "values (%s, 1, 'página do processo A', 'texto')", (doc_a,))
            self.sondas.append((leu, escreveu))
            return super().embed_documentos(textos)

    e = Sonda(1024)
    trocar(db, novo(), e, e)
    assert e.sondas == [(True, True), (True, False)]
    assert db.execute("select count(*) n from paginas_documento where embedding is null").fetchone()["n"] == 0


# --- revisão final: troca para outro modelo de mesma dimensão com a aplicação antiga no ar ---
class Outro(FakeEmbedder):
    """Outro modelo com a mesma dimensão: vetores diferentes para o mesmo texto."""

    def _vetor(self, texto):
        return super()._vetor("outro " + texto[::-1])


def _com_chave(emb, chave):
    emb.chave = chave  # como criar_embedder faz com a identidade configurada
    return emb


def test_troca_de_mesma_dimensao_a_aplicacao_antiga_nao_mistura_vetores(db_mini, caplog):
    db = db_mini
    _reindexar(db, novo(768), Outro(768))
    assert dimensao_das_colunas(db) == 768 and identidade_gravada(db).chave == novo(768).chave
    antigo = _com_chave(FakeEmbedder(768), ANTIGA.chave)  # aplicação antiga, ainda não reiniciada
    _, did, _ = criar_documento(db, paginas_total=1)
    with caplog.at_level(logging.WARNING):
        assert gravar_paginas(db, did, [Pagina(1, "contrato assinado", "texto")], antigo) is False
        assert _vetor_da_pagina(db, did, 1) is None
        r = buscar(db, antigo, "medição de obra GEO-Obras")
        assert r and r[0].norma_id == "in-22-2021-tcmpa"
        assert buscar(db, antigo, "medição de obra", Filtros(orgaos=["TCM-PA"]))[0].norma_id == "in-22-2021-tcmpa"
        assert buscar_no_processo(db, antigo, did, "contrato assinado")[0].numero == 1
    assert "busca só textual" in caplog.text and "busca no processo só textual" in caplog.text
    assert "gravadas sem embedding" in caplog.text
    # a aplicação reiniciada com a configuração nova grava e busca com vetores
    atual = _com_chave(Outro(768), novo(768).chave)
    caplog.clear()
    with caplog.at_level(logging.WARNING):
        assert gravar_paginas(db, did, [Pagina(2, "medição da obra", "texto")], atual) is True
        assert buscar(db, atual, "medição de obra GEO-Obras")[0].norma_id == "in-22-2021-tcmpa"
    assert caplog.text == ""
    esperado = Outro(768).embed_documentos([texto_embedding_pagina(2, "medição da obra")])[0]
    assert np.allclose(_vetor_da_pagina(db, did, 2).to_numpy(), esperado, atol=1e-6)


def test_completar_paginas_sem_embedding(db_mini):
    from seinfra.busca.reindexacao import completar_paginas, paginas_sem_embedding

    db = db_mini
    _reindexar(db, novo(768), Outro(768))
    antigo = _com_chave(FakeEmbedder(768), ANTIGA.chave)
    _, did, _ = criar_documento(db, paginas_total=3)
    gravar_paginas(db, did, [Pagina(1, "contrato assinado", "texto"), Pagina(2, "", "pendente_ocr"),
                             Pagina(3, "medição da obra", "texto")], antigo)
    assert paginas_sem_embedding(db) == 2
    e = Contador(768)
    assert completar_paginas(db, _com_chave(e, novo(768).chave)) == 2
    assert sorted(e.textos) == sorted([texto_embedding_pagina(1, "contrato assinado"),
                                       texto_embedding_pagina(3, "medição da obra")])
    esperado = Contador(768).embed_documentos([texto_embedding_pagina(1, "contrato assinado")])[0]
    assert np.allclose(_vetor_da_pagina(db, did, 1).to_numpy(), esperado, atol=1e-6)
    assert _vetor_da_pagina(db, did, 2) is None
    assert paginas_sem_embedding(db) == 0 and completar_paginas(db, e) == 0


def test_completar_paginas_com_outro_modelo_nao_grava(db_mini):
    from seinfra.busca.reindexacao import completar_paginas, paginas_sem_embedding

    db = db_mini
    _, did, _ = criar_documento(db, paginas_total=1)
    gravar_paginas(db, did, [Pagina(1, "contrato assinado", "texto")], None)
    assert completar_paginas(db, _com_chave(Outro(768), novo(768).chave)) == 0
    assert paginas_sem_embedding(db) == 1 and _vetor_da_pagina(db, did, 1) is None
