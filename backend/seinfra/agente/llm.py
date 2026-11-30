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


@dataclass
class TextoParcial:
    texto: str


@dataclass
class PedidoFerramenta:
    chamada: ChamadaFerramenta


@dataclass
class FimModelo:
    pass


EventoModelo = TextoParcial | PedidoFerramenta | FimModelo


class ErroModelo(Exception):
    def __init__(self, mensagem_usuario: str, temporario: bool):
        super().__init__(mensagem_usuario)
        self.mensagem_usuario = mensagem_usuario
        self.temporario = temporario


class ModeloLLM(Protocol):
    def gerar(self, sistema: str, turnos: list[Turno], ferramentas: list[dict], modelo: str) -> Iterator[EventoModelo]: ...


def _traduzir_erro(e: Exception) -> ErroModelo:
    codigo = getattr(e, "code", None)
    if codigo == 429:
        return ErroModelo("O limite de uso do Gemini foi atingido. Tente de novo em alguns minutos.", True)
    nome = e.__class__.__name__.lower()
    if (isinstance(codigo, int) and codigo >= 500) or "timeout" in nome or "connect" in nome:
        return ErroModelo("O Gemini não respondeu. Tente de novo.", True)
    return ErroModelo(f"Erro ao consultar o Gemini: {str(e)[:200]}", False)


class GeminiLLM:
    def __init__(self, client):
        self._client = client

    @staticmethod
    def _conteudos(turnos: list[Turno]) -> list:
        from google.genai import types

        conteudos = []
        for t in turnos:
            if t.papel == "usuario":
                conteudos.append(types.Content(role="user", parts=[types.Part(text=t.texto or "")]))
            elif t.papel == "modelo":
                partes = [types.Part(text=t.texto)] if t.texto else []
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

    def gerar(self, sistema: str, turnos: list[Turno], ferramentas: list[dict], modelo: str) -> Iterator[EventoModelo]:
        from google.genai import types

        config = types.GenerateContentConfig(
            system_instruction=sistema,
            tools=[types.Tool(function_declarations=[types.FunctionDeclaration(**d) for d in ferramentas])] if ferramentas else None,
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            temperature=0.2,
        )
        try:
            for chunk in self._client.models.generate_content_stream(
                model=modelo, contents=self._conteudos(turnos), config=config
            ):
                for cand in chunk.candidates or []:
                    for parte in (cand.content.parts if cand.content else None) or []:
                        fc = getattr(parte, "function_call", None)
                        if fc is not None:
                            yield PedidoFerramenta(ChamadaFerramenta(fc.name, dict(fc.args or {}), getattr(fc, "id", None), bruto=parte))
                        elif getattr(parte, "text", None) and not getattr(parte, "thought", None):
                            yield TextoParcial(parte.text)
        except ErroModelo:
            raise
        except Exception as e:  # noqa: BLE001 — erros da API/rede viram mensagem em português
            raise _traduzir_erro(e) from e
        yield FimModelo()


class ModeloFalso:
    """Modelo roteirizado para testes: cada chamada a gerar() consome a próxima lista de eventos."""

    def __init__(self, roteiro: list[list]):
        self._roteiro = list(roteiro)
        self.chamadas: list[dict] = []

    def gerar(self, sistema: str, turnos: list[Turno], ferramentas: list[dict], modelo: str) -> Iterator[EventoModelo]:
        self.chamadas.append({"sistema": sistema, "turnos": list(turnos), "ferramentas": list(ferramentas), "modelo": modelo})
        if not self._roteiro:
            raise AssertionError("ModeloFalso: roteiro esgotado")
        for item in self._roteiro.pop(0):
            if isinstance(item, BaseException):
                raise item
            yield item
