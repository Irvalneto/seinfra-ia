from pathlib import Path

import pytest

from seinfra.corpus.chunker import dividir, normalizar_artigo
from seinfra.corpus.frontmatter import separar_frontmatter

MD = """# Lei X
O PRESIDENTE DA REPÚBLICA faço saber...
#### TÍTULO I — DISPOSIÇÕES PRELIMINARES
#### CAPÍTULO I
DO ÂMBITO DE APLICAÇÃO
**Art. 1º** Esta Lei estabelece normas, nos termos do art. 5º desta Lei.
Parágrafo único. Bla.
Art 2° Segundo.
**Art. 6º-A** Inserido.
Art. 10. Décimo.
CAPÍTULO II
Art. 11 Onze.
ANEXO III
Documentos mínimos...
"""


def test_artigos_variantes_e_mencao_no_meio():
    ds = dividir("x", MD)
    assert [d.rotulo for d in ds] == ["Preâmbulo", "Art. 1", "Art. 2", "Art. 6-A", "Art. 10", "Art. 11", "Anexo III"]
    assert "nos termos do art. 5º" in ds[1].texto and "Parágrafo único" in ds[1].texto
    assert [d.artigo for d in ds] == [None, "1", "2", "6-A", "10", "11", None]
    assert [d.ordem for d in ds] == list(range(7))


def test_texto_comeca_com_rotulo_original():
    ds = dividir("x", MD)
    assert ds[1].texto.startswith("**Art. 1º**") and ds[2].texto.startswith("Art 2°")


def test_hierarquia():
    ds = dividir("x", MD)
    assert ds[1].hierarquia == ["TÍTULO I — DISPOSIÇÕES PRELIMINARES", "CAPÍTULO I — DO ÂMBITO DE APLICAÇÃO"]
    assert ds[5].hierarquia == ["TÍTULO I — DISPOSIÇÕES PRELIMINARES", "CAPÍTULO II"]


def test_artigo_longo_em_partes():
    md = "Art. 6º Definições:\n\n" + "\n\n".join(f"{i} - termo {'x' * 300}" for i in range(60))
    ds = dividir("x", md, max_chars=6000)
    assert len(ds) > 1 and {d.artigo for d in ds} == {"6"}
    assert [d.parte for d in ds] == list(range(1, len(ds) + 1))
    assert all(len(d.texto) <= 6000 for d in ds)


@pytest.mark.parametrize("s,esp", [("1º", "1"), ("1o", "1"), ("2°", "2"), ("6º-A", "6-A"), ("10.", "10"), ("6 - A", "6-A")])
def test_normalizar_artigo(s, esp):
    assert normalizar_artigo(s) == esp


def test_lei_4320_real_tem_artigos_1_a_115():
    _, corpo = separar_frontmatter((Path(__file__).parent / "fixtures" / "lei-4320.md").read_text(encoding="utf-8"))
    arts = {d.artigo for d in dividir("lei-4320-1964", corpo)}
    faltando = [n for n in range(1, 116) if str(n) not in arts]
    assert faltando == []


def test_adct_por_marcador_nao_duplica_artigos():
    md = "Art. 1º Um.\nArt. 2º Dois.\n# ATO DAS DISPOSIÇÕES CONSTITUCIONAIS TRANSITÓRIAS\nArt. 1º Transitório.\nArt. 2º Outro.\n"
    ds = dividir("cf", md)
    assert [d.artigo for d in ds] == ["1", "2", "ADCT-1", "ADCT-2"]
    assert ds[2].rotulo == "Art. 1 — ADCT" and ds[2].hierarquia == ["ATO DAS DISPOSIÇÕES CONSTITUCIONAIS TRANSITÓRIAS"]


def test_numeracao_reiniciada_sem_marcador_usa_nome_do_bloco():
    md = "Art. 1º Um.\nArt. 2º Dois.\nArt. 1º Reinício.\n"
    assert [d.artigo for d in dividir("x", md, nomes_blocos=["ADCT"])] == ["1", "2", "ADCT-1"]
    assert [d.rotulo for d in dividir("x", md)] == ["Art. 1", "Art. 2", "Art. 1 — Bloco 2"]


def test_artigo_iniciado_por_aspas():
    ds = dividir("x", "Art. 20 Vinte.\n“Art. 21. Redação nova.\n")
    assert [d.artigo for d in ds] == ["20", "21"]


def test_artigo_citado_entre_aspas_nao_reinicia_numeracao():
    md = "Art. 1º Um.\nArt. 2º Dois.\n“Art. 1º Redação dada pela LC 156.”\nArt. 3º Três.\n"
    assert [d.artigo for d in dividir("x", md)] == ["1", "2", "1", "3"]


def test_artigo_citado_em_italico_fica_dentro_do_artigo_que_altera():
    md = ("**Art. 1º.** O inciso I do art. 1º do RITCMPA passa a vigorar com a seguinte redação:\n"
          "# **_Art. 1º._** _(...)._\n**_I –_** _nova redação._\n"
          "**Art. 2º.** Fica acrescido o art. 70:\n### **_Art. 70._** _Texto citado._\n"
          "**Art. 3º.** Esta Resolução entra em vigor.\n")
    ds = dividir("ato-25-2021-tcmpa", md, alteradora=True)
    assert [d.artigo for d in ds] == ["1", "2", "3"]
    assert "nova redação" in ds[0].texto and "Texto citado" in ds[1].texto


def test_artigo_em_italico_inicia_dispositivo_em_texto_consolidado():
    md = "**Art. 71.** A Câmara.\n**_Art. 72._** _As sessões (redação dada pelo Ato 24)._\n**Art. 73.** Procurador."
    assert [d.artigo for d in dividir("ato-23-2020-tcmpa", md)] == ["71", "72", "73"]


def test_artigo_em_bloco_de_citacao_fica_no_artigo_que_o_insere():
    md = ("Art. 178. O Título XI da Parte Especial do Código Penal passa a vigorar acrescido do Capítulo II-B:\n"
          "> > Art. 337-E. Admitir, possibilitar ou dar causa à contratação direta fora das hipóteses legais.\n"
          "Art. 179. Os incisos II e III do caput do art. 2º da Lei nº 8.987 passam a vigorar.\n")
    ds = dividir("lei-14133-2021", md)
    assert [d.artigo for d in ds] == ["178", "179"] and "Art. 337-E" in ds[0].texto


def test_anexo_sublinhado_em_titulo_e_reconhecido():  # revisão final I1
    ds = dividir("x", "Art. 1º a\n# **<u>ANEXO I</u>**\nDocs\n## <u>**ANEXO ÚNICO**</u>\nMais")
    assert [d.rotulo for d in ds] == ["Art. 1", "Anexo I", "Anexo"]


def test_palavra_titulo_no_corpo_do_texto_nao_vira_hierarquia():  # revisão final I6
    md = ("Art. 1º Os servidores contarão o tempo de serviço\ntítulo quando se submeterem a concurso.\n"
          "Capítulo II\nArt. 2º Outro.\nSEÇÃO ÚNICA\nArt. 3º Fim.")
    ds = dividir("x", md)
    assert "título quando se submeterem" in ds[0].texto and ds[0].hierarquia == []
    assert ds[1].hierarquia == ["Capítulo II"] and ds[2].hierarquia == ["Capítulo II", "SEÇÃO ÚNICA"]
