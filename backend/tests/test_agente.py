import pytest

from types import SimpleNamespace

from seinfra.agente.agente import Agente, aviso_vigencia, esforco_do_modo
from seinfra.agente.harness import HARNESS_PADRAO, carregar_harness
from seinfra.agente.llm import AvisoModelo, ChamadaFerramenta, ErroModelo, FimModelo, ModeloFalso, PedidoFerramenta, RodadaBruta, TextoParcial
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
    aviso = next(a for a in fim.avisos if "8.666" in a)
    assert aviso == ("Art. 65 da Lei nº 8.666, de 21 de junho de 1993 — Revogada pela Lei 14.133/2021; "
                     "aplica-se apenas a contratos firmados sob sua vigência.")  # a situação não se repete


def test_aviso_de_vigencia_diz_a_situacao_quando_a_nota_nao_diz():
    r = SimpleNamespace(rotulo="Art. 3", norma_titulo="Ato nº 24, de 2021", situacao="parcialmente revogada",
                        nota_vigencia="Texto consolidado com o Ato 24/2021.")
    assert aviso_vigencia(r) == "Art. 3 da Ato nº 24, de 2021 (parcialmente revogada) — Texto consolidado com o Ato 24/2021."
    sem_nota = SimpleNamespace(rotulo="Art. 3", norma_titulo="Lei X", situacao="revogada", nota_vigencia="")
    assert aviso_vigencia(sem_nota) == "Art. 3 da Lei X: revogada."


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
    assert fim.documentos == [{"tipo": "parecer", "titulo": "Aditivo", "conteudo_markdown": "# R", "avisos": []}]


def test_artigo_inexistente_com_nome_qualificado_gera_aviso(agente):  # revisão final C1
    modelo = ModeloFalso([_pedir("ler_dispositivo", norma_id="lei-14133-2021", artigo="125"),
                          _texto("Veja o art. 999 da Lei Federal nº 14.133/2021.")])
    fim = list(agente(modelo).responder("x", []))[-1]
    assert any("art. 999" in a and "não verificada" in a for a in fim.avisos)


def test_artigo_lido_de_uma_norma_nao_valida_citacao_de_outra(agente):  # revisão final C1
    modelo = ModeloFalso([_pedir("ler_dispositivo", norma_id="in-22-2021-tcmpa", artigo="5"),
                          _texto("A IN 22/2021 trata do GEO-Obras. Já o art. 5º da Lei Federal nº 14.133/2021 dispõe sobre princípios.")])
    fim = list(agente(modelo).responder("x", []))[-1]
    assert any("art. 5 da Lei nº 14.133" in a for a in fim.avisos)
    assert ("in-22-2021-tcmpa", "5") not in [(c["norma_id"], c["artigo"]) for c in fim.citacoes]


def test_artigo_sem_norma_identificada_e_sem_leitura_gera_aviso(agente):  # revisão final C1
    fim = list(agente(ModeloFalso([_texto("Isso está no art. 77.")])).responder("x", []))[-1]
    assert any("art. 77 (norma não identificada)" in a for a in fim.avisos)


def test_citacao_dentro_do_documento_gerado_e_verificada(agente):  # revisão final C2
    md = "# Fundamentação\nNos termos do art. 999 da Lei 14.133, o aditivo é de 50%."
    modelo = ModeloFalso([_pedir("gerar_documento", tipo="parecer", titulo="T", conteudo_markdown=md),
                          _texto("Segue a minuta solicitada.")])
    fim = list(agente(modelo).responder("gere o parecer", [], modo="parecer"))[-1]
    assert any("art. 999" in a for a in fim.avisos)
    assert any("art. 999" in a for a in fim.documentos[0]["avisos"])


def test_resposta_vazia_do_modelo_e_incompleta(agente):  # revisão final I1
    ev = list(agente(ModeloFalso([[FimModelo()]])).responder("x", []))
    assert ev[-2].tipo == "erro" and ev[-1].completa is False


def test_historico_cortado_gera_aviso(agente):  # revisão final I4
    historico = [("usuario", "Analise: " + "x" * 400_000), ("assistente", "Análise feita.")]
    fim = list(agente(ModeloFalso([_texto("ok")])).responder("e o item 3?", historico))[-1]
    assert any("histórico da conversa não foi enviada" in a for a in fim.avisos)


