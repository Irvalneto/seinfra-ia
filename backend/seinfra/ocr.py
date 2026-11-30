"""OCR de páginas escaneadas: Gemini (padrão) e Tesseract local (reserva quando a cota do Gemini acaba)."""

import shutil
import subprocess
from typing import Protocol

PROMPT_OCR = (
    "Transcreva fielmente, em português, todo o texto desta página de documento oficial. "
    "Preserve a numeração de artigos (\"Art.\"), parágrafos, incisos e alíneas, cada um em sua própria linha. "
    "Tabelas devem ser transcritas em Markdown. Não acrescente comentários, resumos nem texto que não esteja na imagem."
)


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
    """Usa o principal até a primeira cota esgotada; depois, só o reserva."""

    def __init__(self, principal: Ocr, reserva: Ocr | None):
        self._principal, self._reserva = principal, reserva
        self._usar_reserva = False
        self.ultimo_motor = principal.ultimo_motor

    def texto_da_pagina(self, png: bytes) -> str:
        if not self._usar_reserva:
            try:
                texto = self._principal.texto_da_pagina(png)
                self.ultimo_motor = self._principal.ultimo_motor
                return texto
            except CotaOcrEsgotada:
                if self._reserva is None:
                    raise
                self._usar_reserva = True
        texto = self._reserva.texto_da_pagina(png)
        self.ultimo_motor = self._reserva.ultimo_motor
        return texto


def criar_ocr(settings, cliente_gemini) -> Ocr | None:
    tesseract = TesseractOcr() if TesseractOcr.disponivel() else None
    if settings.ocr == "tesseract":
        return tesseract
    return OcrComReserva(GeminiOcr(cliente_gemini, settings.ocr_model), tesseract)
