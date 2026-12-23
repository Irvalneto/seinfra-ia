"""Adaptador Claude (Anthropic Messages API) da camada ModeloLLM: streaming + laço de ferramentas manual."""

import json
from collections.abc import Iterator

from .llm import (ESPERAS_REPETICAO, AvisoModelo, ChamadaFerramenta, ErroModelo, Esforco, EventoModelo, FimModelo,
                  PedidoFerramenta, RodadaBruta, TextoParcial, Turno)

AVISO_TRUNCADA_CLAUDE = "A resposta do Claude foi truncada por tamanho; peça a continuação se precisar."
AVISO_FALLBACK = "O modelo {pedido} recusou parte da pergunta; esta resposta foi concluída pelo modelo {servido}."
ERRO_RECUSA = "O modelo recusou esta pergunta. Reformule e tente de novo."
ERRO_FERRAMENTA_INVALIDA = "O Claude gerou uma chamada de ferramenta inválida. Tente de novo."
ERRO_COTA_CLAUDE = "O limite de uso do Claude foi atingido. Tente de novo em alguns minutos."
ERRO_SEM_RESPOSTA_CLAUDE = "O Claude não respondeu. Tente de novo."
ERRO_CLAUDE = "Erro ao consultar o Claude (código {status}). Tente de novo mais tarde."
ERRO_CLAUDE_INESPERADO = "Erro inesperado ao consultar o Claude. Tente de novo."

MAX_TOKENS = 64000
BETA_FALLBACK = "server-side-fallback-2026-07-01"
_FIM_NORMAL = {"end_turn", "tool_use", "stop_sequence"}


def criar_cliente_claude(settings):
    """Cliente Anthropic com tempo-limite; as repetições ficam com o ClaudeLLM (mesma regra do Gemini)."""
    import anthropic

    return anthropic.Anthropic(api_key=settings.anthropic_api_key or "via-proxy", timeout=settings.llm_timeout_s,
                               max_retries=0)


def _traduzir_erro(e: Exception) -> ErroModelo:
    """Mensagens fixas em português: nada do corpo da resposta, id da requisição ou cabeçalhos chega ao usuário."""
    import anthropic

    if isinstance(e, ErroModelo):
        return e
    if isinstance(e, anthropic.APIStatusError):
        # erro que chega como evento SSE depois do 200: o tipo está no corpo, não no status
        corpo = e.body if isinstance(e.body, dict) else {}
        tipo = (corpo.get("error") or {}).get("type") if isinstance(corpo.get("error"), dict) else None
        if e.status_code == 429 or tipo == "rate_limit_error":  # cota: o outro provedor (com cota própria) pode atender
            return ErroModelo(ERRO_COTA_CLAUDE, True, sobrecarga=True)
        if e.status_code >= 500 or tipo in ("overloaded_error", "api_error"):  # 500/503/529 (sobrecarga)
            return ErroModelo(ERRO_SEM_RESPOSTA_CLAUDE, True, sobrecarga=True)
        return ErroModelo(ERRO_CLAUDE.format(status=e.status_code), False)
    if isinstance(e, anthropic.APIConnectionError):  # inclui tempo esgotado
        return ErroModelo(ERRO_SEM_RESPOSTA_CLAUDE, True, sobrecarga=True)
    return ErroModelo(ERRO_CLAUDE_INESPERADO, False)


def _ferramenta(d: dict) -> dict:
    return {"name": d["name"], "description": d["description"],
            "input_schema": d.get("parameters") or {"type": "object", "properties": {}}, "eager_input_streaming": True}


def _mensagens(turnos: list[Turno]) -> list[dict]:
    mensagens: list[dict] = []
    ids_pendentes: list[str] = []  # ids gerados para as chamadas reconstruídas, na ordem das respostas
    gerados = 0
    for t in turnos:
        if t.papel == "usuario":
            if t.texto:
                mensagens.append({"role": "user", "content": t.texto})
        elif t.papel == "modelo":
            if isinstance(t.bruto, list):  # blocos do próprio Claude (raciocínio incluído) voltam intactos
                mensagens.append({"role": "assistant", "content": t.bruto})
                ids_pendentes = [c.id for c in t.chamadas]
                continue
            conteudo: list[dict] = [{"type": "text", "text": t.texto}] if t.texto else []
            ids_pendentes = []
            for c in t.chamadas:  # ChamadaFerramenta.bruto (parte do Gemini) não serve ao Claude
                if c.id:
                    id_ = c.id
                else:
                    gerados += 1
                    id_ = f"chamada_{gerados}"
                ids_pendentes.append(id_)
                conteudo.append({"type": "tool_use", "id": id_, "name": c.nome, "input": c.args})
            if conteudo:
                mensagens.append({"role": "assistant", "content": conteudo})
        else:
            blocos = []
            for i, r in enumerate(t.respostas):
                id_ = r.id or (ids_pendentes[i] if i < len(ids_pendentes) else f"chamada_{i + 1}")
                blocos.append({"type": "tool_result", "tool_use_id": id_,
                               "content": json.dumps(r.resposta, ensure_ascii=False)})
            if blocos:
                mensagens.append({"role": "user", "content": blocos})
    return mensagens


def _entrada_valida(entrada, declaracao: dict | None) -> bool:
    if not isinstance(entrada, dict):
        return False
    obrigatorias = ((declaracao or {}).get("parameters") or {}).get("required") or []
    return all(k in entrada for k in obrigatorias)


