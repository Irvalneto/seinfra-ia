import pytest

from seinfra.agente.ferramentas import DECLARACOES, ContextoFerramentas, declaracoes, executar_ferramenta
from seinfra.agente.harness import HARNESS_PADRAO, carregar_harness
from seinfra.busca.embeddings import FakeEmbedder
from seinfra.processos.extracao import Pagina
from seinfra.processos.indice import gravar_paginas
from tests.conftest import criar_documento

TEXTOS = ["Edital de concorrência.", "Contrato nº 12/2025 assinado.", "ART do engenheiro responsável.",
          "Termo aditivo de prazo.", "Medição nº 3."]


def _doc_info(did, status="pronto", total=5, feitas=5, nome="processo.pdf"):
    return {"id": did, "nome_original": nome, "tipo": "pdf", "status": status, "paginas_total": total,
            "paginas_processadas": feitas, "expirado": status == "expirado"}


@pytest.fixture
def ctx_doc(db_mini):
    _, did, _ = criar_documento(db_mini, paginas_total=5, status="pronto")
    gravar_paginas(db_mini, did, [Pagina(i + 1, t, "texto") for i, t in enumerate(TEXTOS)], FakeEmbedder())
    db_mini.execute("update documentos_enviados set sumario = %s where id = %s",
                    ('[{"peca": "contrato", "paginas": "2", "observacao": ""}]', did))
    db_mini.commit()
    ctx = ContextoFerramentas(db_mini, FakeEmbedder(), carregar_harness(HARNESS_PADRAO), documentos_conversa=[_doc_info(did)])
    return ctx, did


def test_ferramentas_de_processo_so_com_documentos(ctx_doc, db_mini):
    ctx, _ = ctx_doc
    sem = ContextoFerramentas(db_mini, FakeEmbedder(), carregar_harness(HARNESS_PADRAO))
    assert declaracoes(sem) == DECLARACOES
    nomes = [d["name"] for d in declaracoes(ctx)]
    assert nomes[-4:] == ["listar_documentos", "sumario_do_processo", "buscar_no_processo", "ler_paginas"]


def test_listar_documentos_e_sumario(ctx_doc):
    ctx, did = ctx_doc
    assert executar_ferramenta("listar_documentos", {}, ctx)["documentos"][0]["id"] == did
    assert executar_ferramenta("sumario_do_processo", {"documento_id": did}, ctx)["sumario"][0]["peca"] == "contrato"


def test_buscar_e_ler_paginas_registram_lidas(ctx_doc):
    ctx, did = ctx_doc
    r = executar_ferramenta("buscar_no_processo", {"documento_id": did, "consulta": "anotação de responsabilidade técnica ART"}, ctx)
    assert r["paginas"][0]["pagina"] == 3 and (did, 3) in ctx.paginas_lidas
    r = executar_ferramenta("ler_paginas", {"documento_id": did, "inicio": 4, "fim": 5}, ctx)
    assert [p["pagina"] for p in r["paginas"]] == [4, 5] and {(did, 4), (did, 5)} <= ctx.paginas_lidas


def test_ler_mais_de_10_paginas_da_erro_legivel(ctx_doc):
    ctx, did = ctx_doc
    assert "10 páginas" in executar_ferramenta("ler_paginas", {"documento_id": did, "inicio": 1, "fim": 30}, ctx)["erro"]


def test_documento_de_outra_conversa_da_erro(ctx_doc):
    ctx, did = ctx_doc
    assert executar_ferramenta("ler_paginas", {"documento_id": did + 99, "inicio": 1, "fim": 1}, ctx) == {
        "erro": "Documento não encontrado nesta conversa."}


def test_documento_expirado_da_erro_claro(ctx_doc):
    ctx, did = ctx_doc
    ctx.documentos_conversa = [_doc_info(did, status="expirado")]
    r = executar_ferramenta("buscar_no_processo", {"documento_id": did, "consulta": "contrato"}, ctx)
    assert r == {"erro": "O documento processo.pdf expirou e foi apagado (retenção de 90 dias)."}


def test_processamento_em_andamento_avisa(ctx_doc):
    ctx, did = ctx_doc
    ctx.documentos_conversa = [_doc_info(did, status="processando", total=40, feitas=5)]
    r = executar_ferramenta("buscar_no_processo", {"documento_id": did, "consulta": "contrato"}, ctx)
    assert r["aviso"] == "Processamento em andamento: 5 de 40 páginas." and r["paginas"]


def test_sumario_indisponivel(ctx_doc, db_mini):
    ctx, did = ctx_doc
    db_mini.execute("update documentos_enviados set sumario = null where id=%s", (did,))
    db_mini.commit()
    assert executar_ferramenta("sumario_do_processo", {"documento_id": did}, ctx) == {
        "erro": "Sumário indisponível; use buscar_no_processo."}


def test_ler_paginas_devolve_pagina_densa_inteira(db_mini):  # revisão final #5
    _, did, _ = criar_documento(db_mini, paginas_total=10, status="pronto")
    densa = "Publicação do Diário Oficial em três colunas. " * 200  # ~9.400 caracteres
    gravar_paginas(db_mini, did, [Pagina(i, f"{i} {densa}", "texto") for i in range(1, 11)], None)
    ctx = ContextoFerramentas(db_mini, FakeEmbedder(), carregar_harness(HARNESS_PADRAO),
                              documentos_conversa=[_doc_info(did, total=10, feitas=10)])
    [p] = executar_ferramenta("ler_paginas", {"documento_id": did, "inicio": 7, "fim": 7}, ctx)["paginas"]
    assert p["texto"] == f"7 {densa}".strip() or p["texto"] == f"7 {densa}"
    dez = executar_ferramenta("ler_paginas", {"documento_id": did, "inicio": 1, "fim": 10}, ctx)["paginas"]
    assert all("ler_paginas só desta página" in p["texto"] for p in dez)
    assert sum(len(p["texto"]) for p in dez) <= 45_000
