"""Abstração do modelo de linguagem: adaptador Gemini (streaming + function calling manual) e modelo falso."""

from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Literal, Protocol


@dataclass
class ChamadaFerramenta:
    nome: str
    args: dict
    id: str | None = None
    bruto: object | None = None  # parte original do Gemini (assinatura de raciocínio), reenviada como veio


@dataclass
class RespostaFerramenta:
    nome: str
    resposta: dict
    id: str | None = None


@dataclass
class Turno:
    papel: Literal["usuario", "modelo", "ferramenta"]
    texto: str | None = None
    chamadas: list[ChamadaFerramenta] = field(default_factory=list)
    respostas: list[RespostaFerramenta] = field(default_factory=list)
    bruto: object | None = None  # conteúdo original do provedor na rodada do modelo (ex.: blocos do Claude), reenviado como veio


@dataclass
class TextoParcial:
    texto: str


@dataclass
class PedidoFerramenta:
    chamada: ChamadaFerramenta


@dataclass
class FimModelo:
    modelo: str | None = None  # modelo que de fato respondeu, quando o servidor informa (roteadores)


@dataclass
class AvisoModelo:
    texto: str


@dataclass
class RodadaBruta:
    conteudo: object  # conteúdo original da rodada, para o agente guardar em Turno.bruto


EventoModelo = TextoParcial | PedidoFerramenta | AvisoModelo | RodadaBruta | FimModelo
Esforco = Literal["consulta", "analise", "parecer"]

_FIM_NORMAL = {None, "", "STOP", "FINISH_REASON_UNSPECIFIED"}
AVISO_TRUNCADA = "A resposta do Gemini foi truncada por tamanho; peça a continuação se precisar."


class ErroModelo(Exception):
    def __init__(self, mensagem_usuario: str, temporario: bool, sobrecarga: bool = False):
        super().__init__(mensagem_usuario)
        self.mensagem_usuario = mensagem_usuario
        self.temporario = temporario
        self.sobrecarga = sobrecarga  # 5xx/timeout/cota: outro modelo (com cota própria) pode atender


class ModeloLLM(Protocol):
    def gerar(self, sistema: str, turnos: list[Turno], ferramentas: list[dict], modelo: str,
              esforco: Esforco | None = None) -> Iterator[EventoModelo]: ...


def _nome_motivo(valor) -> str | None:
    if valor is None:
        return None
    nome = getattr(valor, "name", None) or str(valor)
    return nome.split(".")[-1].upper()


def _verificar_fim(motivo: str | None) -> AvisoModelo | None:
    """finish_reason do Gemini: STOP é normal; MAX_TOKENS vira aviso; o resto vira erro em português."""
    if motivo in _FIM_NORMAL:
        return None
    if motivo == "MAX_TOKENS":
        return AvisoModelo(AVISO_TRUNCADA)
    if motivo == "MALFORMED_FUNCTION_CALL":
        raise ErroModelo("O Gemini gerou uma chamada de ferramenta inválida. Tente de novo.", True)
    raise ErroModelo(f"O Gemini interrompeu a resposta ({motivo}). Reformule a pergunta e tente de novo.", False)


def criar_cliente_gemini(settings):
    """Cliente google-genai com tempo-limite: sem ele um stream travado prenderia a requisição para sempre."""
    from google import genai
    from google.genai import types

    return genai.Client(api_key=settings.gemini_api_key or "via-proxy",
                        http_options=types.HttpOptions(timeout=settings.llm_timeout_s * 1000))


def _traduzir_erro(e: Exception) -> ErroModelo:
    codigo = getattr(e, "code", None)
    if codigo == 429:  # cota é por modelo: o modelo reserva pode atender
        return ErroModelo("O limite de uso do Gemini foi atingido. Tente de novo em alguns minutos.", True, sobrecarga=True)
    nome = e.__class__.__name__.lower()
    if (isinstance(codigo, int) and codigo >= 500) or "timeout" in nome or "connect" in nome:
        return ErroModelo("O Gemini não respondeu. Tente de novo.", True, sobrecarga=True)
    return ErroModelo(f"Erro ao consultar o Gemini: {str(e)[:200]}", False)


ESPERAS_REPETICAO = (2, 5)  # segundos antes da 2ª e da 3ª tentativa em erro temporário (503, sobrecarga)


