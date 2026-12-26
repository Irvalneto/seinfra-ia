"""Provedor da conversa (Gemini, Claude ou Nemotron) e o provedor reserva, montados só a partir da configuração."""

from dataclasses import dataclass
from typing import Literal

from .llm import ModeloLLM

_ROTULOS = {"gemini": "Gemini", "claude": "Claude", "nemotron": "Nemotron", "omniroute": "OmniRoute"}
_VARIAVEL_CHAVE = {"gemini": "GEMINI_API_KEY", "claude": "ANTHROPIC_API_KEY (ou SEINFRA_ANTHROPIC_API_KEY)",
                   "nemotron": "NVIDIA_API_KEY", "omniroute": "OMNIROUTE_API_KEY"}
_CAMPO_CHAVE = {"gemini": "gemini_api_key", "claude": "anthropic_api_key", "nemotron": "nvidia_api_key",
                "omniroute": "omniroute_api_key"}
# reserva automática: o Nemotron só é reserva se pedido; o Gemini é reserva quando a chave dele existe
_RESERVA_AUTOMATICA = {"gemini": "claude", "claude": "gemini", "nemotron": "gemini", "omniroute": "gemini"}
_RACIOCINIO_NEMOTRON = {"consulta": False, "analise": True, "parecer": True}
# modelos do OmniRoute exigidos por função: (campo, variável)
_MODELOS_OMNIROUTE = {
    "provedor": (("omniroute_chat_model", "SEINFRA_OMNIROUTE_CHAT_MODEL"),
                 ("omniroute_parecer_model", "SEINFRA_OMNIROUTE_PARECER_MODEL")),
    "ocr": (("omniroute_ocr_model", "SEINFRA_OMNIROUTE_OCR_MODEL"),),
    "embeddings": (("omniroute_embed_model", "SEINFRA_OMNIROUTE_EMBED_MODEL"),),
}


class ConfiguracaoInvalida(RuntimeError):
    pass


@dataclass
class Provedor:
    nome: Literal["gemini", "claude", "nemotron", "omniroute"]
    llm: ModeloLLM
    modelo_consulta: str
    modelo_parecer: str

    @property
    def rotulo(self) -> str:
        return _ROTULOS[self.nome]


def _chave(settings, nome: str) -> bool:
    """Qualquer valor não vazio conta, inclusive o marcador `via-proxy` do desenvolvimento."""
    valor = getattr(settings, _CAMPO_CHAVE[nome])
    return bool(valor and valor.strip())


def _funcoes_por_provedor(settings) -> dict[str, list[tuple[str, str]]]:
    """Para cada provedor, as funções que o usam: (variável de configuração, função)."""
    funcoes = [("SEINFRA_PROVEDOR", "provedor", settings.provedor),
               ("SEINFRA_OCR", "ocr", settings.ocr),
               ("SEINFRA_EMBEDDINGS", "embeddings", settings.embeddings)]
    reserva = settings.provedor_reserva
    if reserva in _ROTULOS and reserva != settings.provedor:
        funcoes.append(("SEINFRA_PROVEDOR_RESERVA", "provedor", reserva))
    uso: dict[str, list[tuple[str, str]]] = {}
    for variavel, funcao, nome in funcoes:
        if nome not in _ROTULOS:  # tesseract não tem chave
            continue
        uso.setdefault(nome, []).append((variavel, funcao))
    return uso


def _exigir_chave(settings, nome: str, variavel: str, funcao: str) -> None:
    if _chave(settings, nome):
        return
    if nome == "gemini" and funcao == "embeddings":
        raise ConfiguracaoInvalida("A busca do acervo usa os embeddings do Gemini: defina GEMINI_API_KEY.")
    raise ConfiguracaoInvalida(f"{variavel}={nome} exige {_VARIAVEL_CHAVE[nome]}.")


