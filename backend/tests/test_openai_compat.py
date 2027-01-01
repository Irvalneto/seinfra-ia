import json
from types import SimpleNamespace as NS

import httpx
import openai
import pytest

from seinfra.agente.ferramentas import DECLARACOES
from seinfra.agente.llm import (
    ESPERAS_REPETICAO,
    AvisoModelo,
    ChamadaFerramenta,
    ErroModelo,
    FimModelo,
    PedidoFerramenta,
    RespostaFerramenta,
    RodadaBruta,
    TextoParcial,
    Turno,
)
from seinfra.agente.openai_compat import (
    AVISO_RACIOCINIO,
    AVISO_TRUNCADA,
    ERRO_COTA,
    ERRO_CREDITO,
    ERRO_FERRAMENTA_INVALIDA,
    ERRO_FILTRO,
    ERRO_SEM_RESPOSTA,
    ERRO_STATUS,
    MAX_TOKENS,
    OpenAICompativelLLM,
    criar_cliente_openai,
)

MODELO = "nvidia/nemotron-3-ultra-550b-a55b"
ROTULO = "Nemotron"
RACIOCINIO = {"consulta": False, "analise": True, "parecer": True}
LER = next(d for d in DECLARACOES if d["name"] == "ler_dispositivo")  # required: norma_id, artigo


def _chunk(content=None, reasoning=None, tool_calls=None, fim=None, model=None):
    return NS(model=model, choices=[NS(delta=NS(content=content, reasoning_content=reasoning, tool_calls=tool_calls),
                                       finish_reason=fim)])


def _tc(index, id_=None, nome=None, args=None):
    return NS(index=index, id=id_, type="function" if id_ else None, function=NS(name=nome, arguments=args))


class _Stream:
    def __init__(self, chunks):
        self.chunks = chunks

    def __iter__(self):
        for c in self.chunks:
            if isinstance(c, BaseException):
                raise c
            yield c


class ClienteOpenAIFalso:
    """Imita client.chat.completions.create(stream=True): cada item do roteiro é uma lista de chunks ou uma exceção."""

    def __init__(self, roteiro):
        self.roteiro, self.pedidos = list(roteiro), []
        self.chat = NS(completions=self)

    def create(self, **kw):
        self.pedidos.append(kw)
        item = self.roteiro.pop(0)
        if isinstance(item, BaseException):
            raise item
        return _Stream(item)


def erro_api(cls, status, corpo="corpo-secreto req_123"):
    resp = httpx.Response(status, request=httpx.Request("POST", "https://x/v1/chat/completions"),
                          headers={"x-request-id": "req_123"})
    return cls(corpo, response=resp, body={"detail": corpo})


def _llm(roteiro, dormidas=None, raciocinio=RACIOCINIO, segurar_texto=False):
    cli = ClienteOpenAIFalso(roteiro)
    return OpenAICompativelLLM(cli, ROTULO, raciocinio,
                               dormir=(dormidas.append if dormidas is not None else lambda s: None),
                               segurar_texto=segurar_texto), cli


def _gerar(llm, turnos=None, ferramentas=(), esforco=None):
    return list(llm.gerar("S", turnos or [Turno("usuario", texto="oi")], list(ferramentas), MODELO, esforco=esforco))


def _textos(eventos):
    return "".join(e.texto for e in eventos if isinstance(e, TextoParcial))


def test_texto_em_partes_e_fim():
    llm, _ = _llm([[_chunk("Olá, "), _chunk("mundo"), _chunk(fim="stop")]])
    assert _gerar(llm) == [TextoParcial("Olá, "), TextoParcial("mundo"),
                           RodadaBruta({"role": "assistant", "content": "Olá, mundo"}), FimModelo()]


def test_pedido_tem_sistema_ferramentas_e_raciocinio():
    llm, cli = _llm([[_chunk("ok", fim="stop")], [_chunk("ok", fim="stop")]])
    _gerar(llm, ferramentas=DECLARACOES, esforco="consulta")
    _gerar(llm, esforco="parecer")
    kw = cli.pedidos[0]
    assert kw["messages"][0] == {"role": "system", "content": "S"}
    assert kw["messages"][1] == {"role": "user", "content": "oi"}
    assert kw["stream"] is True and kw["max_tokens"] == MAX_TOKENS == 16384 and kw["model"] == MODELO
    d = DECLARACOES[0]
    assert kw["tools"][0] == {"type": "function", "function": {"name": d["name"], "description": d["description"],
                                                               "parameters": d["parameters"]}}
    assert kw["extra_body"]["chat_template_kwargs"]["enable_thinking"] is False
    assert cli.pedidos[1]["extra_body"]["chat_template_kwargs"]["enable_thinking"] is True
    assert "tools" not in cli.pedidos[1]


