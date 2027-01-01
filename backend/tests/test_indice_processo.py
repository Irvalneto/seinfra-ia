import pytest

from seinfra.busca.embeddings import CotaDiariaEsgotada, FakeEmbedder
from seinfra.processos.extracao import Pagina
from seinfra.processos.indice import buscar_no_processo, gravar_paginas, ler_paginas
from tests.conftest import criar_documento

TEXTOS = ["Edital de concorrência para pavimentação.", "Proposta da empresa vencedora com planilha.",
          "Contrato nº 12/2025 assinado pelas partes.", "Termo aditivo de prazo ao contrato, acréscimo de 90 dias.",
          "Medição nº 3 dos serviços executados."]


@pytest.fixture
def doc(db):
    _, did, _ = criar_documento(db, paginas_total=5)
    assert gravar_paginas(db, did, [Pagina(i + 1, t, "texto") for i, t in enumerate(TEXTOS)], FakeEmbedder()) is True
    return did


def test_busca_encontra_pagina_por_texto(db, doc):
    r = buscar_no_processo(db, FakeEmbedder(), doc, "termo aditivo de prazo")
    assert r[0].numero == 4 and r[0].documento_id == doc and "aditivo" in r[0].texto


def test_busca_sem_acento_e_plural(db, doc):
    assert buscar_no_processo(db, FakeEmbedder(), doc, "medicoes")[0].numero == 5


@pytest.mark.parametrize("consulta", ["o que diz a fls. 3?", "veja a página 3", "pág. 3", "folha 3"])
def test_referencia_a_folha_vem_primeiro(db, doc, consulta):
    assert buscar_no_processo(db, FakeEmbedder(), doc, consulta)[0].numero == 3


def test_sem_embedding_busca_so_texto(db):
    class SemCota(FakeEmbedder):
        def embed_documentos(self, textos):
            raise CotaDiariaEsgotada("acabou")

        def embed_consulta(self, texto):
            raise CotaDiariaEsgotada("acabou")

    _, did, _ = criar_documento(db, paginas_total=5)
    assert gravar_paginas(db, did, [Pagina(i + 1, t, "texto") for i, t in enumerate(TEXTOS)], SemCota()) is False
    assert db.execute("select count(*) n from paginas_documento where embedding is null").fetchone()["n"] == 5
    assert buscar_no_processo(db, SemCota(), did, "contrato assinado")[0].numero == 3


def test_ler_paginas_e_limite_de_10(db, doc):
    assert [t.numero for t in ler_paginas(db, doc, 2, 4)] == [2, 3, 4]
    with pytest.raises(ValueError, match="10 páginas"):
        ler_paginas(db, doc, 1, 11)


def test_pendente_e_vazia_nao_vao_ao_embedder(db):
    enviados = []

    class Espiao(FakeEmbedder):
        def embed_documentos(self, textos):
            enviados.extend(textos)
            return super().embed_documentos(textos)

    _, did, _ = criar_documento(db, paginas_total=3)
    gravar_paginas(db, did, [Pagina(1, "texto real da página", "texto"), Pagina(2, "", "pendente_ocr"), Pagina(3, "", "vazia")], Espiao())
    assert len(enviados) == 1 and enviados[0].startswith("pág. 1\n")


def test_regravar_pagina_substitui(db, doc):
    gravar_paginas(db, doc, [Pagina(4, "Texto novo da página quatro", "ocr_tesseract")], FakeEmbedder())
    [p] = ler_paginas(db, doc, 4, 4)
    assert (p.texto, p.origem) == ("Texto novo da página quatro", "ocr_tesseract")
    assert db.execute("select count(*) n from paginas_documento where documento_id=%s", (doc,)).fetchone()["n"] == 5


def test_gravar_paginas_sem_embedding_se_a_dimensao_mudou(db):
    from seinfra.busca.identidade import ajustar_dimensao

    ajustar_dimensao(db, 1024)
    db.commit()
    _, did, _ = criar_documento(db, paginas_total=5)
    assert gravar_paginas(db, did, [Pagina(i + 1, t, "texto") for i, t in enumerate(TEXTOS)], FakeEmbedder(768)) is False
    assert db.execute("select count(*) n from paginas_documento where embedding is null").fetchone()["n"] == 5
    assert buscar_no_processo(db, FakeEmbedder(768), did, "contrato assinado")[0].numero == 3
