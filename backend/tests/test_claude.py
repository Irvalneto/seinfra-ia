import json
from types import SimpleNamespace as NS

import anthropic
import httpx
import pytest

from seinfra.agente.claude import (AVISO_FALLBACK, AVISO_TRUNCADA_CLAUDE, ERRO_CLAUDE, ERRO_COTA_CLAUDE,
                                   ERRO_FERRAMENTA_INVALIDA, ERRO_RECUSA, ERRO_SEM_RESPOSTA_CLAUDE, ClaudeLLM,
                                   criar_cliente_claude)
from seinfra.agente.ferramentas import DECLARACOES
from seinfra.agente.llm import (AvisoModelo, ChamadaFerramenta, ErroModelo, FimModelo, PedidoFerramenta,
                                RespostaFerramenta, RodadaBruta, TextoParcial, Turno)

ESFORCOS = {"consulta": "low", "analise": "medium", "parecer": "high"}
MODELO = "claude-opus-5-5"


def _texto(t):
    return NS(type="text", text=t)


def _tool(nome, entrada, id_="toolu_1"):
    return NS(type="tool_use", id=id_, name=nome, input=entrada)


def _final(*blocos, motivo="end_turn", modelo=MODELO, iteracoes=None):
    return NS(content=list(blocos), stop_reason=motivo, model=modelo, usage=NS(iterations=iteracoes))


class _Stream:
    def __init__(self, eventos, final):
        self.eventos, self.final = eventos, final

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def __iter__(self):
        for e in self.eventos:
            if isinstance(e, BaseException):
                raise e
            yield e

    def get_final_message(self):
        return self.final


class ClienteClaudeFalso:
    """Imita client.beta.messages.stream: cada item do roteiro é (eventos, mensagem final) ou uma exceção."""

    def __init__(self, roteiro):
        self.roteiro, self.pedidos = list(roteiro), []
        self.beta = NS(messages=self)

    def stream(self, **kw):
        self.pedidos.append(kw)
        item = self.roteiro.pop(0)
        if isinstance(item, BaseException):
            raise item
        return _Stream(*item)


def erro_api(cls, status, corpo="erro"):
    resp = httpx.Response(status, request=httpx.Request("POST", "https://api.anthropic.com/v1/messages"))
    return cls(corpo, response=resp, body=None)


def _llm(roteiro, dormidas=None):
    cli = ClienteClaudeFalso(roteiro)
    return ClaudeLLM(cli, ESFORCOS, dormir=(dormidas.append if dormidas is not None else lambda s: None)), cli


def _gerar(llm, turnos=None, ferramentas=(), esforco=None):
    return list(llm.gerar("SISTEMA", turnos or [Turno("usuario", texto="oi")], list(ferramentas), MODELO, esforco=esforco))


def test_texto_em_streaming_e_rodada_bruta():
    final = _final(_texto("Olá mundo"))
    llm, _ = _llm([([_texto("Olá"), _texto(" mundo")], final)])
    assert _gerar(llm) == [TextoParcial("Olá"), TextoParcial(" mundo"), RodadaBruta(final.content), FimModelo()]


def test_pedido_leva_esforco_modelo_e_sem_temperatura():
    llm, cli = _llm([([], _final(_texto("ok")))])
    _gerar(llm, esforco="parecer")
    kw = cli.pedidos[0]
    assert kw["output_config"] == {"effort": "high"} and kw["model"] == MODELO and kw["max_tokens"] == 64000
    assert "temperature" not in kw and "top_p" not in kw and kw["system"] == "SISTEMA"
    assert kw["thinking"] == {"type": "adaptive"} and kw["fallbacks"] == "default"
    assert kw["betas"] == ["server-side-fallback-2026-07-01"] and kw["cache_control"] == {"type": "ephemeral"}


def test_sem_esforco_usa_o_de_consulta():
    llm, cli = _llm([([], _final(_texto("ok")))])
    _gerar(llm)
    assert cli.pedidos[0]["output_config"] == {"effort": "low"}


def test_ferramentas_convertidas_para_input_schema():
    llm, cli = _llm([([], _final(_texto("ok")))])
    _gerar(llm, ferramentas=DECLARACOES)
    d = DECLARACOES[0]
    assert cli.pedidos[0]["tools"][0] == {"name": d["name"], "description": d["description"],
                                          "input_schema": d["parameters"], "eager_input_streaming": True}


