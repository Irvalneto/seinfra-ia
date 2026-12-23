from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

Orgao = Literal["União", "Pará", "TCM-PA", "Belém"]
Situacao = Literal["vigente", "revogada", "parcialmente revogada"]
TipoFonte = Literal["repo_leis", "url_html", "url_pdf", "arquivo_local"]

SLUG = r"^[a-z0-9-]+$"


class _BaseNorma(BaseModel):
    id: str = Field(pattern=SLUG)
    titulo: str
    tipo: str
    numero: str
    ano: int
    orgao: Orgao
    ementa: str = ""
    situacao: Situacao
    nota_vigencia: str = ""
    apelidos: list[str] = []
    nomes_blocos: list[str] = []  # nomes das numerações que reiniciam (ex.: ["ADCT"])
    alteradora: bool = False  # norma que altera outra: artigos em itálico são redação citada
    # artigo → nota de vigência (alteração/revogação feita por outra norma), anexada ao texto indexado
    notas_dispositivos: dict[str, str] = {}


class Norma(_BaseNorma):
    fonte_url: str
    baixado_em: date
    sha256: str


class Fonte(BaseModel):
    tipo: TipoFonte
    caminho: str | None = None
    url: str | None = None
    paginas: str | None = None
    colunas: Literal[1, 2, "auto"] = 1  # "auto": detecta páginas em duas colunas (DOE) e lê esquerda → direita
    inicio: str | None = None
    fim: str | None = None


class EntradaManifesto(_BaseNorma):
    fonte: Fonte
    destino: str
