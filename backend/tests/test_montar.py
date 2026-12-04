from datetime import date
from pathlib import Path

from seinfra.corpus.frontmatter import ler_norma_md
from seinfra.corpus.modelos import EntradaManifesto, Fonte
from seinfra.corpus.montar import montar_norma

FIX = Path(__file__).parent / "fixtures"


def test_montar_norma_grava_md_e_relatorio(tmp_path):
    repo = tmp_path / "leis"; (repo / "federal").mkdir(parents=True)
    (repo / "federal" / "l6496.md").write_bytes((FIX / "repo_leis_exemplo.md").read_bytes())
    e = EntradaManifesto(id="lei-6496-1977", titulo="Lei nº 6.496, de 7 de dezembro de 1977", tipo="Lei",
                         numero="6496", ano=1977, orgao="União", situacao="vigente", apelidos=["Lei da ART"],
                         fonte=Fonte(tipo="repo_leis", caminho="federal/l6496.md"), destino="uniao/lei-6496-1977.md")
    corpus = tmp_path / "corpus"
    r = montar_norma(e, corpus, repo, None, None, hoje=date(2026, 11, 28))
    assert r.n_artigos == 2 and r.alertas == []
    n, corpo = ler_norma_md(corpus / "uniao" / "lei-6496-1977.md")
    assert n.ementa == "Institui a Anotação de Responsabilidade Técnica."  # ementa vazia no manifesto → detectada
    assert n.baixado_em == date(2026, 11, 28) and len(n.sha256) == 64 and n.apelidos == ["Lei da ART"]
    assert n.fonte_url.endswith("federal/l6496.md") and "**Art. 1º**" in corpo
    assert (corpus / "_relatorios" / "lei-6496-1977.md").exists()
    assert (corpus / "_originais" / "lei-6496-1977.md").exists()