def test_sem_esforco_usa_o_de_consulta():
    llm, cli = _llm([[_chunk("ok", fim="stop")]])
    _gerar(llm)
    assert cli.pedidos[0]["extra_body"]["chat_template_kwargs"]["enable_thinking"] is False


def test_raciocinio_nunca_vira_texto():
    llm, _ = _llm([[_chunk(reasoning="pensando"), _chunk(reasoning=" mais"), _chunk("Resposta", fim="stop")]])
    ev = _gerar(llm)
    assert _textos(ev) == "Resposta"
    [bruto] = [e.conteudo for e in ev if isinstance(e, RodadaBruta)]
    assert "pensando" not in json.dumps(bruto)


def test_think_no_content_e_filtrado():
    llm, _ = _llm([[_chunk("<thi"), _chunk("nk>segredo</th"), _chunk("ink>Resposta"), _chunk(fim="stop")]])
    ev = _gerar(llm)
    assert _textos(ev) == "Resposta"
    assert all("segredo" not in e.texto for e in ev if isinstance(e, TextoParcial))
    [bruto] = [e.conteudo for e in ev if isinstance(e, RodadaBruta)]
    assert bruto["content"] == "Resposta"


def test_texto_que_comeca_parecido_com_think_nao_some():
    llm, _ = _llm([[_chunk("<t"), _chunk("abela>"), _chunk(fim="stop")]])
    assert _textos(_gerar(llm)) == "<tabela>"


def test_ferramentas_em_pedacos_e_paralelas():
    chunks = [
        _chunk(tool_calls=[_tc(0, "c0", "ler_dispositivo", '{"norma_id": "lei-')]),
        _chunk(tool_calls=[_tc(1, "c1", "ler_dispositivo", '{"norma_id": "lei-14133')]),
        _chunk(tool_calls=[_tc(0, args='14133-2021", "artigo": "125"}')]),
        _chunk(tool_calls=[_tc(1, args='-2021", "artigo": "126"}')]),
        _chunk(fim="tool_calls"),
    ]
    llm, _ = _llm([chunks])
    ev = _gerar(llm, ferramentas=[LER])
    pedidos = [e.chamada for e in ev if isinstance(e, PedidoFerramenta)]
    assert pedidos == [ChamadaFerramenta("ler_dispositivo", {"norma_id": "lei-14133-2021", "artigo": "125"}, "c0"),
                       ChamadaFerramenta("ler_dispositivo", {"norma_id": "lei-14133-2021", "artigo": "126"}, "c1")]
    [bruto] = [e.conteudo for e in ev if isinstance(e, RodadaBruta)]
    assert [c["id"] for c in bruto["tool_calls"]] == ["c0", "c1"]
    assert bruto["tool_calls"][0] == {"id": "c0", "type": "function", "function": {
        "name": "ler_dispositivo", "arguments": '{"norma_id": "lei-14133-2021", "artigo": "125"}'}}
    assert isinstance(ev[-1], FimModelo)


@pytest.mark.parametrize("args", ['{"norma_id": ', '["lei-14133-2021"]', '{"norma_id": "lei-14133-2021"}'])
def test_argumentos_ilegiveis_ou_incompletos_nao_rodam(args):
    rodada = [_chunk(tool_calls=[_tc(0, "c0", "ler_dispositivo", args)]), _chunk(fim="tool_calls")]
    llm, cli = _llm([rodada] * (len(ESPERAS_REPETICAO) + 1))  # erro temporário: repete antes de desistir
    eventos = []
    with pytest.raises(ErroModelo) as e:
        eventos.extend(llm.gerar("S", [Turno("usuario", texto="oi")], [LER], MODELO))  # o que saiu antes do erro fica
    assert e.value.mensagem_usuario == ERRO_FERRAMENTA_INVALIDA.format(rotulo=ROTULO) and e.value.temporario
    assert not any(isinstance(x, PedidoFerramenta) for x in eventos) and len(cli.pedidos) == len(ESPERAS_REPETICAO) + 1


