from seinfra.busca.avaliacao import avaliar
from seinfra.busca.embeddings import FakeEmbedder


def test_avaliar_recall(db_mini):
    perguntas = [
        {"pergunta": "art. 125 da Lei 14.133", "esperado": [{"norma": "lei-14133-2021", "artigo": "125"}]},
        {"pergunta": "tema inexistente", "esperado": [{"norma": "nao-existe", "artigo": None}]},
    ]
    rec, falhas = avaliar(db_mini, FakeEmbedder(), perguntas, k=8)
    assert rec == 0.5 and falhas == ["tema inexistente"]


def test_avaliar_esperado_so_norma(db_mini):
    perguntas = [{"pergunta": "medição no GEO-Obras", "esperado": [{"norma": "in-22-2021-tcmpa", "artigo": None}]}]
    assert avaliar(db_mini, FakeEmbedder(), perguntas, k=3) == (1.0, [])
