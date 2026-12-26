import shutil
from types import SimpleNamespace as NS

import pymupdf as fitz
import pytest

from seinfra.ocr import CotaOcrEsgotada, GeminiOcr, OcrComReserva, TesseractOcr, criar_ocr
from tests.pdfs import pdf_escaneado


class Motor:
    def __init__(self, nome, falha_na=None):
        self.ultimo_motor, self.falha_na, self.n = nome, falha_na, 0

    def texto_da_pagina(self, png):
        self.n += 1
        if self.falha_na and self.n >= self.falha_na:
            raise CotaOcrEsgotada("acabou")
        return f"{self.ultimo_motor}-{self.n}"


def test_ocr_com_reserva_troca_apos_cota():
    o = OcrComReserva(Motor("gemini", falha_na=2), Motor("tesseract"))
    assert o.texto_da_pagina(b"") == "gemini-1" and o.ultimo_motor == "gemini"
    assert o.texto_da_pagina(b"") == "tesseract-1" and o.ultimo_motor == "tesseract"
    assert o.texto_da_pagina(b"") == "tesseract-2"  # não volta a tentar o principal


def test_ocr_sem_reserva_propaga_cota():
    with pytest.raises(CotaOcrEsgotada):
        OcrComReserva(Motor("gemini", falha_na=1), None).texto_da_pagina(b"")


def test_gemini_ocr_429_vira_cota_esgotada():
    class Erro(Exception):
        code = 429

    cliente = NS(models=NS(generate_content=lambda **kw: (_ for _ in ()).throw(Erro("quota"))))
    with pytest.raises(CotaOcrEsgotada):
        GeminiOcr(cliente, "m").texto_da_pagina(b"png")


def test_criar_ocr_conforme_configuracao(monkeypatch):
    from seinfra.config import Settings

    monkeypatch.setattr(TesseractOcr, "disponivel", staticmethod(lambda: True))
    s = Settings()
    assert isinstance(criar_ocr(s, object()), OcrComReserva)
    s.ocr = "tesseract"
    assert isinstance(criar_ocr(s, object()), TesseractOcr)
    monkeypatch.setattr(TesseractOcr, "disponivel", staticmethod(lambda: False))
    assert criar_ocr(s, object()) is None


@pytest.mark.skipif(not shutil.which("tesseract"), reason="tesseract não instalado")
def test_tesseract_le_pagina_renderizada():
    pagina = fitz.open(stream=pdf_escaneado(["CONTRATO Nº 12/2025 DE EXECUÇÃO DE OBRA"]), filetype="pdf")[0]
    texto = TesseractOcr().texto_da_pagina(pagina.get_pixmap(dpi=200).tobytes("png"))
    assert "CONTRATO" in texto.upper() and "OBRA" in texto.upper()


def test_modelo_de_ocr_padrao_disponivel():
    from seinfra.config import Settings

    assert Settings().ocr_model == "gemini-3.5-flash-lite"


class Quebrado:
    ultimo_motor = "gemini"

    def __init__(self, erro=None, texto=""):
        self.erro, self.texto, self.n = erro, texto, 0

    def texto_da_pagina(self, png):
        self.n += 1
        if self.erro:
            raise self.erro
        return self.texto


def test_erro_qualquer_do_principal_usa_reserva_so_nessa_pagina():  # revisão final #2
    principal = Quebrado(RuntimeError("503 / 400 / timeout"))
    o = OcrComReserva(principal, Motor("tesseract"))
    assert o.texto_da_pagina(b"") == "tesseract-1" and o.ultimo_motor == "tesseract"
    principal.erro = None
    principal.texto = "voltou"
    assert o.texto_da_pagina(b"") == "voltou" and o.ultimo_motor == "gemini"


def test_resposta_vazia_do_principal_vai_ao_reserva():  # revisão final #10
    o = OcrComReserva(Quebrado(texto=""), Motor("tesseract"))
    assert o.texto_da_pagina(b"") == "tesseract-1"


def test_resposta_vazia_sem_reserva_e_falha():
    with pytest.raises(RuntimeError):
        OcrComReserva(Quebrado(texto="  "), None).texto_da_pagina(b"")


