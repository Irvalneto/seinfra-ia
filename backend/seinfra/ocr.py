"""OCR de páginas escaneadas: Gemini (padrão) e Tesseract local (reserva quando a cota do Gemini acaba)."""

import logging
import shutil
import subprocess
from typing import Protocol

PROMPT_OCR = (
    "Transcreva fielmente, em português, todo o texto desta página de documento oficial. "
    "Preserve a numeração de artigos (\"Art.\"), parágrafos, incisos e alíneas, cada um em sua própria linha. "
    "Tabelas devem ser transcritas em Markdown. Não acrescente comentários, resumos nem texto que não esteja na imagem."
)


logger = logging.getLogger(__name__)


class CotaOcrEsgotada(Exception):
    """A cota do motor de OCR acabou (ex.: 429 do Gemini)."""


class Ocr(Protocol):
    ultimo_motor: str

    def texto_da_pagina(self, png: bytes) -> str: ...


class GeminiOcr:
    ultimo_motor = "gemini"

    def __init__(self, client, modelo: str):
        self._client = client
        self._modelo = modelo

    def texto_da_pagina(self, png: bytes) -> str:
        from google.genai import types

        try:
            resp = self._client.models.generate_content(
                model=self._modelo,
                contents=[types.Part.from_bytes(data=png, mime_type="image/png"), PROMPT_OCR],
            )
        except Exception as e:  # noqa: BLE001
            if getattr(e, "code", None) == 429:
                raise CotaOcrEsgotada(str(e)[:200]) from e
            raise
        return (resp.text or "").strip()


class ClaudeOcr:
    """OCR pelo Claude (só com SEINFRA_OCR=claude): a página vai como imagem PNG com o mesmo PROMPT_OCR."""

    ultimo_motor = "claude"

    def __init__(self, client, modelo: str):
        self._client = client
        self._modelo = modelo

    def texto_da_pagina(self, png: bytes) -> str:
        import base64

        import anthropic

        conteudo = [{"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                                 "data": base64.b64encode(png).decode()}},
                    {"type": "text", "text": PROMPT_OCR}]
        try:
            resp = self._client.messages.create(model=self._modelo, max_tokens=8000, output_config={"effort": "low"},
                                                messages=[{"role": "user", "content": conteudo}])
        except anthropic.RateLimitError as e:  # cota: o resto do documento vai ao Tesseract
            raise CotaOcrEsgotada("limite de uso do Claude atingido") from e
        if resp.stop_reason == "refusal":  # só esta página vai à reserva
            raise RuntimeError("o Claude recusou ler esta página")
        if resp.stop_reason == "max_tokens":  # texto cortado não pode ser gravado como página completa
            raise RuntimeError("leitura do Claude cortada por tamanho")
        return "".join(b.text for b in resp.content if getattr(b, "type", None) == "text").strip()


class TesseractOcr:
    """OCR local com o binário `tesseract` (pacotes tesseract-ocr e tesseract-ocr-por)."""

    ultimo_motor = "tesseract"

    @staticmethod
    def disponivel() -> bool:
        return shutil.which("tesseract") is not None

    def texto_da_pagina(self, png: bytes) -> str:
        r = subprocess.run(["tesseract", "stdin", "stdout", "-l", "por", "--psm", "3"],
                           input=png, capture_output=True, timeout=120, check=False)
        if r.returncode != 0:
            raise RuntimeError(f"tesseract falhou: {r.stderr.decode('utf-8', 'replace')[:200]}")
        return r.stdout.decode("utf-8", "replace").strip()


class OcrComReserva:
    """Usa o principal até a primeira cota esgotada; depois, só o reserva.

    Qualquer outra falha do principal (503, 400, timeout, resposta vazia/bloqueada) passa ao reserva só naquela página.
    """

    def __init__(self, principal: Ocr, reserva: Ocr | None):
        self._principal, self._reserva = principal, reserva
        self._usar_reserva = False
        self._esgotado = False
        self.ultimo_motor = principal.ultimo_motor

    def _do_principal(self, png: bytes) -> str | None:
        """Texto do principal, ou None se a página deve ir ao reserva."""
        if self._esgotado:
            raise CotaOcrEsgotada("cota do OCR esgotada")
        try:
            texto = self._principal.texto_da_pagina(png)
        except CotaOcrEsgotada:
            if self._reserva is None:
                self._esgotado = True  # não gasta mais chamadas que vão dar 429
                raise
            self._usar_reserva = True
            return None
        except Exception as e:  # noqa: BLE001
            if self._reserva is None:
                raise
            logger.warning("OCR principal falhou (%s); usando o reserva nesta página", e.__class__.__name__)
            return None
        if texto.strip():
            return texto
        if self._reserva is None:
            raise RuntimeError("O OCR devolveu texto vazio.")
        return None

    def texto_da_pagina(self, png: bytes) -> str:
        if not self._usar_reserva:
            texto = self._do_principal(png)
            if texto is not None:
                self.ultimo_motor = self._principal.ultimo_motor
                return texto
        texto = self._reserva.texto_da_pagina(png)
        self.ultimo_motor = self._reserva.ultimo_motor
        return texto


def criar_ocr(settings, cliente_gemini, cliente_claude=None) -> Ocr | None:
    tesseract = TesseractOcr() if TesseractOcr.disponivel() else None
    if settings.ocr == "tesseract":
        return tesseract
    if settings.ocr == "claude":
        from .agente.claude import criar_cliente_claude

        return OcrComReserva(ClaudeOcr(cliente_claude or criar_cliente_claude(settings), settings.claude_ocr_model),
                             tesseract)
    return OcrComReserva(GeminiOcr(cliente_gemini, settings.ocr_model), tesseract)
