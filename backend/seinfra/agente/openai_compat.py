"""Adaptador genérico de APIs no formato OpenAI Chat Completions (ex.: NVIDIA Nemotron) da camada ModeloLLM:
streaming + laço de ferramentas manual, com as mesmas regras de segurança do adaptador Claude."""

import json
from collections.abc import Iterator

from .llm import (
    ESPERAS_REPETICAO,
    AvisoModelo,
    ChamadaFerramenta,
    ErroModelo,
    Esforco,
    EventoModelo,
    FimModelo,
    PedidoFerramenta,
    RodadaBruta,
    TextoParcial,
    Turno,
)

ERRO_COTA = "O limite de uso do {rotulo} foi atingido. Tente de novo em alguns minutos."
ERRO_SEM_RESPOSTA = "O {rotulo} não respondeu. Tente de novo."
ERRO_STATUS = "Erro ao consultar o {rotulo} (código {status}). Tente de novo mais tarde."
ERRO_INESPERADO = "Erro inesperado ao consultar o {rotulo}. Tente de novo."
ERRO_FERRAMENTA_INVALIDA = "O {rotulo} gerou uma chamada de ferramenta inválida. Tente de novo."
ERRO_FILTRO = "O {rotulo} recusou esta pergunta. Reformule e tente de novo."
ERRO_CREDITO = "O crédito do {rotulo} acabou. Tente de novo mais tarde."
AVISO_RACIOCINIO = "Parte do raciocínio do {rotulo} pode ter aparecido na resposta."
AVISO_TRUNCADA = "A resposta do {rotulo} foi truncada por tamanho; peça a continuação se precisar."

MAX_TOKENS = 16384
_FIM_NORMAL = {"stop", "tool_calls"}
_ABRE, _FECHA = "<think>", "</think>"


def criar_cliente_openai(base_url: str | None, api_key: str | None, timeout_s: int):
    """Cliente OpenAI com tempo-limite; as repetições ficam com o adaptador (mesma regra do Gemini e do Claude).
    Sem endereço, recusa: o SDK cairia no api.openai.com e mandaria a chave para lá."""
    import openai

    if not (base_url or "").strip():
        from .provedores import ConfiguracaoInvalida

        raise ConfiguracaoInvalida("O endereço da API (base_url) não foi definido.")

    return openai.OpenAI(base_url=base_url, api_key=api_key or "via-proxy", timeout=timeout_s, max_retries=0)


class _SemFim(Exception):
    """O stream terminou sem finish_reason (conexão cortada no meio)."""


def _traduzir_erro(e: Exception, rotulo: str) -> ErroModelo:
    """Mensagens fixas em português: nada do corpo da resposta, id da requisição ou cabeçalhos chega ao usuário."""
    import openai

    if isinstance(e, ErroModelo):
        return e
    if isinstance(e, _SemFim):
        return ErroModelo(ERRO_SEM_RESPOSTA.format(rotulo=rotulo), True, sobrecarga=True)
    if isinstance(e, openai.APIStatusError):
        if e.status_code == 402:  # crédito esgotado: a reserva pode atender; repetir não adianta
            return ErroModelo(ERRO_CREDITO.format(rotulo=rotulo), True, sobrecarga=True)
        if e.status_code == 429:  # limite/cota: o outro provedor (com cota própria) pode atender
            return ErroModelo(ERRO_COTA.format(rotulo=rotulo), True, sobrecarga=True)
        if e.status_code >= 500:
            return ErroModelo(ERRO_SEM_RESPOSTA.format(rotulo=rotulo), True, sobrecarga=True)
        return ErroModelo(ERRO_STATUS.format(rotulo=rotulo, status=e.status_code), False)
    if isinstance(e, openai.APIConnectionError):  # inclui tempo esgotado
        return ErroModelo(ERRO_SEM_RESPOSTA.format(rotulo=rotulo), True, sobrecarga=True)
    if isinstance(e, openai.APIError):  # erro dentro do stream (HTTP 200): o código, se houver, vem no corpo
        codigo = e.body.get("code") if isinstance(e.body, dict) else None
        if codigo in (402, "402"):
            return ErroModelo(ERRO_CREDITO.format(rotulo=rotulo), True, sobrecarga=True)
        if codigo in (429, "429"):
            return ErroModelo(ERRO_COTA.format(rotulo=rotulo), True, sobrecarga=True)
        return ErroModelo(ERRO_SEM_RESPOSTA.format(rotulo=rotulo), True, sobrecarga=True)
    return ErroModelo(ERRO_INESPERADO.format(rotulo=rotulo), False)


