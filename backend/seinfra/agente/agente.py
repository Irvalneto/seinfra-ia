"""Laço do agente: function calling sobre o acervo, verificação determinística das citações e avisos."""

import re
from collections.abc import Iterator
from dataclasses import dataclass, field

from ..busca.hibrida import Resultado
from ..busca.referencias import Referencia, extrair_referencias, resolver
from .ferramentas import ContextoFerramentas, declaracoes, executar_ferramenta
from .harness import Harness, compor_prompt_sistema
from .llm import (AvisoModelo, ErroModelo, Esforco, FimModelo, ModeloLLM, PedidoFerramenta, RespostaFerramenta, RodadaBruta,
                  TextoParcial, Turno)
from .provedores import Provedor
from .textos import AVISO_LIMITE_RODADAS, AVISO_MINUTA

MODOS_PARECER = {"parecer", "nota_tecnica"}
MODOS_ESFORCO_PARECER = {"parecer", "checklist", "nota_tecnica"}


AVISO_RESERVA_PROVEDOR = ("O provedor principal ({principal}, {modelo_principal}) está sobrecarregado ou sem cota; "
                          "esta resposta foi feita pelo {reserva} ({modelo_reserva}).")


def esforco_do_modo(modo: str | None) -> Esforco:
    """Profundidade de raciocínio pedida ao provedor (o Claude usa; o Gemini ignora)."""
    if modo in MODOS_ESFORCO_PARECER:
        return "parecer"
    return "analise" if modo == "analise" else "consulta"
# "fls. 23", "fl. 7", "folhas 10 a 12", "pág. 4", "páginas 3-5", "p. 9"
_SEP_FOLHAS = r"(?:,|\be\b|/|-|–|\ba\b|\bà\b|\baté\b)"
_RE_FOLHAS = re.compile(rf"\b(?:fls?\.?|folhas?|p[áa]gs?\.?|p[áa]ginas?|p\.)\s*(\d+(?:\s*{_SEP_FOLHAS}\s*\d+)*)",
                        re.IGNORECASE)
_RE_TOKEN_FOLHAS = re.compile(r"\d+|/|-|–|\ba\b|\bà\b|\baté\b", re.IGNORECASE)
MAX_INTERVALO_FOLHAS = 50
AVISO_HISTORICO_CORTADO = "Parte do histórico da conversa não foi enviada ao modelo por tamanho."
ERRO_RESPOSTA_VAZIA = "O modelo não devolveu resposta. Tente reformular a pergunta."
_NOME_TIPO = {"lei": "Lei", "lc": "Lei Complementar", "decreto": "Decreto", "decreto-lei": "Decreto-Lei",
              "in": "IN", "resolucao": "Resolução", "ra": "Resolução Administrativa", "ato": "Ato", "cf": "CF"}


def _intervalos_de_folhas(sequencia: str) -> list[tuple[int, int]]:
    """'3, 7 e 8' → [(3,3),(7,7),(8,8)]; '45/52', '10 a 12', '10-12' → intervalo (notação usual de folhas)."""
    intervalos: list[tuple[int, int]] = []
    em_intervalo = False
    for tok in _RE_TOKEN_FOLHAS.findall(sequencia):
        if not tok.isdigit():
            em_intervalo = True
            continue
        n = int(tok)
        if em_intervalo and intervalos and n >= intervalos[-1][0]:
            intervalos[-1] = (intervalos[-1][0], n)
        else:
            intervalos.append((n, n))
        em_intervalo = False
    return intervalos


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
    provedor: str | None = None  # quem respondeu (a reserva, se ela respondeu)
    modelo: str | None = None  # o modelo servido, senão o configurado do provedor que respondeu
    tipo: str = field(default="fim", init=False)


Evento = EventoTexto | EventoFerramenta | EventoCitacoes | EventoAviso | EventoErro | EventoFim


def aviso_vigencia(r: Resultado) -> str:
    """Aviso de norma não vigente: a situação só não se repete quando a própria nota já a diz."""
    if not r.nota_vigencia:
        return f"{r.rotulo} da {r.norma_titulo}: {r.situacao}."
    if r.situacao.lower() in r.nota_vigencia.lower():
        return f"{r.rotulo} da {r.norma_titulo} — {r.nota_vigencia}"
    return f"{r.rotulo} da {r.norma_titulo} ({r.situacao}) — {r.nota_vigencia}"


def _citacao(r: Resultado) -> dict:
    return {"norma_id": r.norma_id, "norma_titulo": r.norma_titulo, "rotulo": r.rotulo, "artigo": r.artigo,
            "situacao": r.situacao, "nota_vigencia": r.nota_vigencia, "fonte_url": r.fonte_url}


def _descrever(ref: Referencia) -> str:
    if ref.apelido:
        return ref.apelido
    nome = _NOME_TIPO.get(ref.tipo or "", "norma")
    return f"{nome} nº {ref.numero}" + (f"/{ref.ano}" if ref.ano else "")


