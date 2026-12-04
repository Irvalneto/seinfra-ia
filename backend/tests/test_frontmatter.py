from datetime import date

import pytest
from pydantic import ValidationError

from seinfra.corpus.frontmatter import escrever_norma_md, ler_norma_md
from seinfra.corpus.modelos import Norma


def _norma(**kw):
    base = dict(
        id="lei-14133-2021", titulo="Lei nº 14.133, de 1º de abril de 2021", tipo="Lei", numero="14133",
        ano=2021, orgao="União", ementa="Lei de Licitações e Contratos Administrativos.",
        situacao="vigente", fonte_url="https://www.planalto.gov.br/x", baixado_em=date(2026, 11, 28),
        sha256="ab" * 32, apelidos=["Nova Lei de Licitações"],
    )
    base.update(kw)
    return Norma(**base)


def test_ida_e_volta_frontmatter(tmp_path):
    n = _norma()
    p = tmp_path / "n.md"
    escrever_norma_md(p, n, "# T\n\n**Art. 1º** Texto.")
    n2, corpo = ler_norma_md(p)
    assert n2 == n and corpo.strip() == "# T\n\n**Art. 1º** Texto."


def test_frontmatter_rejeita_orgao_invalido():
    with pytest.raises(ValidationError):
        _norma(orgao="TCE-PA")


def test_frontmatter_rejeita_id_fora_do_padrao():
    with pytest.raises(ValidationError):
        _norma(id="Lei 14133")
