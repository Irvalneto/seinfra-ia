"""Teste com o Claude de verdade: gasta centavos de crédito. Só roda com SEINFRA_TESTE_VIVO=1."""

import os

import pytest

from seinfra.agente.claude import ClaudeLLM, criar_cliente_claude
from seinfra.agente.ferramentas import DECLARACOES
from seinfra.agente.llm import FimModelo, PedidoFerramenta, RespostaFerramenta, RodadaBruta, TextoParcial, Turno
from seinfra.config import Settings

pytestmark = pytest.mark.skipif(os.environ.get("SEINFRA_TESTE_VIVO") != "1", reason="teste ao vivo (SEINFRA_TESTE_VIVO=1)")


def test_claude_responde_e_chama_ferramenta():
    s = Settings()
    s.anthropic_api_key = s.anthropic_api_key or "via-proxy"
    llm = ClaudeLLM(criar_cliente_claude(s), {"consulta": "low", "analise": "medium", "parecer": "high"})
    listar = [d for d in DECLARACOES if d["name"] == "listar_normas"]
    turnos = [Turno("usuario", texto="Use a ferramenta listar_normas e depois diga, em uma frase, quantas normas vieram.")]
    ev = list(llm.gerar("Você é um assistente de testes. Responda em português.", turnos, listar, s.claude_chat_model))
    pedidos = [e.chamada for e in ev if isinstance(e, PedidoFerramenta)]
    [bruto] = [e.conteudo for e in ev if isinstance(e, RodadaBruta)]
    assert [p.nome for p in pedidos] == ["listar_normas"] and isinstance(ev[-1], FimModelo)

    # segunda rodada: o conteúdo bruto (com o raciocínio) volta intacto, mais o resultado da ferramenta
    turnos += [Turno("modelo", chamadas=pedidos, bruto=bruto),
               Turno("ferramenta", respostas=[RespostaFerramenta("listar_normas", {"normas": [{"id": "lei-14133-2021"}, {"id": "in-22-2021-tcmpa"}]}, pedidos[0].id)])]
    ev2 = list(llm.gerar("Você é um assistente de testes. Responda em português.", turnos, listar, s.claude_chat_model))
    texto = "".join(e.texto for e in ev2 if isinstance(e, TextoParcial))
    assert texto.strip() and isinstance(ev2[-1], FimModelo)