def test_sem_ferramentas_nao_envia_tools():
    llm, cli = _llm([([], _final(_texto("ok")))])
    _gerar(llm)
    assert "tools" not in cli.pedidos[0]


def test_tool_use_vira_pedido_com_id():
    entrada = {"norma_id": "lei-14133-2021", "artigo": "125"}
    llm, _ = _llm([([], _final(_tool("ler_dispositivo", entrada), motivo="tool_use"))])
    ev = _gerar(llm, ferramentas=DECLARACOES)
    assert PedidoFerramenta(ChamadaFerramenta("ler_dispositivo", entrada, "toolu_1")) in ev


def test_turno_modelo_com_bruto_e_reenviado_intacto():
    bruto = [NS(type="thinking", thinking="", signature="sig"), _tool("listar_normas", {})]
    turnos = [Turno("usuario", texto="liste"), Turno("modelo", chamadas=[ChamadaFerramenta("listar_normas", {}, "toolu_1")], bruto=bruto),
              Turno("ferramenta", respostas=[RespostaFerramenta("listar_normas", {"normas": []}, "toolu_1")])]
    llm, cli = _llm([([], _final(_texto("ok")))])
    _gerar(llm, turnos=turnos)
    assert cli.pedidos[0]["messages"][1] == {"role": "assistant", "content": bruto}


def test_turno_sem_bruto_reconstroi_tool_use_e_tool_result_com_mesmo_id():
    turnos = [Turno("usuario", texto="liste"), Turno("modelo", texto="Vou listar.", chamadas=[ChamadaFerramenta("listar_normas", {})]),
              Turno("ferramenta", respostas=[RespostaFerramenta("listar_normas", {"normas": ["á"]})])]
    llm, cli = _llm([([], _final(_texto("ok")))])
    _gerar(llm, turnos=turnos)
    msgs = cli.pedidos[0]["messages"]
    assert [m["role"] for m in msgs] == ["user", "assistant", "user"]
    texto, uso = msgs[1]["content"]
    assert texto == {"type": "text", "text": "Vou listar."} and uso["type"] == "tool_use" and uso["name"] == "listar_normas"
    resultado = msgs[2]["content"][0]
    assert resultado["type"] == "tool_result" and resultado["tool_use_id"] == uso["id"]
    assert json.loads(resultado["content"]) == {"normas": ["á"]}


def test_bruto_do_gemini_na_chamada_e_ignorado():
    turnos = [Turno("usuario", texto="liste"),
              Turno("modelo", chamadas=[ChamadaFerramenta("listar_normas", {"x": 1}, "c1", bruto=object())]),
              Turno("ferramenta", respostas=[RespostaFerramenta("listar_normas", {}, "c1")])]
    llm, cli = _llm([([], _final(_texto("ok")))])
    _gerar(llm, turnos=turnos)
    assert cli.pedidos[0]["messages"][1]["content"] == [{"type": "tool_use", "id": "c1", "name": "listar_normas", "input": {"x": 1}}]


def test_turno_de_usuario_vazio_nao_e_enviado():
    llm, cli = _llm([([], _final(_texto("ok")))])
    _gerar(llm, turnos=[Turno("usuario", texto=""), Turno("usuario", texto="oi")])
    assert cli.pedidos[0]["messages"] == [{"role": "user", "content": "oi"}]


def test_max_tokens_avisa_e_nao_emite_ferramenta():
    final = _final(_texto("Parte"), _tool("ler_dispositivo", {"norma_id": "x"}), motivo="max_tokens")
    llm, _ = _llm([([_texto("Parte")], final)])
    ev = _gerar(llm, ferramentas=DECLARACOES)
    assert ev == [TextoParcial("Parte"), AvisoModelo(AVISO_TRUNCADA_CLAUDE), RodadaBruta(final.content), FimModelo()]


def test_recusa_vira_erro_definitivo():
    llm, _ = _llm([([], _final(motivo="refusal"))])
    with pytest.raises(ErroModelo) as e:
        _gerar(llm)
    assert e.value.mensagem_usuario == ERRO_RECUSA and e.value.temporario is False and not e.value.sobrecarga