def test_sem_reserva_cota_esgotada_nao_chama_mais_o_principal():
    principal = Quebrado(CotaOcrEsgotada("acabou"))
    o = OcrComReserva(principal, None)
    for _ in range(3):
        with pytest.raises(CotaOcrEsgotada):
            o.texto_da_pagina(b"")
    assert principal.n == 1


# --- OCR pelo Claude (Plano 5, Task 5) ---

class ClienteOcrClaude:
    def __init__(self, resposta=None, erro=None):
        self.resposta, self.erro, self.pedidos = resposta, erro, []
        self.messages = self

    def create(self, **kw):
        self.pedidos.append(kw)
        if self.erro:
            raise self.erro
        return self.resposta


def _resposta(texto, motivo="end_turn"):
    return NS(content=[NS(type="thinking", thinking=""), NS(type="text", text=texto)], stop_reason=motivo)


def test_claude_ocr_envia_png_base64_e_prompt():
    import base64

    from seinfra.ocr import PROMPT_OCR, ClaudeOcr
    cli = ClienteOcrClaude(_resposta("  TEXTO DA PÁGINA \n"))
    o = ClaudeOcr(cli, "claude-opus-5-5")
    assert o.texto_da_pagina(b"\x89PNGdados") == "TEXTO DA PÁGINA" and o.ultimo_motor == "claude"
    kw = cli.pedidos[0]
    imagem, prompt = kw["messages"][0]["content"]
    assert imagem["source"] == {"type": "base64", "media_type": "image/png", "data": base64.b64encode(b"\x89PNGdados").decode()}
    assert prompt == {"type": "text", "text": PROMPT_OCR} and kw["model"] == "claude-opus-5-5"
    assert kw["output_config"] == {"effort": "low"} and "temperature" not in kw


def test_claude_ocr_cota_vira_cota_esgotada():
    import anthropic
    import httpx

    from seinfra.ocr import ClaudeOcr
    resp = httpx.Response(429, request=httpx.Request("POST", "https://api.anthropic.com/v1/messages"))
    cli = ClienteOcrClaude(erro=anthropic.RateLimitError("limite", response=resp, body=None))
    with pytest.raises(CotaOcrEsgotada):
        ClaudeOcr(cli, "m").texto_da_pagina(b"png")


def test_claude_ocr_recusa_levanta_e_reserva_le_a_pagina():
    from seinfra.ocr import ClaudeOcr
    o = OcrComReserva(ClaudeOcr(ClienteOcrClaude(_resposta("", motivo="refusal")), "m"), Motor("tesseract"))
    assert o.texto_da_pagina(b"") == "tesseract-1" and o.ultimo_motor == "tesseract"


def test_criar_ocr_claude_tem_tesseract_de_reserva(monkeypatch):
    from seinfra.config import Settings
    from seinfra.ocr import ClaudeOcr
    monkeypatch.setattr(TesseractOcr, "disponivel", staticmethod(lambda: True))
    s = Settings()
    s.ocr = "claude"
    o = criar_ocr(s, object(), cliente_claude=object())
    assert isinstance(o, OcrComReserva) and isinstance(o._principal, ClaudeOcr) and isinstance(o._reserva, TesseractOcr)


def test_claude_ocr_cortado_por_tamanho_vai_a_reserva():  # revisão final M4 (promovida)
    from seinfra.ocr import ClaudeOcr
    o = OcrComReserva(ClaudeOcr(ClienteOcrClaude(_resposta("metade", motivo="max_tokens")), "m"), Motor("tesseract"))
    assert o.texto_da_pagina(b"") == "tesseract-1"


# --- OmniRoute (Plano 8) ---

class _FimOmni:
    def __init__(self, texto, motivo="stop"):
        self.choices = [NS(message=NS(content=texto), finish_reason=motivo)]


class ClienteOmni:
    """Cliente openai falso: respostas/erros em sequência; guarda os pedidos."""

    def __init__(self, *respostas):
        self._respostas = list(respostas)
        self.chamadas = []
        self.chat = NS(completions=NS(create=self._create))

    def _create(self, **kw):
        self.chamadas.append(kw)
        r = self._respostas.pop(0) if len(self._respostas) > 1 else self._respostas[0]
        if isinstance(r, Exception):
            raise r
        return r


def _erro_http(status):
    import httpx
    import openai
    req = httpx.Request("POST", "https://omni.exemplo/v1/chat/completions")
    return openai.APIStatusError("x", response=httpx.Response(status, request=req), body=None)