def test_length_avisa_e_nao_roda_ferramenta():
    chunks = [_chunk("Começo"), _chunk(tool_calls=[_tc(0, "c0", "ler_dispositivo", '{"norma_id": "lei')]),
              _chunk(fim="length")]
    llm, _ = _llm([chunks])
    ev = _gerar(llm, ferramentas=[LER])
    assert _textos(ev) == "Começo"
    assert AvisoModelo(AVISO_TRUNCADA.format(rotulo=ROTULO)) in ev
    assert not any(isinstance(e, PedidoFerramenta) for e in ev)
    [bruto] = [e.conteudo for e in ev if isinstance(e, RodadaBruta)]
    assert "tool_calls" not in bruto


def test_content_filter_vira_erro_fixo():
    llm, _ = _llm([[_chunk(fim="content_filter")]])
    with pytest.raises(ErroModelo) as e:
        _gerar(llm)
    assert e.value.mensagem_usuario == ERRO_FILTRO.format(rotulo=ROTULO) and not e.value.temporario


def test_stream_cortado_sem_texto_repete():
    dormidas = []
    llm, cli = _llm([[_chunk(reasoning="hm")], [_chunk("ok", fim="stop")]], dormidas)
    assert _textos(_gerar(llm)) == "ok" and len(cli.pedidos) == 2 and dormidas == [ESPERAS_REPETICAO[0]]


def test_stream_cortado_depois_do_texto_nao_repete():
    llm, cli = _llm([[_chunk("meio texto")], [_chunk("nunca", fim="stop")]])
    eventos = []
    with pytest.raises(ErroModelo) as e:
        eventos.extend(llm.gerar("S", [Turno("usuario", texto="oi")], [], MODELO))  # o que saiu antes do erro fica
    assert e.value.mensagem_usuario == ERRO_SEM_RESPOSTA.format(rotulo=ROTULO) and e.value.sobrecarga
    assert _textos(eventos) == "meio texto" and len(cli.pedidos) == 1


def test_conexao_cai_no_meio_do_stream_depois_do_texto():
    corte = openai.APIConnectionError(request=httpx.Request("POST", "https://x/v1/chat/completions"))
    llm, cli = _llm([[_chunk("meio"), corte]])
    with pytest.raises(ErroModelo) as e:
        _gerar(llm)
    assert e.value.mensagem_usuario == ERRO_SEM_RESPOSTA.format(rotulo=ROTULO) and len(cli.pedidos) == 1


def test_cota_429_nao_repete():
    llm, cli = _llm([erro_api(openai.RateLimitError, 429)])
    with pytest.raises(ErroModelo) as e:
        _gerar(llm)
    assert e.value.mensagem_usuario == ERRO_COTA.format(rotulo=ROTULO)
    assert e.value.sobrecarga and e.value.temporario and len(cli.pedidos) == 1


def test_5xx_repete_e_vira_sobrecarga():
    dormidas = []
    llm, cli = _llm([erro_api(openai.InternalServerError, 503)] * (len(ESPERAS_REPETICAO) + 1), dormidas)
    with pytest.raises(ErroModelo) as e:
        _gerar(llm)
    assert e.value.mensagem_usuario == ERRO_SEM_RESPOSTA.format(rotulo=ROTULO) and e.value.sobrecarga
    assert len(cli.pedidos) == len(ESPERAS_REPETICAO) + 1 and dormidas == list(ESPERAS_REPETICAO)


def test_tempo_esgotado_vira_sobrecarga():
    llm, _ = _llm([openai.APITimeoutError(request=httpx.Request("POST", "https://x"))] * 3)
    with pytest.raises(ErroModelo) as e:
        _gerar(llm)
    assert e.value.mensagem_usuario == ERRO_SEM_RESPOSTA.format(rotulo=ROTULO) and e.value.sobrecarga


def test_400_vira_mensagem_fixa_sem_detalhes():
    llm, cli = _llm([erro_api(openai.BadRequestError, 400)])
    with pytest.raises(ErroModelo) as e:
        _gerar(llm)
    assert e.value.mensagem_usuario == ERRO_STATUS.format(rotulo=ROTULO, status=400)
    assert not e.value.sobrecarga and len(cli.pedidos) == 1
    assert "corpo-secreto" not in str(e.value) and "req_123" not in str(e.value)