def test_fallback_do_servidor_avisa_modelo_que_respondeu():
    final = _final(_texto("ok"), modelo="claude-opus-4-8", iteracoes=[NS(type="message"), NS(type="fallback_message")])
    llm, _ = _llm([([_texto("ok")], final)])
    ev = _gerar(llm)
    assert AvisoModelo(AVISO_FALLBACK.format(pedido=MODELO, servido="claude-opus-4-8")) in ev


def test_sem_fallback_sem_aviso():
    llm, _ = _llm([([_texto("ok")], _final(_texto("ok"), iteracoes=[NS(type="message")]))])
    assert not any(isinstance(e, AvisoModelo) for e in _gerar(llm))


@pytest.mark.parametrize("entrada", [{"norma_id": "x"}, "abc", None])
def test_entrada_de_ferramenta_invalida(entrada):
    llm, cli = _llm([([], _final(_tool("ler_dispositivo", entrada), motivo="tool_use"))] * 3)
    with pytest.raises(ErroModelo) as e:
        _gerar(llm, ferramentas=DECLARACOES)
    assert e.value.mensagem_usuario == ERRO_FERRAMENTA_INVALIDA and e.value.temporario is True


def test_json_ilegivel_no_stream_e_invalido():
    llm, _ = _llm([([ValueError("json")], _final())] * 3)
    with pytest.raises(ErroModelo) as e:
        _gerar(llm, ferramentas=DECLARACOES)
    assert e.value.mensagem_usuario == ERRO_FERRAMENTA_INVALIDA


def test_sobrecarga_repete_duas_vezes_e_sinaliza_sobrecarga():
    dormidas = []
    llm, cli = _llm([erro_api(anthropic.OverloadedError, 529)] * 3, dormidas)
    with pytest.raises(ErroModelo) as e:
        _gerar(llm)
    assert dormidas == [2, 5] and len(cli.pedidos) == 3
    assert e.value.sobrecarga is True and e.value.mensagem_usuario == ERRO_SEM_RESPOSTA_CLAUDE


def test_sobrecarga_seguida_de_sucesso():
    llm, cli = _llm([erro_api(anthropic.InternalServerError, 500), ([_texto("ok")], _final(_texto("ok")))])
    assert TextoParcial("ok") in _gerar(llm) and len(cli.pedidos) == 2


def test_tempo_esgotado_e_sobrecarga():
    req = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    llm, _ = _llm([anthropic.APITimeoutError(request=req)] * 3)
    with pytest.raises(ErroModelo) as e:
        _gerar(llm)
    assert e.value.sobrecarga is True


def test_cota_nao_repete():
    llm, cli = _llm([erro_api(anthropic.RateLimitError, 429)])
    with pytest.raises(ErroModelo) as e:
        _gerar(llm)
    assert len(cli.pedidos) == 1 and e.value.sobrecarga is True and e.value.mensagem_usuario == ERRO_COTA_CLAUDE


def test_erro_nao_repete_depois_de_texto_emitido():
    llm, cli = _llm([([_texto("Começo"), erro_api(anthropic.APIStatusError, 529)], _final())])
    recebidos = []
    with pytest.raises(ErroModelo) as e:
        for ev in llm.gerar("s", [Turno("usuario", texto="oi")], [], MODELO):
            recebidos.append(ev)
    assert recebidos == [TextoParcial("Começo")] and len(cli.pedidos) == 1 and e.value.sobrecarga is True


def test_erro_definitivo_nao_vaza_detalhes():
    llm, cli = _llm([erro_api(anthropic.AuthenticationError, 401, corpo="sk-ant-segredo req_123")])
    with pytest.raises(ErroModelo) as e:
        _gerar(llm)
    m = e.value.mensagem_usuario
    assert m == ERRO_CLAUDE.format(status=401) and "sk-ant" not in m and "req_" not in m
    assert e.value.temporario is False and len(cli.pedidos) == 1


def test_cliente_claude_tem_timeout_e_sem_repeticoes_do_sdk():
    cli = criar_cliente_claude(NS(anthropic_api_key="via-proxy", llm_timeout_s=30))
    assert cli.timeout == 30 and cli.max_retries == 0


# --- revisão final do Plano 5 ---

def _sse_erro(tipo):
    """Erro que chega como evento SSE depois do 200: o SDK levanta APIStatusError com status_code 200."""
    resp = httpx.Response(200, request=httpx.Request("POST", "https://api.anthropic.com/v1/messages"))
    return anthropic.APIStatusError(tipo, response=resp, body={"type": "error", "error": {"type": tipo, "message": "x"}})