def _ferramenta(d: dict) -> dict:
    return {"type": "function", "function": {"name": d["name"], "description": d["description"],
                                             "parameters": d.get("parameters") or {"type": "object", "properties": {}}}}


def _chamada(id_: str, nome: str, argumentos: str) -> dict:
    return {"id": id_, "type": "function", "function": {"name": nome, "arguments": argumentos}}


def _mensagens(sistema: str, turnos: list[Turno]) -> list[dict]:
    mensagens: list[dict] = [{"role": "system", "content": sistema}]
    ids_pendentes: list[str] = []  # ids das chamadas da última rodada do modelo, na ordem das respostas
    gerados = 0
    for t in turnos:
        if t.papel == "usuario":
            if t.texto:
                mensagens.append({"role": "user", "content": t.texto})
        elif t.papel == "modelo":
            if isinstance(t.bruto, dict):  # mensagem deste próprio adaptador: volta intacta
                mensagens.append(t.bruto)
                ids_pendentes = [c.id for c in t.chamadas]
                continue
            # turno de outro provedor (bruto do Gemini/Claude não serve aqui): reconstrói de texto e chamadas
            ids_pendentes, chamadas = [], []
            for c in t.chamadas:
                if not c.id:
                    gerados += 1
                id_ = c.id or f"chamada_{gerados}"
                ids_pendentes.append(id_)
                chamadas.append(_chamada(id_, c.nome, json.dumps(c.args, ensure_ascii=False)))
            if t.texto or chamadas:
                msg = {"role": "assistant", "content": t.texto or None}
                if chamadas:
                    msg["tool_calls"] = chamadas
                mensagens.append(msg)
        else:
            for i, r in enumerate(t.respostas):
                id_ = r.id or (ids_pendentes[i] if i < len(ids_pendentes) else f"chamada_{i + 1}")
                mensagens.append({"role": "tool", "tool_call_id": id_,
                                  "content": json.dumps(r.resposta, ensure_ascii=False)})
    return mensagens


def _args_validos(texto: str, declaracao: dict | None) -> dict | None:
    try:
        args = json.loads(texto) if texto.strip() else {}
    except ValueError:
        return None
    if not isinstance(args, dict):
        return None
    obrigatorias = ((declaracao or {}).get("parameters") or {}).get("required") or []
    return args if all(k in args for k in obrigatorias) else None


class _FiltroThink:
    """Descarta o raciocínio que alguns modelos põem no content: um bloco <think>…</think> no início do texto e,
    sem abertura, o que vier antes de um </think>. Sem `segurar`, o texto sem abertura segue ao usuário e só o
    </think> avulso é removido (`removeu_fecho` avisa); com `segurar`, o texto fica retido até o </think>
    (tudo antes dele é descartado) ou até o fim do stream (aí sai inteiro)."""

    def __init__(self, segurar: bool = False):
        self._segurar = segurar
        self._buffer, self._estado = "", "inicio"  # inicio | dentro | retido | fora
        self.removeu_fecho = False

    def passar(self, pedaco: str) -> str:
        if self._estado == "fora" and not self._buffer and _FECHA not in pedaco and not _cauda_de_fecho(pedaco):
            return pedaco
        self._buffer += pedaco
        if self._estado == "inicio":
            inicio = self._buffer.lstrip()
            if len(inicio) < len(_ABRE) and _ABRE.startswith(inicio):
                return ""  # ainda não dá para decidir
            self._estado = "dentro" if inicio.startswith(_ABRE) else ("retido" if self._segurar else "fora")
        if self._estado in ("dentro", "retido"):
            fim = self._buffer.find(_FECHA)
            if fim < 0:
                return ""
            self._buffer = self._buffer[fim + len(_FECHA):].lstrip()
            self._estado = "fora"
        saida = ""
        while True:  # estado "fora": remove </think> avulsos e segura só a cauda que pode virar um
            i = self._buffer.find(_FECHA)
            if i < 0:
                break
            if not self._segurar:
                self.removeu_fecho = True
            saida += self._buffer[:i]
            self._buffer = self._buffer[i + len(_FECHA):]
        n = _cauda_de_fecho(self._buffer)
        saida += self._buffer[:len(self._buffer) - n]
        self._buffer = self._buffer[len(self._buffer) - n:]
        return saida

    def resto(self) -> str:
        """Texto retido que nunca virou <think> (ex.: a resposta inteira era "<t", ou texto retido sem </think>)."""
        saida = self._buffer if self._estado in ("inicio", "retido", "fora") else ""
        self._buffer = ""
        return saida


