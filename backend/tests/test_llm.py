from types import SimpleNamespace as NS

import pytest

from seinfra.agente.ferramentas import DECLARACOES
from seinfra.agente.llm import (ChamadaFerramenta, ErroModelo, FimModelo, GeminiLLM, ModeloFalso, PedidoFerramenta,
                                RespostaFerramenta, TextoParcial, Turno)


def _parte(texto=None, chamada=None, thought=None):
    return NS(text=texto, function_call=chamada, thought=thought)


def _chunk(*partes):
    return NS(candidates=[NS(content=NS(parts=list(partes)))])


class ClienteFalso:
    def __init__(self, chunks=None, erro=None):
        self.chunks, self.erro, self.recebido = chunks or [], erro, None
        self.models = self

    def generate_content_stream(self, model, contents, config):
        self.recebido = NS(model=model, contents=contents, config=config)
        if self.erro:
            raise self.erro
        yield from self.chunks


def test_gemini_converte_texto_e_chamada_de_ferramenta():
    fc = NS(name="ler_dispositivo", args={"norma_id": "lei-14133-2021", "artigo": "125"}, id="c1")
    cli = ClienteFalso([_chunk(_parte("Segundo ")), _chunk(_parte("pensando...", thought=True)),
                        _chunk(_parte("o art. 125"), _parte(chamada=fc))])
    ev = list(GeminiLLM(cli).gerar("sistema", [Turno("usuario", texto="oi")], DECLARACOES, "gemini-2.5-flash"))
    assert [type(e).__name__ for e in ev] == ["TextoParcial", "TextoParcial", "PedidoFerramenta", "FimModelo"]
    assert ev[0].texto == "Segundo " and ev[2].chamada.nome == "ler_dispositivo" and ev[2].chamada.id == "c1"
    assert ev[2].chamada.args == {"norma_id": "lei-14133-2021", "artigo": "125"}


def test_gemini_envia_historico_resposta_de_ferramenta_e_desliga_chamada_automatica():
    cli = ClienteFalso([_chunk(_parte("ok"))])
    chamada = ChamadaFerramenta("listar_normas", {}, "c9")
    turnos = [Turno("usuario", texto="liste"), Turno("modelo", chamadas=[chamada]),
              Turno("ferramenta", respostas=[RespostaFerramenta("listar_normas", {"normas": []}, "c9")])]
    list(GeminiLLM(cli).gerar("SISTEMA", turnos, DECLARACOES, "gemini-2.5-pro"))
    cfg = cli.recebido.config
    assert cli.recebido.model == "gemini-2.5-pro" and cfg.system_instruction == "SISTEMA" and cfg.temperature == 0.2
    assert cfg.automatic_function_calling.disable is True
    assert [c.role for c in cli.recebido.contents] == ["user", "model", "user"]
    assert cli.recebido.contents[1].parts[0].function_call.name == "listar_normas"
    resp = cli.recebido.contents[2].parts[0].function_response
    assert resp.name == "listar_normas" and resp.response == {"normas": []}


def test_gemini_sem_ferramentas_nao_envia_tools():
    cli = ClienteFalso([_chunk(_parte("ok"))])
    list(GeminiLLM(cli).gerar("s", [Turno("usuario", texto="x")], [], "m"))
    assert not cli.recebido.config.tools


def test_gemini_reenvia_parte_original_com_assinatura_de_raciocinio():
    from google.genai import types

    original = types.Part(function_call=types.FunctionCall(name="listar_normas", args={}), thought_signature=b"sig")
    cli = ClienteFalso([_chunk(_parte("ok"))])
    turnos = [Turno("usuario", texto="x"), Turno("modelo", chamadas=[ChamadaFerramenta("listar_normas", {}, None, bruto=original)])]
    list(GeminiLLM(cli).gerar("s", turnos, DECLARACOES, "m"))
    enviada = cli.recebido.contents[1].parts[0]
    assert enviada.thought_signature == b"sig" and enviada.function_call.name == "listar_normas"


class ErroApi(Exception):
    def __init__(self, code):
        super().__init__(f"HTTP {code}")
        self.code = code


@pytest.mark.parametrize("codigo,temporario,trecho", [(429, True, "limite de uso"), (503, True, "não respondeu"), (400, False, "Erro ao consultar")])
def test_gemini_erros_viram_erro_modelo(codigo, temporario, trecho):
    with pytest.raises(ErroModelo) as e:
        list(GeminiLLM(ClienteFalso(erro=ErroApi(codigo)), dormir=lambda s: None).gerar("s", [Turno("usuario", texto="x")], [], "m"))
    assert e.value.temporario is temporario and trecho in e.value.mensagem_usuario


def test_modelo_falso_segue_roteiro_e_registra_chamadas():
    erro = ErroModelo("falhou", True)
    m = ModeloFalso([[TextoParcial("a"), FimModelo()], [TextoParcial("b"), erro]])
    assert [e.texto for e in m.gerar("s", [], DECLARACOES, "x") if isinstance(e, TextoParcial)] == ["a"]
    with pytest.raises(ErroModelo):
        list(m.gerar("s2", [Turno("usuario", texto="q")], [], "y"))
    assert m.chamadas[1]["sistema"] == "s2" and m.chamadas[1]["ferramentas"] == [] and m.chamadas[1]["modelo"] == "y"
    assert m.chamadas[1]["turnos"][0].texto == "q"


def test_gemini_repete_em_erro_temporario_antes_de_comecar():
    esperas = []

    class Instavel(ClienteFalso):
        n = 0

        def generate_content_stream(self, model, contents, config):
            self.n += 1
            if self.n <= 2:
                raise ErroApi(503)
            yield from super().generate_content_stream(model, contents, config)

    cli = Instavel([_chunk(_parte("ok"))])
    ev = list(GeminiLLM(cli, dormir=esperas.append).gerar("s", [Turno("usuario", texto="x")], [], "m"))
    assert [type(e).__name__ for e in ev] == ["TextoParcial", "FimModelo"] and esperas == [2, 5] and cli.n == 3