class ClaudeLLM:
    def __init__(self, client, esforcos: dict[str, str], dormir=None):
        import time

        self._client = client
        self._esforcos = esforcos
        self._dormir = dormir or time.sleep

    def gerar(self, sistema: str, turnos: list[Turno], ferramentas: list[dict], modelo: str,
              esforco: Esforco | None = None) -> Iterator[EventoModelo]:
        pedido = {
            "model": modelo, "max_tokens": MAX_TOKENS, "system": sistema, "messages": _mensagens(turnos),
            "thinking": {"type": "adaptive"}, "output_config": {"effort": self._esforcos[esforco or "consulta"]},
            "cache_control": {"type": "ephemeral"}, "betas": [BETA_FALLBACK], "fallbacks": "default",
        }
        if ferramentas:
            pedido["tools"] = [_ferramenta(d) for d in ferramentas]
        else:
            # a API recusa tool_use/tool_result no histórico sem ferramentas declaradas: declara e desliga
            usadas = list(dict.fromkeys(c.nome for t in turnos if t.papel == "modelo" for c in t.chamadas))
            if usadas:
                pedido["tools"] = [{"name": n, "input_schema": {"type": "object"}} for n in usadas]
                pedido["tool_choice"] = {"type": "none"}
        declaracoes = {d["name"]: d for d in ferramentas}
        estado = {"emitiu": False}
        for tentativa in range(len(ESPERAS_REPETICAO) + 1):
            try:
                yield from self._uma_chamada(pedido, modelo, declaracoes, estado)
                break
            except Exception as e:  # noqa: BLE001 — erros da API/rede viram mensagem em português
                erro = _traduzir_erro(e)
                cota = erro.mensagem_usuario == ERRO_COTA_CLAUDE
                # só repete se nada foi mostrado; cota (429) não melhora em segundos
                if erro.temporario and not estado["emitiu"] and not cota and tentativa < len(ESPERAS_REPETICAO):
                    self._dormir(ESPERAS_REPETICAO[tentativa])
                    continue
                raise erro from e
        yield FimModelo()

    def _uma_chamada(self, pedido: dict, modelo: str, declaracoes: dict, estado: dict) -> Iterator[EventoModelo]:
        avisou_fallback = False
        with self._client.beta.messages.stream(**pedido) as stream:
            try:
                for ev in stream:
                    tipo = getattr(ev, "type", None)
                    if tipo == "text" and ev.text:
                        estado["emitiu"] = True
                        yield TextoParcial(ev.text)
                    elif tipo == "content_block_start" and getattr(ev.content_block, "type", None) == "fallback":
                        # outro modelo assumiu: o aviso sai já, para nenhum erro posterior escondê-lo
                        avisou_fallback = True
                        yield AvisoModelo(AVISO_FALLBACK.format(pedido=modelo, servido=ev.content_block.to.model))
            except ValueError as e:  # JSON de entrada de ferramenta ilegível no stream
                raise ErroModelo(ERRO_FERRAMENTA_INVALIDA, True) from e
            msg = stream.get_final_message()
        iteracoes = getattr(getattr(msg, "usage", None), "iterations", None) or []
        if not avisou_fallback and any(getattr(it, "type", None) == "fallback_message" for it in iteracoes):
            yield AvisoModelo(AVISO_FALLBACK.format(pedido=modelo, servido=msg.model))
        motivo = msg.stop_reason
        if motivo == "refusal":
            raise ErroModelo(ERRO_RECUSA, False)
        if motivo != "max_tokens" and motivo not in _FIM_NORMAL:
            raise ErroModelo(f"O Claude interrompeu a resposta ({motivo}). Reformule a pergunta e tente de novo.", False)
        conteudo = _depois_da_fronteira(list(msg.content))
        avisos, pedidos = [], []
        if motivo == "max_tokens":  # um tool_use cortado teria argumentos pela metade: nenhum roda
            avisos.append(AvisoModelo(AVISO_TRUNCADA_CLAUDE))
        else:
            for b in conteudo:
                if getattr(b, "type", None) != "tool_use":
                    continue
                if not _entrada_valida(b.input, declaracoes.get(b.name)):
                    raise ErroModelo(ERRO_FERRAMENTA_INVALIDA, True)
                pedidos.append(PedidoFerramenta(ChamadaFerramenta(b.name, dict(b.input), b.id)))
        yield from avisos
        yield from pedidos
        yield RodadaBruta(conteudo)


_SO_ANTES_DA_FRONTEIRA = {"thinking", "redacted_thinking", "tool_use", "server_tool_use"}


def _depois_da_fronteira(conteudo: list) -> list:
    """Após um fallback no meio da resposta, raciocínio e chamadas de ferramenta do modelo que recusou (antes do
    último bloco `fallback`) não valem nem são reenviados; o texto e o próprio bloco `fallback` ficam no lugar."""
    fronteiras = [i for i, b in enumerate(conteudo) if getattr(b, "type", None) == "fallback"]
    if not fronteiras:
        return conteudo
    ultima = fronteiras[-1]
    return [b for i, b in enumerate(conteudo) if i >= ultima or getattr(b, "type", None) not in _SO_ANTES_DA_FRONTEIRA]
