"""Laço do agente: function calling sobre o acervo, verificação determinística das citações e avisos."""

from collections.abc import Iterator
from dataclasses import dataclass, field

from ..busca.hibrida import Resultado
from ..busca.referencias import Referencia, extrair_referencias, resolver
from .ferramentas import DECLARACOES, ContextoFerramentas, executar_ferramenta
from .harness import Harness, compor_prompt_sistema
from .llm import ErroModelo, ModeloLLM, PedidoFerramenta, RespostaFerramenta, TextoParcial, Turno
from .textos import AVISO_LIMITE_RODADAS, AVISO_MINUTA

MODOS_PARECER = {"parecer", "nota_tecnica"}
_NOME_TIPO = {"lei": "Lei", "lc": "Lei Complementar", "decreto": "Decreto", "decreto-lei": "Decreto-Lei",
              "in": "IN", "resolucao": "Resolução", "ra": "Resolução Administrativa", "ato": "Ato", "cf": "CF"}


@dataclass
class EventoTexto:
    texto: str
    tipo: str = field(default="texto", init=False)


@dataclass
class EventoFerramenta:
    nome: str
    args: dict
    tipo: str = field(default="ferramenta", init=False)


@dataclass
class EventoCitacoes:
    itens: list[dict]
    tipo: str = field(default="citacoes", init=False)


@dataclass
class EventoAviso:
    texto: str
    tipo: str = field(default="aviso", init=False)


@dataclass
class EventoErro:
    mensagem: str
    temporario: bool
    tipo: str = field(default="erro", init=False)


@dataclass
class EventoFim:
    resposta: str
    citacoes: list[dict]
    avisos: list[str]
    documentos: list[dict]
    completa: bool
    tipo: str = field(default="fim", init=False)


Evento = EventoTexto | EventoFerramenta | EventoCitacoes | EventoAviso | EventoErro | EventoFim


def _citacao(r: Resultado) -> dict:
    return {"norma_id": r.norma_id, "norma_titulo": r.norma_titulo, "rotulo": r.rotulo, "artigo": r.artigo,
            "situacao": r.situacao, "nota_vigencia": r.nota_vigencia, "fonte_url": r.fonte_url}


def _descrever(ref: Referencia) -> str:
    if ref.apelido:
        return ref.apelido
    nome = _NOME_TIPO.get(ref.tipo or "", "norma")
    return f"{nome} nº {ref.numero}" + (f"/{ref.ano}" if ref.ano else "")


class Agente:
    def __init__(self, modelo: ModeloLLM, harness: Harness, conn, embedder, settings,
                 max_rodadas: int = 8, orcamento_historico: int = 60_000):
        self.modelo, self.harness, self.conn, self.embedder, self.settings = modelo, harness, conn, embedder, settings
        self.max_rodadas, self.orcamento_historico = max_rodadas, orcamento_historico

    def _historico(self, historico: list[tuple[str, str]]) -> list[Turno]:
        """Mantém as mensagens mais recentes que cabem no orçamento de caracteres."""
        escolhidos: list[Turno] = []
        total = 0
        for papel, conteudo in reversed(historico):
            if total + len(conteudo) > self.orcamento_historico:
                break
            escolhidos.append(Turno("usuario" if papel == "usuario" else "modelo", texto=conteudo))
            total += len(conteudo)
        escolhidos.reverse()
        while escolhidos and escolhidos[0].papel != "usuario":  # o Gemini espera começar pelo usuário
            escolhidos.pop(0)
        return escolhidos

    def _titulo_norma(self, norma_id: str) -> str:
        linha = self.conn.execute("SELECT titulo FROM normas WHERE id = %s", (norma_id,)).fetchone()
        return linha["titulo"] if linha else norma_id

    def _citacoes_e_avisos(self, texto: str, ctx: ContextoFerramentas) -> tuple[list[dict], list[str]]:
        citadas: list[Resultado] = []
        avisos: list[str] = []
        for ref in extrair_referencias(texto):
            if ref.tipo is None and ref.apelido is None:
                continue  # "art. 5º" sem norma: não há como verificar
            norma_id = resolver(self.conn, ref)
            if norma_id is None:
                if ref.tipo != "cf":
                    avisos.append(f"A resposta menciona norma que não está no acervo: {_descrever(ref)}. Confira a fonte.")
                continue
            if not ref.artigo:
                continue
            lido = ctx.lidos.get((norma_id, ref.artigo))
            if lido is None:
                avisos.append(f"Citação não verificada no acervo: art. {ref.artigo} da {self._titulo_norma(norma_id)}. "
                              "Confira antes de usar.")
            elif lido not in citadas:
                citadas.append(lido)
        if not citadas:
            citadas = list(ctx.lidos.values())[:5]
        for r in citadas:
            if r.situacao != "vigente":
                avisos.append(f"{r.rotulo} da {r.norma_titulo}: {r.situacao} — {r.nota_vigencia}".rstrip(" —"))
        return [_citacao(r) for r in citadas], list(dict.fromkeys(avisos))

    def responder(self, pergunta: str, historico: list[tuple[str, str]], modo: str | None = None) -> Iterator[Evento]:
        sistema = compor_prompt_sistema(self.harness, modo)
        nome_modelo = self.settings.parecer_model if modo in MODOS_PARECER else self.settings.chat_model
        ctx = ContextoFerramentas(self.conn, self.embedder, self.harness)
        turnos = self._historico(historico) + [Turno("usuario", texto=pergunta)]
        resposta = ""
        avisos: list[str] = []
        rodadas = 0
        try:
            while True:
                ferramentas = DECLARACOES if rodadas < self.max_rodadas else []
                texto_rodada, pedidos = "", []
                for ev in self.modelo.gerar(sistema, turnos, ferramentas, nome_modelo):
                    if isinstance(ev, TextoParcial):
                        texto_rodada += ev.texto
                        yield EventoTexto(ev.texto)
                    elif isinstance(ev, PedidoFerramenta) and ferramentas:
                        pedidos.append(ev.chamada)
                resposta += texto_rodada
                if not pedidos:
                    break
                turnos.append(Turno("modelo", texto=texto_rodada or None, chamadas=pedidos))
                respostas = []
                for chamada in pedidos:
                    yield EventoFerramenta(chamada.nome, chamada.args)
                    respostas.append(RespostaFerramenta(chamada.nome, executar_ferramenta(chamada.nome, chamada.args, ctx), chamada.id))
                turnos.append(Turno("ferramenta", respostas=respostas))
                rodadas += 1
                if rodadas == self.max_rodadas:
                    avisos.append(AVISO_LIMITE_RODADAS.format(n=self.max_rodadas))
        except ErroModelo as e:
            yield EventoErro(e.mensagem_usuario, e.temporario)
            yield EventoFim(resposta, [], avisos, [], completa=False)
            return

        if modo in MODOS_PARECER and not resposta.rstrip().endswith(AVISO_MINUTA):
            complemento = f"\n\n{AVISO_MINUTA}"
            resposta += complemento
            yield EventoTexto(complemento)

        citacoes, avisos_citacao = self._citacoes_e_avisos(resposta, ctx)
        avisos += avisos_citacao
        yield EventoCitacoes(citacoes)
        for a in avisos:
            yield EventoAviso(a)
        yield EventoFim(resposta, citacoes, avisos, list(ctx.documentos), completa=True)