def test_sobrecarga_em_evento_sse_depois_do_200_e_sobrecarga_e_repete():  # revisão final I1
    dormidas = []
    llm, cli = _llm([([_sse_erro("overloaded_error")], _final())] * 3, dormidas)
    with pytest.raises(ErroModelo) as e:
        _gerar(llm)
    assert e.value.sobrecarga is True and e.value.mensagem_usuario == ERRO_SEM_RESPOSTA_CLAUDE
    assert dormidas == [2, 5] and "200" not in e.value.mensagem_usuario


def test_cota_em_evento_sse_nao_repete():  # revisão final I1
    llm, cli = _llm([([_sse_erro("rate_limit_error")], _final())])
    with pytest.raises(ErroModelo) as e:
        _gerar(llm)
    assert e.value.sobrecarga is True and e.value.mensagem_usuario == ERRO_COTA_CLAUDE and len(cli.pedidos) == 1


def test_sem_ferramentas_com_historico_de_ferramentas_declara_e_desliga():  # revisão final I2
    turnos = [Turno("usuario", texto="liste"), Turno("modelo", chamadas=[ChamadaFerramenta("listar_normas", {}, "t1")]),
              Turno("ferramenta", respostas=[RespostaFerramenta("listar_normas", {}, "t1")])]
    llm, cli = _llm([([], _final(_texto("ok")))])
    _gerar(llm, turnos=turnos)
    kw = cli.pedidos[0]
    assert [t["name"] for t in kw["tools"]] == ["listar_normas"] and kw["tool_choice"] == {"type": "none"}


def test_fallback_no_meio_so_usa_ferramentas_e_raciocinio_depois_da_fronteira():  # revisão final I3
    fb = NS(type="fallback", from_=NS(model=MODELO), to=NS(model="claude-opus-5"))
    antes_tool = _tool("ler_dispositivo", {"norma_id": "x"}, "toolu_a")
    pensou = NS(type="thinking", thinking="", signature="s")
    texto = _texto("Parte")
    depois = _tool("ler_dispositivo", {"norma_id": "lei-14133-2021", "artigo": "125"}, "toolu_b")
    final = _final(pensou, texto, antes_tool, fb, depois, motivo="tool_use", modelo="claude-opus-5",
                   iteracoes=[NS(type="message"), NS(type="fallback_message")])
    llm, _ = _llm([([texto], final)])
    ev = _gerar(llm, ferramentas=DECLARACOES)
    assert [e.chamada.id for e in ev if isinstance(e, PedidoFerramenta)] == ["toolu_b"]
    [bruto] = [e.conteudo for e in ev if isinstance(e, RodadaBruta)]
    assert bruto == [texto, fb, depois]


def test_aviso_de_fallback_sai_mesmo_quando_a_rodada_termina_em_recusa():  # revisão final I4
    fb = NS(type="fallback", from_=NS(model=MODELO), to=NS(model="claude-opus-5"))
    final = _final(fb, _texto("mais"), motivo="refusal", modelo="claude-opus-5",
                   iteracoes=[NS(type="message"), NS(type="fallback_message")])
    llm, _ = _llm([([NS(type="content_block_start", content_block=fb), _texto("mais")], final)])
    recebidos = []
    with pytest.raises(ErroModelo):
        for e in llm.gerar("s", [Turno("usuario", texto="oi")], [], MODELO):
            recebidos.append(e)
    avisos = [e for e in recebidos if isinstance(e, AvisoModelo)]
    assert avisos == [AvisoModelo(AVISO_FALLBACK.format(pedido=MODELO, servido="claude-opus-5"))]


def test_aviso_de_fallback_sai_antes_de_erro_de_rede():  # revisão final I4
    fb = NS(type="fallback", from_=NS(model=MODELO), to=NS(model="claude-opus-5"))
    req = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    llm, _ = _llm([([NS(type="content_block_start", content_block=fb), _texto("mais"),
                     anthropic.APIConnectionError(request=req)], _final())])
    recebidos = []
    with pytest.raises(ErroModelo):
        for e in llm.gerar("s", [Turno("usuario", texto="oi")], [], MODELO):
            recebidos.append(e)
    assert AvisoModelo(AVISO_FALLBACK.format(pedido=MODELO, servido="claude-opus-5")) in recebidos