def test_omniroute_ocr_manda_imagem_e_instrucao():
    from seinfra.ocr import PROMPT_OCR, OmniRouteOcr
    cliente = ClienteOmni(_FimOmni("  TEXTO \n"))
    o = OmniRouteOcr(cliente, "visao")
    assert o.texto_da_pagina(b"\x89PNG") == "TEXTO" and o.ultimo_motor == "omniroute"
    kw = cliente.chamadas[0]
    assert kw["model"] == "visao" and kw["max_tokens"] == 8000 and not kw.get("stream")
    conteudo = kw["messages"][0]["content"]
    assert conteudo[0]["image_url"]["url"].startswith("data:image/png;base64,")
    assert conteudo[1]["text"] == PROMPT_OCR


@pytest.mark.parametrize("status", [429, 402])
def test_cota_ou_credito_passa_o_resto_ao_tesseract(status):
    from seinfra.ocr import OmniRouteOcr
    cliente = ClienteOmni(_erro_http(status))
    tess = Motor("tesseract")
    o = OcrComReserva(OmniRouteOcr(cliente, "m"), tess)
    assert o.texto_da_pagina(b"") == "tesseract-1" and o.texto_da_pagina(b"") == "tesseract-2"
    assert len(cliente.chamadas) == 1 and o.ultimo_motor == "tesseract"


def test_cota_do_omniroute_tem_mensagem_fixa():
    from seinfra.ocr import OmniRouteOcr
    with pytest.raises(CotaOcrEsgotada, match="limite de uso do OmniRoute atingido"):
        OmniRouteOcr(ClienteOmni(_erro_http(429)), "m").texto_da_pagina(b"")


def test_403_so_esta_pagina_vai_ao_tesseract():
    from seinfra.ocr import OmniRouteOcr
    cliente = ClienteOmni(_erro_http(403), _FimOmni("lida pelo omni"))
    o = OcrComReserva(OmniRouteOcr(cliente, "m"), Motor("tesseract"))
    assert o.texto_da_pagina(b"") == "tesseract-1" and o.ultimo_motor == "tesseract"
    assert o.texto_da_pagina(b"") == "lida pelo omni" and o.ultimo_motor == "omniroute"
    assert len(cliente.chamadas) == 2


@pytest.mark.parametrize("motivo", ["length", "content_filter"])
def test_leitura_cortada_vai_ao_tesseract(motivo):
    from seinfra.ocr import OmniRouteOcr
    o = OcrComReserva(OmniRouteOcr(ClienteOmni(_FimOmni("metade", motivo)), "m"), Motor("tesseract"))
    assert o.texto_da_pagina(b"") == "tesseract-1" and o.ultimo_motor == "tesseract"


def test_resposta_so_com_think_vai_ao_tesseract():  # Review Focus 5
    from seinfra.ocr import OmniRouteOcr
    o = OcrComReserva(OmniRouteOcr(ClienteOmni(_FimOmni("<think>pensando\nmais</think>\n")), "m"), Motor("tesseract"))
    texto = o.texto_da_pagina(b"")
    assert texto == "tesseract-1" and o.ultimo_motor == "tesseract"


def test_resposta_nula_vai_ao_tesseract():
    from seinfra.ocr import OmniRouteOcr
    o = OcrComReserva(OmniRouteOcr(ClienteOmni(_FimOmni(None)), "m"), Motor("tesseract"))
    assert o.texto_da_pagina(b"") == "tesseract-1"


def test_think_no_comeco_e_removido():
    from seinfra.ocr import OmniRouteOcr
    o = OmniRouteOcr(ClienteOmni(_FimOmni("<think>raciocínio</think>\n\nArt. 1º Texto.")), "m")
    assert o.texto_da_pagina(b"") == "Art. 1º Texto."


def test_criar_ocr_omniroute(monkeypatch):
    from seinfra.config import Settings
    from seinfra.ocr import OmniRouteOcr
    monkeypatch.setattr(TesseractOcr, "disponivel", staticmethod(lambda: True))
    s = Settings()
    s.ocr = "omniroute"
    s.omniroute_ocr_model = "visao"
    o = criar_ocr(s, object(), cliente_omniroute=object())
    assert isinstance(o, OcrComReserva) and isinstance(o._principal, OmniRouteOcr) and isinstance(o._reserva, TesseractOcr)
