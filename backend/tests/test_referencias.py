import pytest

from seinfra.busca.referencias import Referencia, extrair_referencias, resolver

NORMAS = [
    ("lei-14133-2021", "Lei", "14133", 2021, "União", ["Nova Lei de Licitações"]),
    ("lcp-101-2000", "Lei Complementar", "101", 2000, "União", ["LRF", "Lei de Responsabilidade Fiscal"]),
    ("in-22-2021-tcmpa", "Instrução Normativa", "22", 2021, "TCM-PA", []),
    ("in-05-2025-tcmpa", "Instrução Normativa", "05", 2025, "TCM-PA", []),
    ("in-05-2003-tcmpa", "Instrução Normativa", "05", 2003, "TCM-PA", []),
    ("cf-1988", "Constituição", "1988", 1988, "União", ["CF", "Constituição Federal"]),
    ("dec-7983-2013", "Decreto", "7983", 2013, "União", []),
]


@pytest.fixture
def db_normas_minimas(db):
    for id_, tipo, numero, ano, orgao, apelidos in NORMAS:
        db.execute(
            """insert into normas (id, titulo, tipo, numero, ano, orgao, ementa, situacao, fonte_url, sha256, apelidos)
               values (%s, %s, %s, %s, %s, %s, '', 'vigente', 'u', 'h', %s)""",
            (id_, id_, tipo, numero, ano, orgao, apelidos),
        )
    db.commit()
    return db


@pytest.mark.parametrize("texto,norma,artigo", [
    ("art. 125 da lei 14133", "lei-14133-2021", "125"),
    ("Lei nº 14.133/21, art. 125", "lei-14133-2021", "125"),
    ("o que diz a IN 22/2021?", "in-22-2021-tcmpa", None),
    ("LRF art. 42", "lcp-101-2000", "42"),
    ("IN nº 05/2025/TCMPA, artigo 3º", "in-05-2025-tcmpa", "3"),
    ("Nova Lei de Licitações, art. 6º-A", "lei-14133-2021", "6-A"),
    ("art. 74 da Constituição Federal", "cf-1988", "74"),
    ("art. 10 do ADCT", "cf-1988", "ADCT-10"),
    ("Decreto nº 7.983, de 8 de abril de 2013", "dec-7983-2013", None),
    ("Lei de Responsabilidade Fiscal", "lcp-101-2000", None),
])
def test_referencias_resolvem(db_normas_minimas, texto, norma, artigo):
    refs = extrair_referencias(texto)
    assert resolver(db_normas_minimas, refs[0]) == norma and refs[0].artigo == artigo


def test_sem_referencia():
    assert extrair_referencias("como fazer um aditivo de prazo?") == []


def test_varios_artigos_da_mesma_norma():
    refs = extrair_referencias("arts. 124 e 125 da Lei 14.133")
    assert [(r.numero, r.artigo) for r in refs] == [("14133", "124"), ("14133", "125")]


def test_artigo_sem_norma():
    assert extrair_referencias("o que diz o art. 5º?") == [Referencia(None, None, None, "5", None)]


def test_ambiguo_sem_ano_nao_resolve(db_normas_minimas):
    [ref] = extrair_referencias("IN 05")
    assert resolver(db_normas_minimas, ref) is None


@pytest.mark.parametrize("texto,esperado", [  # revisão final C4
    ("art. 75 da Lei 14.133 e art. 42 da LRF", [("lei-14133-2021", "75"), ("lcp-101-2000", "42")]),
    ("art. 42 da LRF e art. 75 da Lei 14.133", [("lcp-101-2000", "42"), ("lei-14133-2021", "75")]),
    ("art. 3 da IN 22/2021 e art. 5 da IN 05/2025", [("in-22-2021-tcmpa", "3"), ("in-05-2025-tcmpa", "5")]),
    ("cf. art. 75 da Lei 14.133", [("lei-14133-2021", "75")]),
    ("Lei nº 14.133/21, art. 125, e LRF, art. 42", [("lei-14133-2021", "125"), ("lcp-101-2000", "42")]),
])
def test_referencias_compostas_ligam_artigo_a_norma_certa(db_normas_minimas, texto, esperado):
    refs = extrair_referencias(texto)
    assert [(resolver(db_normas_minimas, r), r.artigo) for r in refs] == esperado