def test_gemini_nao_repete_erro_definitivo():
    esperas = []
    with pytest.raises(ErroModelo):
        list(GeminiLLM(ClienteFalso(erro=ErroApi(400)), dormir=esperas.append).gerar("s", [Turno("usuario", texto="x")], [], "m"))
    assert esperas == []


def test_modelos_padrao_disponiveis_no_plano_gratuito():
    from seinfra.config import Settings

    s = Settings()
    assert s.chat_model == "gemini-3.8-flash" and s.parecer_model == "gemini-3.8-flash"


@pytest.mark.parametrize("motivo", ["MALFORMED_FUNCTION_CALL", "SAFETY", "RECITATION"])
def test_finish_reason_problematico_vira_erro_modelo(motivo):  # revisão final I1
    cli = ClienteFalso([NS(candidates=[NS(content=None, finish_reason=motivo)])])
    with pytest.raises(ErroModelo) as e:
        list(GeminiLLM(cli, dormir=lambda s: None).gerar("s", [Turno("usuario", texto="x")], [], "m"))
    assert "Gemini" in e.value.mensagem_usuario


def test_prompt_bloqueado_vira_erro_modelo():  # revisão final I1
    cli = ClienteFalso([NS(candidates=[], prompt_feedback=NS(block_reason="SAFETY"))])
    with pytest.raises(ErroModelo, match="bloque"):
        list(GeminiLLM(cli).gerar("s", [Turno("usuario", texto="x")], [], "m"))


def test_max_tokens_vira_aviso_de_resposta_truncada():  # revisão final I1
    from seinfra.agente.llm import AvisoModelo

    cli = ClienteFalso([NS(candidates=[NS(content=NS(parts=[_parte("começo")]), finish_reason="MAX_TOKENS")])])
    ev = list(GeminiLLM(cli).gerar("s", [Turno("usuario", texto="x")], [], "m"))
    assert any(isinstance(e, AvisoModelo) and "truncada" in e.texto for e in ev)


def test_turno_vazio_do_historico_nao_e_enviado():  # revisão final I1
    conteudos = GeminiLLM._conteudos([Turno("usuario", texto="p1"), Turno("modelo", texto=""), Turno("usuario", texto="p2")])
    assert all(c.parts for c in conteudos)


def test_cliente_gemini_tem_timeout():  # revisão final I2
    from seinfra.agente.llm import criar_cliente_gemini
    from seinfra.config import Settings

    cli = criar_cliente_gemini(Settings())
    assert cli._api_client._http_options.timeout == 120_000


def test_modelo_reserva_assume_quando_o_principal_segue_sobrecarregado():
    from seinfra.agente.llm import AvisoModelo

    class SoReserva(ClienteFalso):
        modelos = []

        def generate_content_stream(self, model, contents, config):
            self.modelos.append(model)
            if model == "principal":
                raise ErroApi(503)
            yield from super().generate_content_stream(model, contents, config)

    cli = SoReserva([_chunk(_parte("ok"))])
    ev = list(GeminiLLM(cli, dormir=lambda s: None, reserva="reserva").gerar("s", [Turno("usuario", texto="x")], [], "principal"))
    assert cli.modelos == ["principal"] * 3 + ["reserva"]
    assert [e.texto for e in ev if isinstance(e, TextoParcial)] == ["ok"]
    assert any(isinstance(e, AvisoModelo) and "reserva" in e.texto for e in ev)


def test_sem_reserva_ou_erro_definitivo_nao_troca_de_modelo():
    class Conta(ClienteFalso):
        modelos = []

        def generate_content_stream(self, model, contents, config):
            self.modelos.append(model)
            raise ErroApi(400)
            yield

    cli = Conta()
    with pytest.raises(ErroModelo):
        list(GeminiLLM(cli, dormir=lambda s: None, reserva="reserva").gerar("s", [Turno("usuario", texto="x")], [], "principal"))
    assert cli.modelos == ["principal"]


def test_settings_modelo_reserva_padrao():
    from seinfra.config import Settings

    assert Settings().modelo_reserva == "gemini-3.5-flash-lite"


def test_modelo_reserva_assume_quando_o_principal_fica_sem_cota():
    from seinfra.agente.llm import AvisoModelo

    class SemCota(ClienteFalso):
        modelos = []

        def generate_content_stream(self, model, contents, config):
            self.modelos.append(model)
            if model == "principal":
                raise ErroApi(429)
            yield from super().generate_content_stream(model, contents, config)

    cli = SemCota([_chunk(_parte("ok"))])
    ev = list(GeminiLLM(cli, dormir=lambda s: None, reserva="reserva").gerar("s", [Turno("usuario", texto="x")], [], "principal"))
    assert cli.modelos == ["principal", "reserva"]  # 429 não repete no mesmo modelo, vai direto ao reserva
    assert any(isinstance(e, AvisoModelo) and "sem cota" in e.texto for e in ev)


def test_gemini_aceita_esforco_e_ignora_bruto_do_turno():
    def enviado(bruto):
        cli = ClienteFalso([_chunk(_parte("ok"))])
        turnos = [Turno("usuario", texto="oi"), Turno("modelo", texto="x", bruto=bruto), Turno("usuario", texto="e?")]
        list(GeminiLLM(cli).gerar("s", turnos, [], "m", esforco="parecer"))
        return [(c.role, [p.text for p in c.parts]) for c in cli.recebido.contents]
    assert enviado(["claude"]) == enviado(None)