def test_historico_de_outro_provedor():
    turnos = [
        Turno("usuario", texto="pergunta"),
        Turno("modelo", chamadas=[ChamadaFerramenta("listar_normas", {}, None, bruto=object())]),  # Gemini: sem id
        Turno("ferramenta", respostas=[RespostaFerramenta("listar_normas", {"normas": []})]),
        Turno("modelo", texto="Vou ler.", chamadas=[ChamadaFerramenta("ler_dispositivo", {"norma_id": "x", "artigo": "1"},
                                                                     "toolu_9")],
              bruto=[{"type": "thinking", "thinking": "..."}]),  # Claude: blocos próprios
        Turno("ferramenta", respostas=[RespostaFerramenta("ler_dispositivo", {"texto": "Art. 1"}, "toolu_9")]),
    ]
    llm, cli = _llm([[_chunk("ok", fim="stop")]])
    _gerar(llm, turnos=turnos, ferramentas=DECLARACOES)
    msgs = cli.pedidos[0]["messages"][1:]
    assert msgs[0] == {"role": "user", "content": "pergunta"}
    assert msgs[1] == {"role": "assistant", "content": None, "tool_calls": [
        {"id": "chamada_1", "type": "function", "function": {"name": "listar_normas", "arguments": "{}"}}]}
    assert msgs[2] == {"role": "tool", "tool_call_id": "chamada_1", "content": json.dumps({"normas": []})}
    assert msgs[3]["content"] == "Vou ler." and msgs[3]["tool_calls"][0]["id"] == "toolu_9"
    assert msgs[4]["tool_call_id"] == "toolu_9"


def test_bruto_proprio_volta_intacto():
    bruto = {"role": "assistant", "content": "x", "tool_calls": [
        {"id": "c0", "type": "function", "function": {"name": "listar_normas", "arguments": "{}"}}]}
    turnos = [Turno("usuario", texto="p"),
              Turno("modelo", chamadas=[ChamadaFerramenta("listar_normas", {}, "c0")], bruto=bruto),
              Turno("ferramenta", respostas=[RespostaFerramenta("listar_normas", {}, "c0")])]
    llm, cli = _llm([[_chunk("ok", fim="stop")]])
    _gerar(llm, turnos=turnos, ferramentas=DECLARACOES)
    assert cli.pedidos[0]["messages"][2] == bruto


def test_sem_ferramentas_com_historico_de_ferramentas():
    turnos = [Turno("usuario", texto="p"),
              Turno("modelo", chamadas=[ChamadaFerramenta("listar_normas", {}, "c0")]),
              Turno("ferramenta", respostas=[RespostaFerramenta("listar_normas", {}, "c0")])]
    llm, cli = _llm([[_chunk("ok", fim="stop")]])
    _gerar(llm, turnos=turnos)
    kw = cli.pedidos[0]
    assert [t["function"]["name"] for t in kw["tools"]] == ["listar_normas"] and kw["tool_choice"] == "none"


def test_resposta_vazia_e_sobrecarga():
    llm, _ = _llm([[_chunk(reasoning="só pensei", fim="stop")]] * 3)
    with pytest.raises(ErroModelo) as e:
        _gerar(llm)
    assert e.value.mensagem_usuario == ERRO_SEM_RESPOSTA.format(rotulo=ROTULO) and e.value.sobrecarga


def test_chunk_sem_choices_e_ignorado():
    llm, _ = _llm([[NS(choices=[]), _chunk("ok", fim="stop"), NS(choices=[])]])
    assert _textos(_gerar(llm)) == "ok"


def test_criar_cliente_sem_repeticoes():
    cli = criar_cliente_openai("https://x/v1", None, 30)
    assert cli.max_retries == 0 and str(cli.base_url).startswith("https://x/v1") and cli.api_key == "via-proxy"


def test_corte_com_inicio_de_think_retido_ainda_repete():  # revisão final: o texto retido não conta como mostrado
    dormidas = []
    llm, cli = _llm([[_chunk("<thi")], [_chunk("ok", fim="stop")]], dormidas)
    assert _textos(_gerar(llm)) == "ok" and len(cli.pedidos) == 2


def _erro_no_stream(corpo):
    return openai.APIError("erro no stream req_123", httpx.Request("POST", "https://x/v1/chat/completions"), body=corpo)


def test_erro_no_meio_do_stream_429_vira_cota():  # revisão final: erro dentro do corpo SSE, com HTTP 200
    llm, cli = _llm([[_chunk(reasoning="hm"), _erro_no_stream({"code": 429, "message": "rate limit"})]])
    with pytest.raises(ErroModelo) as e:
        _gerar(llm)
    assert e.value.mensagem_usuario == ERRO_COTA.format(rotulo=ROTULO) and e.value.sobrecarga
    assert len(cli.pedidos) == 1 and "req_123" not in str(e.value)


