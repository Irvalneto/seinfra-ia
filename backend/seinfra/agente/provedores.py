"""Provedor da conversa (Gemini, Claude ou Nemotron) e o provedor reserva, montados só a partir da configuração."""

from dataclasses import dataclass
from typing import Literal

from .llm import ModeloLLM

_ROTULOS = {"gemini": "Gemini", "claude": "Claude", "nemotron": "Nemotron"}
_VARIAVEL_CHAVE = {"gemini": "GEMINI_API_KEY", "claude": "ANTHROPIC_API_KEY (ou SEINFRA_ANTHROPIC_API_KEY)",
                   "nemotron": "NVIDIA_API_KEY"}
_CAMPO_CHAVE = {"gemini": "gemini_api_key", "claude": "anthropic_api_key", "nemotron": "nvidia_api_key"}
# reserva automática: o Nemotron só é reserva se pedido; o Gemini tem a chave sempre presente (embeddings)
_RESERVA_AUTOMATICA = {"gemini": "claude", "claude": "gemini", "nemotron": "gemini"}
_RACIOCINIO_NEMOTRON = {"consulta": False, "analise": True, "parecer": True}


class ConfiguracaoInvalida(RuntimeError):
    pass


@dataclass
class Provedor:
    nome: Literal["gemini", "claude", "nemotron"]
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


def validar_chaves(settings) -> None:
    """Recusa a configuração sem a chave de que ela precisa; a mensagem nomeia a variável, nunca o valor."""
    if not _chave(settings, settings.provedor):
        raise ConfiguracaoInvalida(
            f"SEINFRA_PROVEDOR={settings.provedor} exige {_VARIAVEL_CHAVE[settings.provedor]}.")
    if not _chave(settings, "gemini"):
        raise ConfiguracaoInvalida("A busca do acervo usa os embeddings do Gemini: defina GEMINI_API_KEY.")
    reserva = settings.provedor_reserva
    if reserva in _ROTULOS and reserva != settings.provedor and not _chave(settings, reserva):
        raise ConfiguracaoInvalida(f"SEINFRA_PROVEDOR_RESERVA={reserva} exige {_VARIAVEL_CHAVE[reserva]}.")
    if settings.ocr == "claude" and not _chave(settings, "claude"):
        raise ConfiguracaoInvalida(f"SEINFRA_OCR=claude exige {_VARIAVEL_CHAVE['claude']}.")


def _nome_reserva(settings) -> str | None:
    pedida = settings.provedor_reserva
    if pedida is None:  # automático: o outro provedor, se a chave dele existir
        outro = _RESERVA_AUTOMATICA[settings.provedor]
        return outro if _chave(settings, outro) else None
    if pedida == "nenhum" or pedida == settings.provedor:
        return None
    return pedida


def criar_provedores(settings, cliente_gemini=None, cliente_claude=None,
                     cliente_nemotron=None) -> tuple[Provedor, Provedor | None]:
    """(principal, reserva). Com reserva de outro provedor, o Gemini não usa o modelo reserva próprio: uma camada só."""
    validar_chaves(settings)
    nome_reserva = _nome_reserva(settings)
    clientes = {"gemini": cliente_gemini, "claude": cliente_claude, "nemotron": cliente_nemotron}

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
        from .claude import ClaudeLLM, criar_cliente_claude

        cliente = clientes["claude"] or criar_cliente_claude(settings)
        esforcos = {"consulta": settings.claude_esforco_consulta, "analise": settings.claude_esforco_analise,
                    "parecer": settings.claude_esforco_parecer}
        return Provedor("claude", ClaudeLLM(cliente, esforcos), settings.claude_chat_model,
                        settings.claude_parecer_model)

    principal = montar(settings.provedor, com_reserva_interna=nome_reserva is None)
    reserva = montar(nome_reserva, com_reserva_interna=False) if nome_reserva else None
    return principal, reserva