def test_orcamento_padrao_comporta_documento_colado_grande(agente):  # revisão final I4
    historico = [("usuario", "Analise: " + "x" * 70_000), ("assistente", "Análise feita.")]
    modelo = ModeloFalso([_texto("ok")])
    fim = list(agente(modelo).responder("e o item 3?", historico))[-1]
    assert len(modelo.chamadas[0]["turnos"]) == 3 and fim.avisos == []


def test_sem_citacoes_quando_a_resposta_nao_cita_nada(agente):  # revisão M3 (promovida)
    modelo = ModeloFalso([_pedir("buscar_normas", consulta="medição"), _texto("Não encontrei isso no acervo.")])
    fim = list(agente(modelo).responder("x", []))[-1]
    assert fim.citacoes == []


@pytest.fixture
def agente_com_doc(db_mini):
    from seinfra.processos.extracao import Pagina
    from seinfra.processos.indice import gravar_paginas
    from tests.conftest import criar_documento

    _, did, _ = criar_documento(db_mini, paginas_total=20, status="pronto")
    gravar_paginas(db_mini, did, [Pagina(n, f"Conteúdo da página {n} do processo.", "texto") for n in range(1, 21)], FakeEmbedder())
    docs = [{"id": did, "nome_original": "processo.pdf", "tipo": "pdf", "status": "pronto", "paginas_total": 20,
             "paginas_processadas": 20, "expirado": False}]

    def responder(roteiro, pergunta="x"):
        modelo = ModeloFalso(roteiro)
        a = Agente(modelo, carregar_harness(HARNESS_PADRAO), db_mini, FakeEmbedder(), Settings())
        return list(a.responder(pergunta, [], documentos=docs)), modelo
    return responder, did


def test_pagina_citada_sem_leitura_gera_aviso(agente_com_doc):  # Review Focus 4
    responder, did = agente_com_doc
    ev, _ = responder([_pedir("ler_paginas", documento_id=did, inicio=3, fim=3), _texto("Conforme fls. 3 e fls. 230.")])
    avisos = ev[-1].avisos
    assert any("Página 230 do processo citada sem ter sido lida" in a for a in avisos)
    assert not any("Página 3 " in a for a in avisos)


def test_intervalo_de_folhas(agente_com_doc):
    responder, did = agente_com_doc
    ev, _ = responder([_pedir("ler_paginas", documento_id=did, inicio=10, fim=12), _texto("Ver fls. 10 a 12.")])
    assert ev[-1].avisos == []
    ev, _ = responder([_pedir("ler_paginas", documento_id=did, inicio=10, fim=12), _texto("Ver fls. 10-14.")])
    assert [a for a in ev[-1].avisos if "Página" in a] == [
        "Página 13 do processo citada sem ter sido lida. Confira antes de usar.",
        "Página 14 do processo citada sem ter sido lida. Confira antes de usar."]


def test_citacao_de_pagina_vai_para_citacoes_e_prompt_lista_documentos(agente_com_doc):
    responder, did = agente_com_doc
    ev, modelo = responder([_pedir("ler_paginas", documento_id=did, inicio=7, fim=7), _texto("A ART está na pág. 7.")])
    assert {"documento_id": did, "nome": "processo.pdf", "pagina": 7} in ev[-1].citacoes
    assert "## documentos_da_conversa" in modelo.chamadas[0]["sistema"] and "processo.pdf" in modelo.chamadas[0]["sistema"]
    assert "ler_paginas" in [d["name"] for d in modelo.chamadas[0]["ferramentas"]]


def test_sem_documentos_mencao_a_pagina_nao_gera_aviso(agente):
    fim = list(agente(ModeloFalso([_texto("Publicado no DOE, p. 12.")])).responder("x", []))[-1]
    assert not any("Página" in a for a in fim.avisos)