class Agente:
    def __init__(self, modelo: ModeloLLM | Provedor, harness: Harness, conn, embedder, settings,
                 max_rodadas: int = 8, orcamento_historico: int = 300_000, reserva: Provedor | None = None):
        if not isinstance(modelo, Provedor):  # um ModeloLLM solto é o Gemini com os modelos da configuração
            modelo = Provedor("gemini", modelo, settings.chat_model, settings.parecer_model)
        self.provedor, self.reserva = modelo, reserva
        self.harness, self.conn, self.embedder, self.settings = harness, conn, embedder, settings
        self.max_rodadas, self.orcamento_historico = max_rodadas, orcamento_historico

    def _historico(self, historico: list[tuple[str, str]]) -> tuple[list[Turno], bool]:
        """Mantém as mensagens mais recentes que cabem no orçamento de caracteres; diz se cortou algo."""
        validas = [(p, c) for p, c in historico if c and c.strip()]
        escolhidos: list[Turno] = []
        total = 0
        for papel, conteudo in reversed(validas):
            if total + len(conteudo) > self.orcamento_historico:
                break
            escolhidos.append(Turno("usuario" if papel == "usuario" else "modelo", texto=conteudo))
            total += len(conteudo)
        escolhidos.reverse()
        cortou = len(escolhidos) < len(validas)
        while escolhidos and escolhidos[0].papel != "usuario":  # o Gemini espera começar pelo usuário
            escolhidos.pop(0)
        return escolhidos, cortou

    def _titulo_norma(self, norma_id: str) -> str:
        linha = self.conn.execute("SELECT titulo FROM normas WHERE id = %s", (norma_id,)).fetchone()
        return linha["titulo"] if linha else norma_id

    def _citacoes_e_avisos(self, texto: str, ctx: ContextoFerramentas) -> tuple[list[dict], list[str]]:
        citadas: list[Resultado] = []
        avisos: list[str] = []
        for ref in extrair_referencias(texto):
            if ref.tipo is None and ref.apelido is None:
                # "art. 77" sem norma em todo o texto: só passa se algum artigo com esse número foi lido
                if ref.artigo and not any(artigo == ref.artigo for _, artigo in ctx.lidos):
                    avisos.append(f"Citação não verificada no acervo: art. {ref.artigo} (norma não identificada). "
                                  "Confira antes de usar.")
                continue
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
        for r in citadas:
            if r.situacao != "vigente":
                avisos.append(aviso_vigencia(r))
        citacoes = [_citacao(r) for r in citadas]
        if ctx.documentos_conversa:
            paginas_cit, avisos_pag = self._paginas_citadas(texto, ctx)
            citacoes += paginas_cit
            avisos += avisos_pag
        return citacoes, list(dict.fromkeys(avisos))

    @staticmethod
    def _paginas_citadas(texto: str, ctx: ContextoFerramentas) -> tuple[list[dict], list[str]]:
        """Toda folha citada precisa ter sido lida por buscar_no_processo/ler_paginas nesta resposta."""
        citacoes, avisos = [], []
        for m in _RE_FOLHAS.finditer(texto):
            for ini, fim in _intervalos_de_folhas(m.group(1)):
                lidas = {n: next((d for d in ctx.documentos_conversa if (d["id"], n) in ctx.paginas_lidas), None)
                         for n in range(ini, min(fim, ini + MAX_INTERVALO_FOLHAS) + 1)}
                if fim - ini > MAX_INTERVALO_FOLHAS:
                    avisos.append(f"Páginas {ini} a {fim} do processo citadas sem terem sido lidas por inteiro. "
                                  "Confira antes de usar.")
                for n, doc in lidas.items():
                    if doc is None:
                        if fim - ini <= MAX_INTERVALO_FOLHAS:
                            avisos.append(f"Página {n} do processo citada sem ter sido lida. Confira antes de usar.")
                        continue
                    item = {"documento_id": doc["id"], "nome": doc["nome_original"], "pagina": n}
                    if item not in citacoes:
                        citacoes.append(item)
        return citacoes, avisos

    @staticmethod
    def _secao_documentos(documentos: list[dict]) -> str:
        linhas = []
        for d in documentos:
            unidade = "trechos" if d["tipo"] == "docx" else "páginas"
            linhas.append(f"- documento_id {d['id']}: {d['nome_original']} ({d['tipo'].upper()}, {d['paginas_total']} {unidade}, "
                          f"status {d['status']}, {d['paginas_processadas']} processadas)")
        return ("\n\n## documentos_da_conversa\n\nDocumentos anexados a esta conversa (use as ferramentas de processo e cite "
                "\"fls. N\"; em DOCX, cite \"trecho N\"):\n" + "\n".join(linhas))

    @staticmethod
    def _nome_modelo(provedor: Provedor, modo: str | None) -> str:
        return provedor.modelo_parecer if modo in MODOS_PARECER else provedor.modelo_consulta

    def _tentativa(self, provedor: Provedor, sistema: str, turnos: list[Turno], modo: str | None,
                   ctx: ContextoFerramentas, avisos: list[str], estado: dict) -> Iterator[Evento]:
        """Laço de rodadas com um provedor; levanta ErroModelo e marca em `estado` o texto já mostrado."""
        nome_modelo = self._nome_modelo(provedor, modo)
        rodadas = 0
        while True:
            ferramentas = declaracoes(ctx) if rodadas < self.max_rodadas else []
            texto_rodada, pedidos, bruto = "", [], None
            for ev in provedor.llm.gerar(sistema, turnos, ferramentas, nome_modelo, esforco=esforco_do_modo(modo)):
                if isinstance(ev, TextoParcial):
                    texto_rodada += ev.texto
                    estado["resposta"] += ev.texto
                    estado["mostrou_texto"] = True
                    yield EventoTexto(ev.texto)
                elif isinstance(ev, PedidoFerramenta) and ferramentas:
                    pedidos.append(ev.chamada)
                elif isinstance(ev, AvisoModelo):
                    avisos.append(ev.texto)
                elif isinstance(ev, RodadaBruta):
                    bruto = ev.conteudo
                elif isinstance(ev, FimModelo) and ev.modelo:
                    estado["modelo"] = ev.modelo
            if not pedidos:
                return
            turnos.append(Turno("modelo", texto=texto_rodada or None, chamadas=pedidos, bruto=bruto))
            respostas = []
            for chamada in pedidos:
                yield EventoFerramenta(chamada.nome, chamada.args)
                respostas.append(RespostaFerramenta(chamada.nome, executar_ferramenta(chamada.nome, chamada.args, ctx), chamada.id))
            turnos.append(Turno("ferramenta", respostas=respostas))
            rodadas += 1
            if rodadas == self.max_rodadas:
                avisos.append(AVISO_LIMITE_RODADAS.format(n=self.max_rodadas))

    def responder(self, pergunta: str, historico: list[tuple[str, str]], modo: str | None = None,
                  documentos: list[dict] | None = None) -> Iterator[Evento]:
        sistema = compor_prompt_sistema(self.harness, modo)
        if documentos:
            sistema += self._secao_documentos(documentos)
        anteriores, cortou = self._historico(historico)
        avisos_base: list[str] = [AVISO_HISTORICO_CORTADO] if cortou else []
        provedores = [self.provedor] + ([self.reserva] if self.reserva else [])
        for posicao, provedor in enumerate(provedores):
            # cada tentativa recomeça do zero: leituras e minutas de uma tentativa descartada não contam
            ctx = ContextoFerramentas(self.conn, self.embedder, self.harness, documentos_conversa=list(documentos or []))
            turnos = anteriores + [Turno("usuario", texto=pergunta)]
            avisos, estado = list(avisos_base), {"resposta": "", "mostrou_texto": False, "modelo": None}
            try:
                yield from self._tentativa(provedor, sistema, turnos, modo, ctx, avisos, estado)
            except ErroModelo as e:
                # principal sobrecarregado e nenhum texto da resposta mostrado: a pergunta vai inteira ao reserva
                if e.sobrecarga and not estado["mostrou_texto"] and posicao + 1 < len(provedores):
                    continue
                yield EventoErro(e.mensagem_usuario, e.temporario)
                yield EventoFim(estado["resposta"], [], avisos, [], completa=False)
                return
            if posicao:
                avisos.append(AVISO_RESERVA_PROVEDOR.format(
                    principal=self.provedor.rotulo, modelo_principal=self._nome_modelo(self.provedor, modo),
                    reserva=provedor.rotulo, modelo_reserva=self._nome_modelo(provedor, modo)))
            break
        resposta = estado["resposta"]

        if not resposta.strip() and not ctx.documentos:
            yield EventoErro(ERRO_RESPOSTA_VAZIA, True)
            yield EventoFim(resposta, [], avisos, [], completa=False)
            return

        if modo in MODOS_PARECER and not resposta.rstrip().endswith(AVISO_MINUTA):
            complemento = f"\n\n{AVISO_MINUTA}"
            resposta += complemento
            yield EventoTexto(complemento)

        citacoes, avisos_citacao = self._citacoes_e_avisos(resposta, ctx)
        avisos += avisos_citacao
        documentos = []
        for d in ctx.documentos:  # a minuta que será assinada passa pela mesma verificação
            cit_doc, avisos_doc = self._citacoes_e_avisos(d["conteudo_markdown"], ctx)
            documentos.append({**d, "avisos": avisos_doc})
            avisos += avisos_doc
            citacoes += [c for c in cit_doc if c not in citacoes]
        avisos = list(dict.fromkeys(avisos))
        yield EventoCitacoes(citacoes)
        for a in avisos:
            yield EventoAviso(a)
        yield EventoFim(resposta, citacoes, avisos, documentos, completa=True, provedor=provedor.nome,
                        modelo=estado["modelo"] or self._nome_modelo(provedor, modo))