def test_cf_maiusculo_no_fim_da_frase_continua_valendo(db_normas_minimas):
    [ref] = extrair_referencias("art. 37 da CF.")
    assert resolver(db_normas_minimas, ref) == "cf-1988" and ref.artigo == "37"


@pytest.mark.parametrize("texto", [
    "A IN 22/2021 trata do GEO-Obras; o art. 125, § 1º, da Lei 14.133 fixa o limite.",
    "Veja a IN 22/2021 e o art. 125, inciso II, da Lei 14.133.",
    "Veja a IN 22/2021 e o art. 125, caput, da Lei 14.133.",
    "Veja a IN 22/2021 e o art. 125, parágrafo único, da Lei 14.133.",
])
def test_paragrafo_ou_inciso_entre_artigo_e_norma_liga_a_norma_seguinte(db_normas_minimas, texto):
    refs = [r for r in extrair_referencias(texto) if r.artigo]
    assert [(resolver(db_normas_minimas, r), r.artigo) for r in refs] == [("lei-14133-2021", "125")]


@pytest.mark.parametrize("texto,norma,artigo", [  # revisão final C1: nomes qualificados
    ("art. 999 da Lei Federal nº 14.133/2021", "lei-14133-2021", "999"),
    ("art. 42 da Lei Complementar Federal nº 101/2000", "lcp-101-2000", "42"),
    ("art. 3º da Instrução Normativa TCM-PA nº 22/2021", "in-22-2021-tcmpa", "3"),
    ("art. 3º da IN TCMPA nº 22/2021", "in-22-2021-tcmpa", "3"),
])
def test_norma_com_qualificador_e_reconhecida(db_normas_minimas, texto, norma, artigo):
    [ref] = [r for r in extrair_referencias(texto) if r.artigo]
    assert (resolver(db_normas_minimas, ref), ref.artigo) == (norma, artigo)


@pytest.mark.parametrize("texto", [  # revisão final C1: subdivisões variadas antes de "da Lei"
    "A IN 22/2021 trata do GEO-Obras; o art. 125, I, da Lei 14.133 fixa o limite.",
    "A IN 22/2021 trata do GEO-Obras; o art. 125, §§ 1º e 2º, da Lei 14.133 fixa o limite.",
    "A IN 22/2021 trata do GEO-Obras; o art. 125, inciso II, alínea “a”, da Lei 14.133.",
    "A IN 22/2021 trata do GEO-Obras; o art. 125, caput e § 1º, da Lei 14.133.",
    "A IN 22/2021 trata do GEO-Obras; o art. 125 da Lei Federal nº 14.133/2021.",
])
def test_artigo_liga_a_norma_seguinte_com_subdivisoes_variadas(db_normas_minimas, texto):
    refs = [r for r in extrair_referencias(texto) if r.artigo]
    assert [(resolver(db_normas_minimas, r), r.artigo) for r in refs] == [("lei-14133-2021", "125")]


def test_cc_liga_os_dois_artigos_a_norma_seguinte(db_normas_minimas):
    refs = [r for r in extrair_referencias("Veja a IN 22/2021. O art. 125 c/c art. 124 da Lei 14.133.") if r.artigo]
    assert sorted((resolver(db_normas_minimas, r), r.artigo) for r in refs) == [("lei-14133-2021", "124"), ("lei-14133-2021", "125")]


def test_forma_norma_virgula_artigo_continua_ligando_para_tras(db_normas_minimas):
    refs = [r for r in extrair_referencias("Lei nº 14.133/21, art. 125, e LRF, art. 42.") if r.artigo]
    assert [(resolver(db_normas_minimas, r), r.artigo) for r in refs] == [("lei-14133-2021", "125"), ("lcp-101-2000", "42")]
