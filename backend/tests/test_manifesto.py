import pytest

from seinfra.corpus.manifesto import carregar_manifesto

ENTRADA = """
- id: {id}
  titulo: Instrução Normativa nº 05/2025/TCMPA
  tipo: Instrução Normativa
  numero: "05"
  ano: 2025
  orgao: TCM-PA
  ementa: Sistema de controle interno municipal.
  situacao: vigente
  destino: {destino}
  fonte:
    tipo: url_pdf
    url: https://tcm.ioepa.com.br/diarios/2025/2025.12.10.DOE.pdf
    paginas: "3-8"
    inicio: "INSTRUÇÃO NORMATIVA Nº 05/2025"
    fim: "RESOLUÇÃO"
"""


def test_manifesto_carrega_fonte_pdf_com_paginas(tmp_path):
    p = tmp_path / "m.yaml"
    p.write_text(ENTRADA.format(id="in-05-2025-tcmpa", destino="tcm-pa/in-05-2025.md"), encoding="utf-8")
    [e] = carregar_manifesto(p)
    assert e.fonte.paginas == "3-8"
    assert e.fonte.inicio == "INSTRUÇÃO NORMATIVA Nº 05/2025" and e.fonte.fim == "RESOLUÇÃO"
    assert e.numero == "05" and e.apelidos == [] and e.nota_vigencia == ""


def test_manifesto_rejeita_id_duplicado(tmp_path):
    p = tmp_path / "m.yaml"
    p.write_text(
        ENTRADA.format(id="in-05-2025-tcmpa", destino="a.md") + ENTRADA.format(id="in-05-2025-tcmpa", destino="b.md"),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="in-05-2025-tcmpa"):
        carregar_manifesto(p)


def test_manifesto_rejeita_destino_duplicado(tmp_path):
    p = tmp_path / "m.yaml"
    p.write_text(ENTRADA.format(id="a", destino="x.md") + ENTRADA.format(id="b", destino="x.md"), encoding="utf-8")
    with pytest.raises(ValueError, match="x.md"):
        carregar_manifesto(p)
