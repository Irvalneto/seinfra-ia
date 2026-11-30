import pytest

from seinfra.agente.agente import Agente
from seinfra.agente.harness import HARNESS_PADRAO, carregar_harness
from seinfra.agente.llm import ChamadaFerramenta, ErroModelo, FimModelo, ModeloFalso, PedidoFerramenta, TextoParcial
from seinfra.agente.textos import AVISO_MINUTA
from seinfra.busca.embeddings import FakeEmbedder
from seinfra.config import Settings


@pytest.fixture
def agente(db_mini):
    def fabrica(modelo, **kw):
        return Agente(modelo, carregar_harness(HARNESS_PADRAO), db_mini, FakeEmbedder(), Settings(), **kw)
    return fabrica


def _pedir(nome, **args):
    return [PedidoFerramenta(ChamadaFerramenta(nome, args, id=f"id-{nome}")), FimModelo()]


def _texto(t):
    return [TextoParcial(t), FimModelo()]


def test_responde_com_ferramenta_e_cita_o_que_leu(agente):
    modelo = ModeloFalso([_pedir("ler_dispositivo", norma_id="lei-14133-2021", artigo="125"),
                          _texto("O limite é de 25%, conforme o art. 125 da Lei 14.133.")])
    ev = list(agente(modelo).responder("qual o limite do aditivo?", []))
    fim = ev[-1]
    assert fim.tipo == "fim" and fim.completa and fim.resposta.startswith("O limite é de 25%")
    assert [c["artigo"] for c in fim.citacoes] == ["125"] and fim.avisos == []
    assert [e.tipo for e in ev].count("ferramenta") == 1 and "citacoes" in [e.tipo for e in ev]
    # a resposta da ferramenta voltou ao modelo com o mesmo id
    resp = modelo.chamadas[1]["turnos"][-1].respostas[0]
    assert resp.nome == "ler_dispositivo" and resp.id == "id-ler_dispositivo" and resp.resposta["resultados"]


def test_artigo_citado_sem_ter_sido_lido_gera_aviso(agente):
    fim = list(agente(ModeloFalso([_texto("Veja o art. 6 da Lei 14.133.")])).responder("o que é empreitada?", []))[-1]
    assert any("Citação não verificada no acervo: art. 6 da Lei nº 14.133" in a for a in fim.avisos)


def test_norma_fora_do_acervo_gera_aviso(agente):
    fim = list(agente(ModeloFalso([_texto("Conforme o art. 3º da Lei 8.496/2006, ...")])).responder("x", []))[-1]
    assert any("não está no acervo" in a and "8496" in a for a in fim.avisos)


def test_citacao_com_paragrafo_liga_a_norma_seguinte(agente):
    modelo = ModeloFalso([_pedir("ler_dispositivo", norma_id="lei-14133-2021", artigo="125"),
                          _texto("A IN 22/2021 trata do GEO-Obras; o art. 125, § 1º, da Lei 14.133 fixa o limite.")])
    fim = list(agente(modelo).responder("x", []))[-1]
    assert fim.avisos == []


def test_laco_de_ferramentas_para_em_8_rodadas(agente):
    modelo = ModeloFalso([_pedir("listar_normas")] * 8 + [_texto("Resumo.")])
    ev = list(agente(modelo).responder("x", []))
    assert [e.tipo for e in ev].count("ferramenta") == 8
    assert any("interrompida após 8 consultas" in a for a in ev[-1].avisos)
    assert modelo.chamadas[-1]["ferramentas"] == [] and len(modelo.chamadas) == 9


def test_erro_do_modelo_no_meio_vira_evento_de_erro(agente):
    erro = ErroModelo("O limite de uso do Gemini foi atingido. Tente de novo em alguns minutos.", True)
    ev = list(agente(ModeloFalso([[TextoParcial("Começo"), erro]])).responder("x", []))
    assert ev[-2].tipo == "erro" and ev[-2].temporario is True and ev[-1].completa is False


def test_historico_longo_e_cortado_mas_pergunta_atual_fica(agente):
    historico = [("usuario", "p" * 30_000), ("assistente", "r" * 30_000), ("usuario", "ultima anterior"), ("assistente", "ok")]
    modelo = ModeloFalso([_texto("ok")])
    list(agente(modelo, orcamento_historico=40_000).responder("PERGUNTA ATUAL", historico))
    turnos = modelo.chamadas[0]["turnos"]
    assert turnos[-1].texto == "PERGUNTA ATUAL" and turnos[-1].papel == "usuario"
    assert sum(len(t.texto or "") for t in turnos[:-1]) <= 40_000 and turnos[-2].texto == "ok"
    # a resposta do assistente que sobraria isolada no início sai: o Gemini espera começar pelo usuário
    assert [t.papel for t in turnos[:-1]] == ["usuario", "modelo"]


def test_norma_revogada_citada_gera_aviso_de_vigencia(agente):
    modelo = ModeloFalso([_pedir("ler_dispositivo", norma_id="lei-8666-1993", artigo="65"),
                          _texto("Para contratos antigos, vale o art. 65 da Lei 8.666.")])
    fim = list(agente(modelo).responder("x", []))[-1]
    assert any("revogada" in a and "Revogada pela Lei 14.133/2021" in a for a in fim.avisos)


def test_parecer_usa_modelo_pro_skill_e_termina_com_aviso_de_minuta(agente):
    modelo = ModeloFalso([_texto("## Ementa\nRegular.")])
    fim = list(agente(modelo).responder("faça um parecer", [], modo="parecer"))[-1]
    assert modelo.chamadas[0]["modelo"] == Settings().parecer_model
    assert "## Estrutura do parecer" in modelo.chamadas[0]["sistema"]
    assert fim.resposta.rstrip().endswith(AVISO_MINUTA)


def test_consulta_usa_modelo_flash(agente):
    modelo = ModeloFalso([_texto("ok")])
    list(agente(modelo).responder("x", []))
    assert modelo.chamadas[0]["modelo"] == Settings().chat_model


def test_documento_pedido_vai_para_o_fim(agente):
    modelo = ModeloFalso([_pedir("gerar_documento", tipo="parecer", titulo="Aditivo", conteudo_markdown="# R"),
                          _texto("Gerei a minuta.")])
    fim = list(agente(modelo).responder("gere o word", []))[-1]
    assert fim.documentos == [{"tipo": "parecer", "titulo": "Aditivo", "conteudo_markdown": "# R"}]