def _cauda_de_fecho(texto: str) -> int:
    """Tamanho do maior sufixo de `texto` que é prefixo próprio de </think> (pode estar chegando)."""
    for n in range(min(len(_FECHA) - 1, len(texto)), 0, -1):
        if _FECHA.startswith(texto[-n:]):
            return n
    return 0


class OpenAICompativelLLM:
    def __init__(self, client, rotulo: str, raciocinio: dict[str, bool] | None, dormir=None,
                 segurar_texto: bool = False):
        import time

        self._client = client
        self._rotulo = rotulo
        self._raciocinio = raciocinio
        self._dormir = dormir or time.sleep
        self._segurar_texto = segurar_texto

    def gerar(self, sistema: str, turnos: list[Turno], ferramentas: list[dict], modelo: str,
              esforco: Esforco | None = None) -> Iterator[EventoModelo]:
        pedido = {
            "model": modelo, "messages": _mensagens(sistema, turnos), "stream": True, "max_tokens": MAX_TOKENS,
        }
        if self._raciocinio is not None:  # sem o dicionário, o servidor não recebe controle de raciocínio
            pedido["extra_body"] = {"chat_template_kwargs": {"enable_thinking": self._raciocinio[esforco or "consulta"]}}
        if ferramentas:
            pedido["tools"] = [_ferramenta(d) for d in ferramentas]
        else:
            # histórico com chamadas de ferramenta e nenhuma declarada: declara as usadas e desliga
            usadas = list(dict.fromkeys(c.nome for t in turnos if t.papel == "modelo" for c in t.chamadas))
            if usadas:
                pedido["tools"] = [_ferramenta({"name": n, "description": n}) for n in usadas]
                pedido["tool_choice"] = "none"
        declaracoes = {d["name"]: d for d in ferramentas}
        estado = {"emitiu": False, "modelo": None}
        for tentativa in range(len(ESPERAS_REPETICAO) + 1):
            try:
                yield from self._uma_chamada(pedido, declaracoes, estado)
                break
            except Exception as e:
                erro = _traduzir_erro(e, self._rotulo)
                sem_repetir = erro.mensagem_usuario in (ERRO_COTA.format(rotulo=self._rotulo),
                                                        ERRO_CREDITO.format(rotulo=self._rotulo))
                # só repete se nada foi mostrado; cota (429) e crédito (402) não melhoram em segundos
                if erro.temporario and not estado["emitiu"] and not sem_repetir and tentativa < len(ESPERAS_REPETICAO):
                    self._dormir(ESPERAS_REPETICAO[tentativa])
                    continue
                raise erro from e
        yield FimModelo(modelo=estado["modelo"])

    def _uma_chamada(self, pedido: dict, declaracoes: dict, estado: dict) -> Iterator[EventoModelo]:
        filtro, texto, motivo = _FiltroThink(self._segurar_texto), "", None
        chamadas: list[dict] = []  # na ordem de chegada
        por_indice: dict[int, dict] = {}
        avisou = False
        for chunk in self._client.chat.completions.create(**pedido):
            modelo_servido = getattr(chunk, "model", None)
            if modelo_servido:
                estado["modelo"] = modelo_servido
            for escolha in getattr(chunk, "choices", None) or []:
                delta = escolha.delta
                if delta is not None:
                    visivel = filtro.passar(getattr(delta, "content", None) or "")
                    if visivel:
                        estado["emitiu"] = True
                        texto += visivel
                        yield TextoParcial(visivel)
                    if filtro.removeu_fecho and not avisou:
                        avisou = True
                        yield AvisoModelo(AVISO_RACIOCINIO.format(rotulo=self._rotulo))
                    for tc in getattr(delta, "tool_calls", None) or []:
                        _acumular_chamada(chamadas, por_indice, tc)
                motivo = escolha.finish_reason or motivo
        if motivo is None:  # o texto retido pelo filtro não foi mostrado: ainda dá para repetir ou ir à reserva
            raise _SemFim()
        resto = filtro.resto()
        if resto:
            estado["emitiu"] = True
            texto += resto
            yield TextoParcial(resto)
        if motivo == "content_filter":
            raise ErroModelo(ERRO_FILTRO.format(rotulo=self._rotulo), False)
        if motivo != "length" and motivo not in _FIM_NORMAL:
            raise ErroModelo(ERRO_INESPERADO.format(rotulo=self._rotulo), False)
        bruto: dict = {"role": "assistant", "content": texto or None}
        if motivo == "length":  # uma chamada cortada teria argumentos pela metade: nenhuma roda
            yield AvisoModelo(AVISO_TRUNCADA.format(rotulo=self._rotulo))
            yield RodadaBruta(bruto)
            return
        pedidos = []
        for i, c in enumerate(chamadas):
            args = _args_validos(c["args"], declaracoes.get(c["nome"]))
            if args is None or not c["nome"]:
                raise ErroModelo(ERRO_FERRAMENTA_INVALIDA.format(rotulo=self._rotulo), True)
            id_ = c["id"] or f"chamada_{i + 1}"
            # argumentos reenviados normalizados ("" vira "{}"): alguns servidores rejeitam vazio no histórico
            pedidos.append((PedidoFerramenta(ChamadaFerramenta(c["nome"], args, id_)),
                            _chamada(id_, c["nome"], json.dumps(args, ensure_ascii=False))))
        if not texto and not pedidos:  # só raciocínio: nada para mostrar
            raise ErroModelo(ERRO_SEM_RESPOSTA.format(rotulo=self._rotulo), True, sobrecarga=True)
        if pedidos:
            bruto["tool_calls"] = [m for _, m in pedidos]
        for p, _ in pedidos:
            yield p
        yield RodadaBruta(bruto)


def _acumular_chamada(chamadas: list[dict], por_indice: dict[int, dict], tc) -> None:
    """Junta os pedaços de uma chamada de ferramenta. Com `index`, é por ele; sem, uma chamada nova começa
    quando chega um id diferente do da última (servidores que não mandam index)."""
    indice = getattr(tc, "index", None)
    if indice is not None:
        c = por_indice.get(indice)
        if c is None:
            c = por_indice[indice] = {"id": None, "nome": "", "args": ""}
            chamadas.append(c)
    elif not chamadas or (tc.id and chamadas[-1]["id"] and tc.id != chamadas[-1]["id"]):
        c = {"id": None, "nome": "", "args": ""}
        chamadas.append(c)
    else:
        c = chamadas[-1]
    c["id"] = tc.id or c["id"]
    fn = getattr(tc, "function", None)
    if fn is not None:
        nome = fn.name or ""
        if not c["nome"] or nome.startswith(c["nome"]):  # vazio recebe; igual mantém; cumulativo substitui
            c["nome"] = nome or c["nome"]
        elif nome != c["nome"]:
            c["nome"] += nome  # pedaço de um nome partido
        c["args"] += fn.arguments or ""