@pytest.mark.parametrize("texto, esperadas", [
    ("Conforme fls. 3 e 230.", [230]),
    ("Às fls. 3/6 consta o contrato.", [4, 5, 6]),
    ("Ver fls. 3, 7 e 8.", [7, 8]),
    ("Ver fls 230.", [230]),
    ("Folhas 3 a 5.", [4, 5]),
])
def test_formas_usuais_de_citar_folhas(agente_com_doc, texto, esperadas):  # revisão final #1
    responder, did = agente_com_doc
    ev, _ = responder([_pedir("ler_paginas", documento_id=did, inicio=3, fim=3), _texto(texto)])
    assert [a for a in ev[-1].avisos if "Página" in a] == [
        f"Página {n} do processo citada sem ter sido lida. Confira antes de usar." for n in esperadas]


def test_intervalo_longo_de_folhas_nao_lidas_gera_um_aviso(agente_com_doc):
    responder, did = agente_com_doc
    ev, _ = responder([_pedir("ler_paginas", documento_id=did, inicio=1, fim=3), _texto("Ver fls. 1 a 300.")])
    assert [a for a in ev[-1].avisos if "Página" in a] == [
        "Páginas 1 a 300 do processo citadas sem terem sido lidas por inteiro. Confira antes de usar."]


def test_esforco_por_modo():
    assert esforco_do_modo(None) == "consulta"
    assert esforco_do_modo("consulta") == "consulta"
    assert esforco_do_modo("analise") == "analise"
    for m in ("parecer", "checklist", "nota_tecnica"):
        assert esforco_do_modo(m) == "parecer"


def test_agente_passa_esforco_e_guarda_rodada_bruta(agente):
    modelo = ModeloFalso([[PedidoFerramenta(ChamadaFerramenta("listar_normas", {}, id="c1")), RodadaBruta(["bloco"]), FimModelo()],
                          _texto("Resumo.")])
    list(agente(modelo).responder("x", [], modo="checklist"))
    assert modelo.chamadas[0]["esforco"] == "parecer"
    turno_modelo = modelo.chamadas[1]["turnos"][-2]
    assert turno_modelo.papel == "modelo" and turno_modelo.bruto == ["bloco"]


def test_agente_com_provedor_usa_modelos_do_provedor(agente):
    from seinfra.agente.provedores import Provedor
    modelo = ModeloFalso([_texto("Resposta.")])
    list(agente(Provedor("claude", modelo, "c-consulta", "c-parecer")).responder("x", [], modo="parecer"))
    assert modelo.chamadas[0]["modelo"] == "c-parecer"
    modelo2 = ModeloFalso([_texto("Resposta.")])
    list(agente(Provedor("claude", modelo2, "c-consulta", "c-parecer")).responder("x", []))
    assert modelo2.chamadas[0]["modelo"] == "c-consulta"


# --- reserva entre provedores (Plano 5, Task 4) ---

def _provedores(roteiro_principal, roteiro_reserva):
    from seinfra.agente.provedores import Provedor
    p = Provedor("gemini", ModeloFalso(roteiro_principal), "g-flash", "g-pro")
    r = Provedor("claude", ModeloFalso(roteiro_reserva), "c-opus", "c-opus-p")
    return p, r


def _sobrecarga():
    return ErroModelo("O Gemini não respondeu. Tente de novo.", True, sobrecarga=True)


def test_sobrecarga_na_segunda_rodada_recomeca_na_reserva(agente):
    from seinfra.agente.agente import AVISO_RESERVA_PROVEDOR
    p, r = _provedores([_pedir("ler_dispositivo", norma_id="lei-14133-2021", artigo="125"), [_sobrecarga()]],
                       [_pedir("ler_dispositivo", norma_id="lei-14133-2021", artigo="125"),
                        _texto("O limite é de 25%, conforme o art. 125 da Lei 14.133.")])
    ev = list(agente(p, reserva=r).responder("qual o limite?", []))
    fim = ev[-1]
    assert fim.completa and fim.resposta.startswith("O limite é de 25%")
    aviso = AVISO_RESERVA_PROVEDOR.format(principal="Gemini", modelo_principal="g-flash", reserva="Claude",
                                          modelo_reserva="c-opus")
    assert aviso in fim.avisos and [c["artigo"] for c in fim.citacoes] == ["125"]
    turnos = r.llm.chamadas[0]["turnos"]
    assert [t.papel for t in turnos] == ["usuario"] and turnos[0].texto == "qual o limite?"
    assert r.llm.chamadas[0]["modelo"] == "c-opus"


