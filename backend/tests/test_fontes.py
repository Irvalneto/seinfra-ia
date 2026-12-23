import httpx

from seinfra.corpus.fontes import obter
from seinfra.corpus.modelos import EntradaManifesto, Fonte


def _entrada(fonte: Fonte, id_="in-22-2021-tcmpa") -> EntradaManifesto:
    return EntradaManifesto(id=id_, titulo="IN 22/2021", tipo="Instrução Normativa", numero="22", ano=2021,
                            orgao="TCM-PA", situacao="vigente", fonte=fonte, destino="tcm-pa/x.md")


def test_obter_grava_original_e_sha256(tmp_path):
    chamadas = []

    def responder(req):
        chamadas.append(req)
        return httpx.Response(200, content=b"%PDF-1.4 teste")

    http = httpx.Client(transport=httpx.MockTransport(responder))
    ob = obter(_entrada(Fonte(tipo="url_pdf", url="https://www.tcmpa.tc.br/x.pdf")), tmp_path, None, http)
    assert (tmp_path / "_originais" / "in-22-2021-tcmpa.pdf").read_bytes() == b"%PDF-1.4 teste"
    assert len(ob.sha256) == 64 and ob.extensao == "pdf" and ob.fonte_url == "https://www.tcmpa.tc.br/x.pdf"
    assert chamadas[0].headers["user-agent"] == "seinfra-ia/0.1"


def test_obter_repete_em_erro_temporario(tmp_path):
    respostas = iter([httpx.Response(503), httpx.Response(200, content=b"<html>ok</html>")])
    http = httpx.Client(transport=httpx.MockTransport(lambda req: next(respostas)))
    ob = obter(_entrada(Fonte(tipo="url_html", url="https://x/l.htm")), tmp_path, None, http, espera_s=0)
    assert ob.conteudo == b"<html>ok</html>" and ob.extensao == "htm"


def test_obter_repo_leis_e_arquivo_local(tmp_path):
    repo = tmp_path / "leis"; (repo / "federal").mkdir(parents=True); (repo / "federal" / "l.md").write_text("x")
    ob = obter(_entrada(Fonte(tipo="repo_leis", caminho="federal/l.md")), tmp_path, repo, None)
    assert ob.extensao == "md" and ob.fonte_url == "https://github.com/ctresb/leis/blob/main/federal/l.md"
    (tmp_path / "_entrada").mkdir(); (tmp_path / "_entrada" / "lei.pdf").write_bytes(b"%PDF")
    ob2 = obter(_entrada(Fonte(tipo="arquivo_local", caminho="lei.pdf"), "lei-8496-2006"), tmp_path, None, None)
    assert ob2.extensao == "pdf" and ob2.fonte_url == "arquivo fornecido pelo usuário: lei.pdf"


def test_obter_recusa_pdf_que_nao_e_pdf(tmp_path):
    import pytest

    http = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(200, content=b"<html>404</html>")))
    with pytest.raises(ValueError, match="não é um PDF"):
        obter(_entrada(Fonte(tipo="url_pdf", url="https://x/a.pdf")), tmp_path, None, http)


def test_arquivo_local_com_url_de_origem_registra_a_url(tmp_path):
    (tmp_path / "_entrada").mkdir()
    (tmp_path / "_entrada" / "l14133.htm").write_bytes(b"<html>Art. 1</html>")
    f = Fonte(tipo="arquivo_local", caminho="l14133.htm", url="https://www.planalto.gov.br/l14133.htm")
    ob = obter(_entrada(f, "lei-14133-2021"), tmp_path, None, None)
    assert ob.extensao == "htm" and ob.fonte_url == "https://www.planalto.gov.br/l14133.htm"