@pytest.mark.parametrize("corpo", [{"code": 503, "message": "overloaded"}, {"message": "algo"}, None])
def test_erro_no_meio_do_stream_outro_vira_sobrecarga(corpo):
    llm, _ = _llm([[_erro_no_stream(corpo)]] * (len(ESPERAS_REPETICAO) + 1))
    with pytest.raises(ErroModelo) as e:
        _gerar(llm)
    assert e.value.mensagem_usuario == ERRO_SEM_RESPOSTA.format(rotulo=ROTULO) and e.value.sobrecarga


# --- servidores variados (OmniRoute) ---

def _pedidos(eventos):
    return [e for e in eventos if isinstance(e, PedidoFerramenta)]


def _avisos(eventos):
    return [e for e in eventos if isinstance(e, AvisoModelo)]


def _bruto(eventos):
    [b] = [e.conteudo for e in eventos if isinstance(e, RodadaBruta)]
    return b


def test_sem_controle_de_raciocinio_nao_manda_extra_body():
    llm, cli = _llm([[_chunk("ok", fim="stop")]], raciocinio=None)
    _gerar(llm, esforco="parecer")
    assert "extra_body" not in cli.pedidos[0]


def test_nome_da_ferramenta_repetido_em_cada_pedaco_nao_e_concatenado():
    llm, _ = _llm([[_chunk(tool_calls=[_tc(0, "c1", "buscar_normas", '{"consulta"')]),
                    _chunk(tool_calls=[_tc(0, None, "buscar_normas", ': "x"')]),
                    _chunk(tool_calls=[_tc(0, None, "buscar_normas", "}")], fim="tool_calls")]])
    [p] = _pedidos(_gerar(llm, ferramentas=DECLARACOES))
    assert p.chamada.nome == "buscar_normas" and p.chamada.args == {"consulta": "x"}


def test_nome_da_ferramenta_partido_e_juntado():
    llm, _ = _llm([[_chunk(tool_calls=[_tc(0, "c1", "buscar_", "")]),
                    _chunk(tool_calls=[_tc(0, None, "normas", '{"consulta": "x"}')], fim="tool_calls")]])
    [p] = _pedidos(_gerar(llm, ferramentas=DECLARACOES))
    assert p.chamada.nome == "buscar_normas"


def test_nome_cumulativo_substitui():
    llm, _ = _llm([[_chunk(tool_calls=[_tc(0, "c1", "buscar_", "")]),
                    _chunk(tool_calls=[_tc(0, None, "buscar_normas", '{"consulta": "x"}')], fim="tool_calls")]])
    [p] = _pedidos(_gerar(llm, ferramentas=DECLARACOES))
    assert p.chamada.nome == "buscar_normas"


def test_argumentos_vazios_sao_reenviados_como_objeto_vazio():
    sem_obrigatorios = {"name": "listar", "description": "d", "parameters": {"type": "object", "properties": {}}}
    llm, _ = _llm([[_chunk(tool_calls=[_tc(0, "c1", "listar", "")], fim="tool_calls")]])
    ev = _gerar(llm, ferramentas=[sem_obrigatorios])
    assert _bruto(ev)["tool_calls"][0]["function"]["arguments"] == "{}"
    assert _pedidos(ev)[0].chamada.args == {}


def test_argumentos_reenviados_normalizados():
    llm, _ = _llm([[_chunk(tool_calls=[_tc(0, "c1", "buscar_normas", '{ "consulta" :"ação" }')], fim="tool_calls")]])
    ev = _gerar(llm, ferramentas=DECLARACOES)
    assert _bruto(ev)["tool_calls"][0]["function"]["arguments"] == json.dumps({"consulta": "ação"}, ensure_ascii=False)


def test_chamadas_sem_index_nao_se_fundem():
    llm, _ = _llm([[_chunk(tool_calls=[_tc(None, "a", "buscar_normas", '{"consulta"')]),
                    _chunk(tool_calls=[_tc(None, None, None, ': "x"}')]),
                    _chunk(tool_calls=[_tc(None, "b", "buscar_normas", '{"consulta": "y"}')], fim="tool_calls")]])
    pedidos = _pedidos(_gerar(llm, ferramentas=DECLARACOES))
    assert [p.chamada.id for p in pedidos] == ["a", "b"]
    assert pedidos[0].chamada.args == {"consulta": "x"} and pedidos[1].chamada.args == {"consulta": "y"}