def test_leituras_da_tentativa_descartada_nao_contam_para_citacoes(agente):
    p, r = _provedores([_pedir("ler_dispositivo", norma_id="lei-14133-2021", artigo="125"), [_sobrecarga()]],
                       [_texto("Conforme o art. 125 da Lei 14.133, o limite é 25%.")])
    fim = list(agente(p, reserva=r).responder("x", []))[-1]
    assert any("Citação não verificada no acervo: art. 125" in a for a in fim.avisos)


def test_minuta_da_tentativa_descartada_nao_sai_duplicada(agente):
    doc = dict(tipo="parecer", titulo="Parecer", conteudo_markdown="Minuta.")
    p, r = _provedores([_pedir("gerar_documento", **doc), [_sobrecarga()]],
                       [_pedir("gerar_documento", **doc), _texto("Segue a minuta.")])
    fim = list(agente(p, reserva=r).responder("x", []))[-1]
    assert len(fim.documentos) == 1


def test_sem_troca_depois_de_texto_mostrado(agente):
    p, r = _provedores([[TextoParcial("Começo"), _sobrecarga()]], [])
    ev = list(agente(p, reserva=r).responder("x", []))
    assert ev[-2].tipo == "erro" and ev[-1].completa is False and r.llm.chamadas == []


def test_sem_troca_em_erro_que_nao_e_sobrecarga(agente):
    p, r = _provedores([[ErroModelo("x", False)]], [])
    ev = list(agente(p, reserva=r).responder("x", []))
    assert ev[-2].mensagem == "x" and r.llm.chamadas == []


def test_os_dois_falham_mostra_erro_da_reserva(agente):
    erro_reserva = ErroModelo("O Claude não respondeu. Tente de novo.", True, sobrecarga=True)
    p, r = _provedores([[_sobrecarga()]], [[erro_reserva]])
    ev = list(agente(p, reserva=r).responder("x", []))
    assert ev[-2].tipo == "erro" and ev[-2].mensagem == "O Claude não respondeu. Tente de novo."
    assert ev[-1].completa is False


def test_sem_reserva_comportamento_atual(agente):
    p, _ = _provedores([[_sobrecarga()]], [])
    ev = list(agente(p).responder("x", []))
    assert ev[-2].mensagem == "O Gemini não respondeu. Tente de novo." and ev[-1].completa is False


def test_aviso_de_modelo_da_tentativa_descartada_nao_fica(agente):
    p, r = _provedores([[AvisoModelo("aviso do principal"), _sobrecarga()]], [_texto("Resposta.")])
    fim = list(agente(p, reserva=r).responder("x", []))[-1]
    assert "aviso do principal" not in fim.avisos


def test_resposta_vazia_nao_culpa_o_gemini(agente):  # revisão final I5
    ev = list(agente(ModeloFalso([[FimModelo()]])).responder("x", []))
    assert ev[-2].tipo == "erro" and "Gemini" not in ev[-2].mensagem


def test_fim_registra_provedor_e_modelo_servido(agente):
    fim = list(agente(ModeloFalso([[TextoParcial("ok"), FimModelo(modelo="x/y")]])).responder("x", []))[-1]
    assert fim.provedor == "gemini" and fim.modelo == "x/y"


def test_fim_sem_modelo_servido_usa_o_configurado(agente):
    a = agente(ModeloFalso([_texto("ok")]))
    fim = list(a.responder("x", []))[-1]
    assert fim.provedor == "gemini" and fim.modelo == a.provedor.modelo_consulta


def test_fim_da_reserva_registra_a_reserva(agente):
    from seinfra.agente.provedores import Provedor

    a = agente(ModeloFalso([[ErroModelo("sobrecarga", True, sobrecarga=True)]]))
    a.reserva = Provedor("claude", ModeloFalso([[TextoParcial("ok"), FimModelo(modelo="r/1")]]), "c1", "c2")
    fim = list(a.responder("x", []))[-1]
    assert fim.provedor == "claude" and fim.modelo == "r/1"
