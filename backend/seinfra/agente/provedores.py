"""Provedor da conversa (Gemini ou Claude) e o provedor reserva, montados só a partir da configuração."""

from dataclasses import dataclass
from typing import Literal

from .llm import ModeloLLM

_ROTULOS = {"gemini": "Gemini", "claude": "Claude"}
_VARIAVEL_CHAVE = {"gemini": "GEMINI_API_KEY", "claude": "ANTHROPIC_API_KEY (ou SEINFRA_ANTHROPIC_API_KEY)"}


class ConfiguracaoInvalida(RuntimeError):
    pass


@dataclass
class Provedor:
    nome: Literal["gemini", "claude"]
    llm: ModeloLLM
    modelo_consulta: str
    modelo_parecer: str

    @property
    def rotulo(self) -> str:
        return _ROTULOS[self.nome]


def _chave(settings, nome: str) -> bool:
    """Qualquer valor não vazio conta, inclusive o marcador `via-proxy` do desenvolvimento."""
    valor = settings.gemini_api_key if nome == "gemini" else settings.anthropic_api_key
    return bool(valor and valor.strip())


def _outro(nome: str) -> str:
    return "claude" if nome == "gemini" else "gemini"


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
        outro = _outro(settings.provedor)
        return outro if _chave(settings, outro) else None
    if pedida == "nenhum" or pedida == settings.provedor:
        return None
    return pedida


def criar_provedores(settings, cliente_gemini=None, cliente_claude=None) -> tuple[Provedor, Provedor | None]:
    """(principal, reserva). Com reserva de outro provedor, o Gemini não usa o modelo reserva próprio: uma camada só."""
    validar_chaves(settings)
    nome_reserva = _nome_reserva(settings)
    clientes = {"gemini": cliente_gemini, "claude": cliente_claude}

    def montar(nome: str, com_reserva_interna: bool) -> Provedor:
        if nome == "gemini":
            from .llm import GeminiLLM, criar_cliente_gemini

            cliente = clientes["gemini"] or criar_cliente_gemini(settings)
            reserva_interna = (settings.modelo_reserva or None) if com_reserva_interna else None
            return Provedor("gemini", GeminiLLM(cliente, reserva=reserva_interna), settings.chat_model,
                            settings.parecer_model)
        from .claude import ClaudeLLM, criar_cliente_claude

        cliente = clientes["claude"] or criar_cliente_claude(settings)
        esforcos = {"consulta": settings.claude_esforco_consulta, "analise": settings.claude_esforco_analise,
                    "parecer": settings.claude_esforco_parecer}
        return Provedor("claude", ClaudeLLM(cliente, esforcos), settings.claude_chat_model,
                        settings.claude_parecer_model)

    principal = montar(settings.provedor, com_reserva_interna=nome_reserva is None)
    reserva = montar(nome_reserva, com_reserva_interna=False) if nome_reserva else None
    return principal, reserva
