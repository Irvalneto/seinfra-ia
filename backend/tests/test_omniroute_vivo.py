"""Teste com o OmniRoute de verdade. Só roda com SEINFRA_TESTE_VIVO=1 e SEINFRA_OMNIROUTE_BASE_URL definida."""

import os

import pytest

from seinfra.agente.ferramentas import DECLARACOES
from seinfra.agente.llm import (
    FimModelo,
    PedidoFerramenta,
    RespostaFerramenta,
    RodadaBruta,
    TextoParcial,
    Turno,
)
from seinfra.agente.openai_compat import OpenAICompativelLLM, criar_cliente_openai
from seinfra.busca.embeddings import OmniRouteEmbedder
from seinfra.busca.identidade import criar_embedder
from seinfra.config import Settings
from seinfra.ocr import OmniRouteOcr

pytestmark = pytest.mark.skipif(
    os.environ.get("SEINFRA_TESTE_VIVO") != "1" or not os.environ.get("SEINFRA_OMNIROUTE_BASE_URL"),
    reason="teste ao vivo (SEINFRA_TESTE_VIVO=1 e SEINFRA_OMNIROUTE_BASE_URL)")

SISTEMA = "Você é um assistente de testes. Responda em português."


def _cliente(s: Settings):
    return criar_cliente_openai(s.omniroute_base_url, s.omniroute_api_key or "via-proxy", s.llm_timeout_s)


def test_omniroute_responde_e_chama_ferramenta():
    s = Settings()
    llm = OpenAICompativelLLM(_cliente(s), "OmniRoute", None, segurar_texto=s.omniroute_segurar_texto)
    listar = [d for d in DECLARACOES if d["name"] == "listar_normas"]
    turnos = [Turno("usuario", texto="Use a ferramenta listar_normas e depois diga, em uma frase, quantas normas vieram.")]
    ev = list(llm.gerar(SISTEMA, turnos, listar, s.omniroute_chat_model, esforco="analise"))
    pedidos = [e.chamada for e in ev if isinstance(e, PedidoFerramenta)]
    [bruto] = [e.conteudo for e in ev if isinstance(e, RodadaBruta)]
    assert [p.nome for p in pedidos] == ["listar_normas"] and isinstance(ev[-1], FimModelo)

    turnos += [Turno("modelo", chamadas=pedidos, bruto=bruto),
               Turno("ferramenta", respostas=[RespostaFerramenta("listar_normas", {"normas": [{"id": "lei-14133-2021"}, {"id": "in-22-2021-tcmpa"}]}, pedidos[0].id)])]
    ev2 = list(llm.gerar(SISTEMA, turnos, listar, s.omniroute_chat_model))
    texto = "".join(e.texto for e in ev2 if isinstance(e, TextoParcial))
    assert texto.strip() and isinstance(ev2[-1], FimModelo)


def _png_com_texto(texto: str) -> bytes:
    import fitz

    doc = fitz.open()
    pagina = doc.new_page(width=400, height=200)
    pagina.insert_text((30, 100), texto, fontsize=28, fontname="helv")
    png = pagina.get_pixmap(dpi=150).tobytes("png")
    doc.close()
    return png


def test_omniroute_ocr_le_pagina_png():
    s = Settings()
    ocr = OmniRouteOcr(_cliente(s), s.omniroute_ocr_model)
    assert "Art" in ocr.texto_da_pagina(_png_com_texto("Art. 1º Teste"))


def test_omniroute_embeddings_em_lote_com_a_dimensao_configurada():
    s = Settings()
    if not s.omniroute_embed_model:
        pytest.skip("SEINFRA_OMNIROUTE_EMBED_MODEL não definida")
    # sempre o embedder do OmniRoute, qualquer que seja SEINFRA_EMBEDDINGS
    emb = criar_embedder(s.model_copy(update={"embeddings": "omniroute"}), cliente_omniroute=_cliente(s))
    assert isinstance(emb, OmniRouteEmbedder)
    vetores = emb.embed_documentos(["Art. 1º Teste", "Dispensa de licitação"])
    assert len(vetores) == 2 and all(len(v) == s.embed_dim for v in vetores)