class GeminiLLM:
    def __init__(self, client, dormir=None, reserva: str | None = None):
        import time

        self._client = client
        self._dormir = dormir or time.sleep
        self._reserva = reserva

    @staticmethod
    def _conteudos(turnos: list[Turno]) -> list:
        from google.genai import types

        conteudos = []
        for t in turnos:
            if t.papel == "usuario":
                if t.texto:  # turno vazio não vai: a API recusa Content sem partes
                    conteudos.append(types.Content(role="user", parts=[types.Part(text=t.texto)]))
            elif t.papel == "modelo":
                partes = [types.Part(text=t.texto)] if t.texto else []
                if not partes and not t.chamadas:
                    continue
                for c in t.chamadas:
                    partes.append(c.bruto if c.bruto is not None else
                                  types.Part(function_call=types.FunctionCall(name=c.nome, args=c.args, id=c.id)))
                conteudos.append(types.Content(role="model", parts=partes))
            else:
                partes = []
                for r in t.respostas:
                    p = types.Part.from_function_response(name=r.nome, response=r.resposta)
                    if r.id:
                        p.function_response.id = r.id
                    partes.append(p)
                conteudos.append(types.Content(role="user", parts=partes))
        return conteudos

    def gerar(self, sistema: str, turnos: list[Turno], ferramentas: list[dict], modelo: str,
              esforco: Esforco | None = None) -> Iterator[EventoModelo]:  # esforço: sem efeito no Gemini
        from google.genai import types

        config = types.GenerateContentConfig(
            system_instruction=sistema,
            tools=[types.Tool(function_declarations=[types.FunctionDeclaration(**d) for d in ferramentas])] if ferramentas else None,
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            temperature=0.2,
        )
        conteudos = self._conteudos(turnos)
        candidatos = [modelo] + ([self._reserva] if self._reserva and self._reserva != modelo else [])
        for posicao, nome in enumerate(candidatos):
            estado = {"emitiu": False}
            try:
                yield from self._gerar_com_repeticao(nome, conteudos, config, estado)
            except ErroModelo as erro:
                # modelo principal sobrecarregado e nada mostrado ainda: tenta o modelo reserva
                if erro.sobrecarga and not estado["emitiu"] and posicao + 1 < len(candidatos):
                    continue
                raise
            if posicao:
                yield AvisoModelo(f"O modelo principal ({modelo}) está sobrecarregado ou sem cota; "
                                  f"esta resposta usou o modelo reserva ({nome}).")
            break
        yield FimModelo()

    def _gerar_com_repeticao(self, modelo: str, conteudos: list, config, estado: dict) -> Iterator[EventoModelo]:
        for tentativa in range(len(ESPERAS_REPETICAO) + 1):
            try:
                avisos: list[AvisoModelo] = []
                for chunk in self._client.models.generate_content_stream(model=modelo, contents=conteudos, config=config):
                    bloqueio = getattr(getattr(chunk, "prompt_feedback", None), "block_reason", None)
                    if bloqueio:
                        raise ErroModelo("A pergunta foi bloqueada pelos filtros de segurança do Gemini. Reformule e tente de novo.", False)
                    for cand in chunk.candidates or []:
                        for parte in (cand.content.parts if cand.content else None) or []:
                            fc = getattr(parte, "function_call", None)
                            if fc is not None:
                                estado["emitiu"] = True
                                yield PedidoFerramenta(ChamadaFerramenta(fc.name, dict(fc.args or {}), getattr(fc, "id", None), bruto=parte))
                            elif getattr(parte, "text", None) and not getattr(parte, "thought", None):
                                estado["emitiu"] = True
                                yield TextoParcial(parte.text)
                        aviso = _verificar_fim(_nome_motivo(getattr(cand, "finish_reason", None)))
                        if aviso:
                            avisos.append(aviso)
                yield from avisos
                return
            except Exception as e:  # noqa: BLE001 — erros da API/rede viram mensagem em português
                erro = e if isinstance(e, ErroModelo) else _traduzir_erro(e)
                # só repete se nada foi mostrado ao usuário; cota (429) não melhora em segundos
                if erro.temporario and not estado["emitiu"] and getattr(e, "code", None) != 429 and tentativa < len(ESPERAS_REPETICAO):
                    self._dormir(ESPERAS_REPETICAO[tentativa])
                    continue
                raise erro from e


class ModeloFalso:
    """Modelo roteirizado para testes: cada chamada a gerar() consome a próxima lista de eventos."""

    def __init__(self, roteiro: list[list]):
        self._roteiro = list(roteiro)
        self.chamadas: list[dict] = []

    def gerar(self, sistema: str, turnos: list[Turno], ferramentas: list[dict], modelo: str,
              esforco: Esforco | None = None) -> Iterator[EventoModelo]:
        self.chamadas.append({"sistema": sistema, "turnos": list(turnos), "ferramentas": list(ferramentas), "modelo": modelo,
                              "esforco": esforco})
        if not self._roteiro:
            raise AssertionError("ModeloFalso: roteiro esgotado")
        for item in self._roteiro.pop(0):
            if isinstance(item, BaseException):
                raise item
            yield item