def test_fecho_de_think_sem_abertura_e_removido_e_avisa():
    llm, _ = _llm([[_chunk("pensando..."), _chunk(" mais</th"), _chunk("ink>Resposta", fim="stop")]])
    ev = _gerar(llm)
    texto = _textos(ev)
    assert "</think>" not in texto and "</th" not in texto and texto.endswith("Resposta")
    assert [a.texto for a in _avisos(ev)] == [AVISO_RACIOCINIO.format(rotulo=ROTULO)]
    assert "</think>" not in json.dumps(_bruto(ev))


def test_aviso_de_raciocinio_sai_uma_vez_por_rodada():
    llm, _ = _llm([[_chunk("a</think>b"), _chunk("c</think>d", fim="stop")]])
    assert len(_avisos(_gerar(llm))) == 1


def test_texto_sem_fecho_nao_avisa():
    llm, _ = _llm([[_chunk("Resposta normal <b>"), _chunk(" fim", fim="stop")]])
    ev = _gerar(llm)
    assert _textos(ev) == "Resposta normal <b> fim" and not _avisos(ev)


def test_segurar_texto_descarta_o_raciocinio_sem_abertura():
    llm, _ = _llm([[_chunk("pensando "), _chunk("muito</think>"), _chunk("Resposta", fim="stop")]], segurar_texto=True)
    ev = _gerar(llm)
    assert _textos(ev) == "Resposta" and not _avisos(ev)
    assert _bruto(ev)["content"] == "Resposta"


def test_segurar_texto_sem_fecho_solta_tudo_no_fim():
    llm, _ = _llm([[_chunk("Só a "), _chunk("resposta."), _chunk(fim="stop")]], segurar_texto=True)
    ev = _gerar(llm)
    assert _textos(ev) == "Só a resposta." and _bruto(ev)["content"] == "Só a resposta."


def test_segurar_texto_retem_ate_o_fim_em_um_unico_pedaco():
    llm, _ = _llm([[_chunk("Só a "), _chunk("resposta."), _chunk(fim="stop")]], segurar_texto=True)
    assert [e for e in _gerar(llm) if isinstance(e, TextoParcial)] == [TextoParcial("Só a resposta.")]


def test_402_vai_a_reserva_sem_repetir():
    llm, cli = _llm([erro_api(openai.APIStatusError, 402)])
    with pytest.raises(ErroModelo) as e:
        _gerar(llm)
    erro = e.value
    assert erro.sobrecarga and erro.temporario and len(cli.pedidos) == 1
    assert erro.mensagem_usuario == "O crédito do Nemotron acabou. Tente de novo mais tarde."
    assert erro.mensagem_usuario == ERRO_CREDITO.format(rotulo=ROTULO)
    assert "corpo-secreto" not in erro.mensagem_usuario and "req_123" not in erro.mensagem_usuario


def test_402_no_corpo_do_stream_vira_credito():
    resp_req = httpx.Request("POST", "https://x/v1/chat/completions")
    erro_stream = openai.APIError("pagamento", resp_req, body={"code": 402, "message": "sem saldo"})
    llm, cli = _llm([[_chunk("par"), erro_stream]])
    with pytest.raises(ErroModelo) as e:
        _gerar(llm)
    assert e.value.mensagem_usuario == ERRO_CREDITO.format(rotulo=ROTULO) and e.value.sobrecarga
    assert len(cli.pedidos) == 1


def test_403_e_erro_visivel_sem_reserva():
    llm, cli = _llm([erro_api(openai.PermissionDeniedError, 403)])
    with pytest.raises(ErroModelo) as e:
        _gerar(llm)
    assert not e.value.sobrecarga and "403" in e.value.mensagem_usuario and len(cli.pedidos) == 1


def test_fim_traz_o_modelo_que_respondeu():
    llm, _ = _llm([[_chunk("Olá", model="groq/llama-x"), _chunk(fim="stop", model="groq/llama-x")]])
    assert _gerar(llm)[-1] == FimModelo(modelo="groq/llama-x")


def test_fim_sem_modelo_no_stream_fica_vazio():
    llm, _ = _llm([[_chunk("Olá", fim="stop")]])
    assert _gerar(llm)[-1] == FimModelo(modelo=None)


@pytest.mark.parametrize("base_url", [None, "", "  "])
def test_criar_cliente_sem_endereco_recusa(base_url):  # revisão final: nunca cair no api.openai.com do SDK
    from seinfra.agente.provedores import ConfiguracaoInvalida

    with pytest.raises(ConfiguracaoInvalida):
        criar_cliente_openai(base_url, "chave", 30)
