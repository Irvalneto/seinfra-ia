import json

import pytest

from seinfra.agente.llm import ErroModelo, FimModelo, ModeloFalso, TextoParcial
from seinfra.processos.sumario import gerar_sumario

PAGINAS = [(i, f"texto da página {i}") for i in range(1, 11)]


def _modelo(resposta):
    return ModeloFalso([[TextoParcial(resposta), FimModelo()]])


def test_sumario_valido_e_descarta_itens_fora_do_documento():
    itens = [{"peca": "edital", "paginas": "1-4", "observacao": "concorrência"},
             {"peca": "contrato", "paginas": "5", "observacao": ""},
             {"peca": "medição", "paginas": "9-40", "observacao": "fora"},
             {"peca": "", "paginas": "6-7"}]
    m = _modelo("```json\n" + json.dumps(itens, ensure_ascii=False) + "\n```")
    s = gerar_sumario(m, "modelo-x", PAGINAS)
    assert s == [{"peca": "edital", "paginas": "1-4", "observacao": "concorrência"},
                 {"peca": "contrato", "paginas": "5", "observacao": ""}]
    indice = m.chamadas[0]["turnos"][0].texto
    assert "pág. 1:" in indice and "pág. 10:" in indice and m.chamadas[0]["modelo"] == "modelo-x"
    assert m.chamadas[0]["ferramentas"] == []


def test_resposta_que_nao_e_json_vira_lista_vazia():
    assert gerar_sumario(_modelo("Não consegui identificar."), "m", PAGINAS) == []


def test_indice_respeita_limite_de_tamanho():
    m = _modelo("[]")
    gerar_sumario(m, "m", [(i, "x" * 2000) for i in range(1, 3001)])
    assert len(m.chamadas[0]["turnos"][0].texto) <= 400_000 + 2000


def test_erro_do_modelo_propaga():
    with pytest.raises(ErroModelo):
        gerar_sumario(ModeloFalso([[ErroModelo("falhou", True)]]), "m", PAGINAS)


def test_sumario_usa_esforco_analise():
    m = _modelo("[]")
    gerar_sumario(m, "m", PAGINAS)
    assert m.chamadas[0]["esforco"] == "analise"


def test_uso_recebe_o_modelo_servido_ou_o_configurado():
    uso = {}
    m = ModeloFalso([[TextoParcial("[]"), FimModelo(modelo="servido/1")]])
    gerar_sumario(m, "configurado", PAGINAS, uso)
    assert uso["modelo"] == "servido/1"
    uso = {}
    gerar_sumario(_modelo("[]"), "configurado", PAGINAS, uso)
    assert uso["modelo"] == "configurado"
