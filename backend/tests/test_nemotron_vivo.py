"""Teste com o Nemotron de verdade (API da NVIDIA; gratuita na camada de testes). Só roda com SEINFRA_TESTE_VIVO=1."""

import os

import pytest

from seinfra.agente.ferramentas import DECLARACOES
from seinfra.agente.llm import FimModelo, PedidoFerramenta, RespostaFerramenta, RodadaBruta, TextoParcial, Turno
from seinfra.agente.openai_compat import OpenAICompativelLLM, criar_cliente_openai
from seinfra.config import Settings

pytestmark = pytest.mark.skipif(os.environ.get("SEINFRA_TESTE_VIVO") != "1", reason="teste ao vivo (SEINFRA_TESTE_VIVO=1)")

SISTEMA = "Você é um assistente de testes. Responda em português."


def test_nemotron_responde_e_chama_ferramenta():
    s = Settings()
    cliente = criar_cliente_openai(s.nemotron_base_url, s.nvidia_api_key or "via-proxy", s.llm_timeout_s)
    llm = OpenAICompativelLLM(cliente, "Nemotron", {"consulta": False, "analise": True, "parecer": True})
    listar = [d for d in DECLARACOES if d["name"] == "listar_normas"]
    turnos = [Turno("usuario", texto="Use a ferramenta listar_normas e depois diga, em uma frase, quantas normas vieram.")]
    ev = list(llm.gerar(SISTEMA, turnos, listar, s.nemotron_chat_model, esforco="analise"))
    pedidos = [e.chamada for e in ev if isinstance(e, PedidoFerramenta)]
    [bruto] = [e.conteudo for e in ev if isinstance(e, RodadaBruta)]
    assert [p.nome for p in pedidos] == ["listar_normas"] and isinstance(ev[-1], FimModelo)

    turnos += [Turno("modelo", chamadas=pedidos, bruto=bruto),
               Turno("ferramenta", respostas=[RespostaFerramenta("listar_normas", {"normas": [{"id": "lei-14133-2021"}, {"id": "in-22-2021-tcmpa"}]}, pedidos[0].id)])]
    ev2 = list(llm.gerar(SISTEMA, turnos, listar, s.nemotron_chat_model))
    texto = "".join(e.texto for e in ev2 if isinstance(e, TextoParcial))
    assert texto.strip() and isinstance(ev2[-1], FimModelo)
