"""OCR de páginas escaneadas com o Gemini."""

from typing import Protocol

PROMPT_OCR = (
    "Transcreva fielmente, em português, todo o texto desta página de documento oficial. "
    "Preserve a numeração de artigos (\"Art.\"), parágrafos, incisos e alíneas, cada um em sua própria linha. "
    "Tabelas devem ser transcritas em Markdown. Não acrescente comentários, resumos nem texto que não esteja na imagem."
)


class Ocr(Protocol):
    def texto_da_pagina(self, png: bytes) -> str: ...


class GeminiOcr:
    def __init__(self, client, modelo: str):
        self._client = client
        self._modelo = modelo

    def texto_da_pagina(self, png: bytes) -> str:
        from google.genai import types

        resp = self._client.models.generate_content(
            model=self._modelo,
            contents=[types.Part.from_bytes(data=png, mime_type="image/png"), PROMPT_OCR],
        )
        return (resp.text or "").strip()