def validar_chaves(settings, apenas: set[str] | None = None) -> None:
    """Recusa a configuração sem a chave de que ela precisa; a mensagem nomeia a variável, nunca o valor.

    Cada provedor só é exigido por quem o usa: o Gemini, por exemplo, não é necessário com tudo no OmniRoute.
    `apenas` limita a conferência ao que o comando usa (ex.: {"embeddings"} na CLI do acervo).
    """
    uso = _funcoes_por_provedor(settings)
    if apenas is not None:
        uso = {nome: usadas for nome, todas in uso.items() if (usadas := [(v, f) for v, f in todas if f in apenas])}
    for nome, funcoes in uso.items():
        for variavel, funcao in funcoes:
            _exigir_chave(settings, nome, variavel, funcao)
    if "omniroute" in uso:
        if not (settings.omniroute_base_url or "").strip():
            variavel, _ = uso["omniroute"][0]
            raise ConfiguracaoInvalida(f"{variavel}=omniroute exige SEINFRA_OMNIROUTE_BASE_URL.")
        if not settings.omniroute_base_url.endswith("/v1"):
            raise ConfiguracaoInvalida(
                "SEINFRA_OMNIROUTE_BASE_URL deve terminar em /v1 (ex.: http://omniroute:20128/v1).")
        for variavel, funcao in uso["omniroute"]:
            for campo, nome_var in _MODELOS_OMNIROUTE[funcao]:
                if not (getattr(settings, campo) or "").strip():
                    raise ConfiguracaoInvalida(f"{variavel}=omniroute exige {nome_var}.")


def _nome_reserva(settings) -> str | None:
    pedida = settings.provedor_reserva
    if pedida is None:  # automático: o outro provedor, se a chave dele existir
        outro = _RESERVA_AUTOMATICA[settings.provedor]
        return outro if _chave(settings, outro) else None
    if pedida == "nenhum" or pedida == settings.provedor:
        return None
    return pedida


def criar_provedores(settings, cliente_gemini=None, cliente_claude=None,
                     cliente_nemotron=None, cliente_omniroute=None) -> tuple[Provedor, Provedor | None]:
    """(principal, reserva). Com reserva de outro provedor, o Gemini não usa o modelo reserva próprio: uma camada só."""
    validar_chaves(settings)
    nome_reserva = _nome_reserva(settings)
    clientes = {"gemini": cliente_gemini, "claude": cliente_claude, "nemotron": cliente_nemotron,
                "omniroute": cliente_omniroute}

    def montar(nome: str, com_reserva_interna: bool) -> Provedor:
        if nome == "gemini":
            from .llm import GeminiLLM, criar_cliente_gemini

            cliente = clientes["gemini"] or criar_cliente_gemini(settings)
            reserva_interna = (settings.modelo_reserva or None) if com_reserva_interna else None
            return Provedor("gemini", GeminiLLM(cliente, reserva=reserva_interna), settings.chat_model,
                            settings.parecer_model)
        if nome == "nemotron":
            from .openai_compat import OpenAICompativelLLM, criar_cliente_openai

            cliente = clientes["nemotron"] or criar_cliente_openai(settings.nemotron_base_url, settings.nvidia_api_key,
                                                                   settings.llm_timeout_s)
            return Provedor("nemotron", OpenAICompativelLLM(cliente, _ROTULOS["nemotron"], _RACIOCINIO_NEMOTRON),
                            settings.nemotron_chat_model, settings.nemotron_parecer_model)
        if nome == "omniroute":
            from .openai_compat import OpenAICompativelLLM, criar_cliente_openai

            cliente = clientes["omniroute"] or criar_cliente_openai(
                settings.omniroute_base_url, settings.omniroute_api_key, settings.llm_timeout_s)
            llm = OpenAICompativelLLM(cliente, _ROTULOS["omniroute"], None,
                                      segurar_texto=settings.omniroute_segurar_texto)
            return Provedor("omniroute", llm, settings.omniroute_chat_model, settings.omniroute_parecer_model)
        from .claude import ClaudeLLM, criar_cliente_claude

        cliente = clientes["claude"] or criar_cliente_claude(settings)
        esforcos = {"consulta": settings.claude_esforco_consulta, "analise": settings.claude_esforco_analise,
                    "parecer": settings.claude_esforco_parecer}
        return Provedor("claude", ClaudeLLM(cliente, esforcos), settings.claude_chat_model,
                        settings.claude_parecer_model)

    principal = montar(settings.provedor, com_reserva_interna=nome_reserva is None)
    reserva = montar(nome_reserva, com_reserva_interna=False) if nome_reserva else None
    return principal, reserva
