import pytest

from seinfra.agente.ferramentas import DECLARACOES, ContextoFerramentas, executar_ferramenta
from seinfra.agente.harness import HARNESS_PADRAO, carregar_harness
from seinfra.busca.embeddings import FakeEmbedder


@pytest.fixture
def ctx(db_mini):
    return ContextoFerramentas(db_mini, FakeEmbedder(), carregar_harness(HARNESS_PADRAO))


def test_buscar_normas_registra_lidos(ctx):
    r = executar_ferramenta("buscar_normas", {"consulta": "art. 125 da Lei 14.133"}, ctx)
    assert r["resultados"][0]["artigo"] == "125" and r["resultados"][0]["situacao"] == "vigente"
    assert ("lei-14133-2021", "125") in ctx.lidos


def test_buscar_normas_corta_texto_longo(ctx, monkeypatch):
    import seinfra.agente.ferramentas as f

    monkeypatch.setattr(f, "LIMITE_TEXTO", 20)
    r = executar_ferramenta("buscar_normas", {"consulta": "art. 125 da Lei 14.133", "k": 1}, ctx)
    assert r["resultados"][0]["texto"].endswith("… [texto cortado; use ler_dispositivo]")


def test_buscar_normas_com_filtro_de_orgao(ctx):
    r = executar_ferramenta("buscar_normas", {"consulta": "obras", "orgaos": ["TCM-PA"]}, ctx)
    assert r["resultados"] and {x["norma_id"] for x in r["resultados"]} == {"in-22-2021-tcmpa"}


def test_ler_dispositivo_e_inexistente(ctx):
    ok = executar_ferramenta("ler_dispositivo", {"norma_id": "lei-14133-2021", "artigo": "125"}, ctx)
    assert ok["resultados"][0]["texto"].startswith("Art. 125.")
    r = executar_ferramenta("ler_dispositivo", {"norma_id": "lei-14133-2021", "artigo": "999"}, ctx)
    assert r == {"erro": "Dispositivo não encontrado no acervo: art. 999 da norma lei-14133-2021."}


def test_ferramenta_desconhecida_e_argumento_invalido_viram_erro(ctx):
    assert "erro" in executar_ferramenta("apagar_tudo", {}, ctx)
    assert "erro" in executar_ferramenta("ler_dispositivo", {"norma_id": "x"}, ctx)
    assert "erro" in executar_ferramenta("buscar_normas", {"consulta": "x", "orgaos": ["Marte"]}, ctx)


def test_listar_normas(ctx):
    r = executar_ferramenta("listar_normas", {"orgao": "TCM-PA"}, ctx)
    assert [n["id"] for n in r["normas"]] == ["in-22-2021-tcmpa"]


def test_carregar_skill_devolve_corpo(ctx):
    r = executar_ferramenta("carregar_skill", {"nome": "checklist"}, ctx)
    assert "| Item | Base normativa |" in r["skill"]


def test_gerar_documento_so_registra(ctx):
    r = executar_ferramenta("gerar_documento", {"tipo": "parecer", "titulo": "T", "conteudo_markdown": "# R"}, ctx)
    assert r["ok"] is True and ctx.documentos == [{"tipo": "parecer", "titulo": "T", "conteudo_markdown": "# R"}]


def test_declaracoes_validas_para_o_sdk():
    from google.genai import types

    nomes = [types.FunctionDeclaration(**d).name for d in DECLARACOES]
    assert nomes == ["buscar_normas", "ler_dispositivo", "listar_normas", "carregar_skill", "gerar_documento"]


@pytest.mark.parametrize("artigo", ["125", "art. 125", "125º", " 125 "])
def test_ler_dispositivo_normaliza_numero_do_artigo(ctx, artigo):  # revisão M1 (promovida)
    r = executar_ferramenta("ler_dispositivo", {"norma_id": "lei-14133-2021", "artigo": artigo}, ctx)
    assert r["resultados"][0]["artigo"] == "125"
