from seinfra.corpus.chunker import dividir
from seinfra.corpus.converter import Convertido
from seinfra.corpus.relatorio import gerar_relatorio, relatorio_md


def test_lacunas_detectadas():
    ds = dividir("x", "Art. 1º a\nArt. 2º b\nArt. 4º d\nArt. 4º-A e\n")
    r = gerar_relatorio("x", Convertido("...", [], None), ds)
    assert r.n_artigos == 4 and r.ultimo_artigo == 4 and r.lacunas == [3]


def test_alerta_sem_artigos_e_paginas_sem_texto():
    r = gerar_relatorio("x", Convertido("texto qualquer", [2, 3], None), dividir("x", "texto qualquer"))
    assert "Nenhum artigo detectado" in r.alertas and any("2, 3" in a for a in r.alertas)


def test_lacunas_ignoram_blocos_e_alertam_bloco_sem_nome():
    ds = dividir("x", "Art. 1º a\nArt. 2º b\nArt. 1º c\nArt. 5º d\n")
    r = gerar_relatorio("x", Convertido("...", [], None), ds)
    assert r.lacunas == [] and r.ultimo_artigo == 2
    assert any("Numeração reiniciada" in a for a in r.alertas)


def test_relatorio_md_em_portugues():
    ds = dividir("x", "Art. 1º a\nArt. 3º c\n")
    md = relatorio_md(gerar_relatorio("x", Convertido("...", [4], None), ds))
    assert "# Relatório de conversão — x" in md and "Lacunas: 2" in md and "Páginas sem texto: 4" in md


def test_norma_so_com_anexo_nao_gera_alerta_de_vazia():
    ds = dividir("res-43-2017-tcmpa", "ANEXO III\nDocumentos mínimos do Mural.")
    assert "Nenhum artigo detectado" not in gerar_relatorio("x", Convertido("...", [], None), ds).alertas


def test_alerta_numeracao_fora_de_ordem_e_duplicada():  # revisão final C2
    ds = dividir("x", "Art. 1º a\nArt. 2º b\nArt. 7º g\nArt. 3º c\nArt. 3º c de novo\n")
    alertas = gerar_relatorio("x", Convertido("...", [], None), ds).alertas
    assert any("fora de ordem" in a and "7" in a for a in alertas)
    assert any("duplicad" in a and "3" in a for a in alertas)


def test_sem_alerta_de_ordem_em_norma_alteradora():
    ds = dividir("x", "Art. 1º a\nArt. 5º b\nArt. 2º c\n", alteradora=True)
    assert not any("fora de ordem" in a for a in gerar_relatorio("x", Convertido("...", [], None), ds, alteradora=True).alertas)


def test_alerta_ultimo_artigo_desproporcional():  # revisão final I2
    corpo = "\n".join(f"Art. {i}º Texto curto do artigo {i}." for i in range(1, 11))
    corpo += "\nArt. 11. Vigência.\n" + "\n\n".join("PAUTA DE JULGAMENTO fulano CPF 000" * 5 for _ in range(200))
    alertas = gerar_relatorio("x", Convertido("...", [], None), dividir("x", corpo)).alertas
    assert any("Art. 11" in a and "marcador de fim" in a for a in alertas)
