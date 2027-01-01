import pytest

from seinfra.agente.claude import ClaudeLLM
from seinfra.agente.llm import GeminiLLM
from seinfra.agente.openai_compat import OpenAICompativelLLM
from seinfra.agente.provedores import ConfiguracaoInvalida, Provedor, criar_provedores, validar_chaves
from seinfra.config import Settings

VARIAVEIS = ("GEMINI_API_KEY", "ANTHROPIC_API_KEY", "SEINFRA_ANTHROPIC_API_KEY", "SEINFRA_PROVEDOR", "SEINFRA_PROVEDOR_RESERVA", "SEINFRA_OCR",
             "SEINFRA_LLM_TIMEOUT_S", "SEINFRA_GEMINI_TIMEOUT_S", "NVIDIA_API_KEY",
             "SEINFRA_NEMOTRON_BASE_URL", "SEINFRA_NEMOTRON_CHAT_MODEL", "SEINFRA_NEMOTRON_PARECER_MODEL",
             "SEINFRA_EMBEDDINGS", "SEINFRA_OMNIROUTE_BASE_URL", "OMNIROUTE_API_KEY", "SEINFRA_OMNIROUTE_CHAT_MODEL",
             "SEINFRA_OMNIROUTE_PARECER_MODEL", "SEINFRA_OMNIROUTE_OCR_MODEL", "SEINFRA_OMNIROUTE_EMBED_MODEL",
             "SEINFRA_OMNIROUTE_EMBED_PEDIR_DIMENSAO", "SEINFRA_EMBED_PREFIXO_CONSULTA",
             "SEINFRA_EMBED_PREFIXO_DOCUMENTO", "SEINFRA_OMNIROUTE_SEGURAR_TEXTO", "SEINFRA_EMBED_DIM")
CLIENTES = {"cliente_gemini": object(), "cliente_claude": object(), "cliente_nemotron": object(),
            "cliente_omniroute": object()}
OMNIROUTE = {"SEINFRA_PROVEDOR": "omniroute", "SEINFRA_OCR": "omniroute", "SEINFRA_EMBEDDINGS": "omniroute",
             "SEINFRA_OMNIROUTE_BASE_URL": "http://omniroute:20128/v1", "OMNIROUTE_API_KEY": "k",
             "SEINFRA_OMNIROUTE_CHAT_MODEL": "combo-consulta", "SEINFRA_OMNIROUTE_PARECER_MODEL": "combo-parecer",
             "SEINFRA_OMNIROUTE_OCR_MODEL": "combo-ocr", "SEINFRA_OMNIROUTE_EMBED_MODEL": "combo-embed"}


@pytest.fixture
def config(monkeypatch):
    for v in VARIAVEIS:
        monkeypatch.delenv(v, raising=False)

    def montar(**env):
        for k, v in env.items():
            monkeypatch.setenv(k, v)
        return Settings(_env_file=None)
    return montar


def test_padrao_e_gemini_com_reserva_do_mesmo_provedor(config):
    principal, reserva = criar_provedores(config(GEMINI_API_KEY="g"), **CLIENTES)
    assert principal.nome == "gemini" and reserva is None
    assert isinstance(principal.llm, GeminiLLM) and principal.llm._reserva == "gemini-3.5-flash-lite"
    assert principal.modelo_consulta == "gemini-3.8-flash" and principal.rotulo == "Gemini"


def test_com_as_duas_chaves_o_outro_provedor_e_reserva_e_sem_reserva_interna(config):
    principal, reserva = criar_provedores(config(GEMINI_API_KEY="g", ANTHROPIC_API_KEY="a"), **CLIENTES)
    assert principal.nome == "gemini" and principal.llm._reserva is None
    assert reserva.nome == "claude" and isinstance(reserva.llm, ClaudeLLM) and reserva.rotulo == "Claude"


def test_claude_principal_usa_modelos_e_esforcos_claude(config):
    principal, reserva = criar_provedores(config(GEMINI_API_KEY="g", ANTHROPIC_API_KEY="a", SEINFRA_PROVEDOR="claude"),
                                          **CLIENTES)
    assert principal.nome == "claude" and principal.modelo_consulta == "claude-opus-5-5"
    assert principal.modelo_parecer == "claude-opus-5-5"
    assert principal.llm._esforcos == {"consulta": "low", "analise": "medium", "parecer": "high"}
    assert reserva.nome == "gemini" and reserva.llm._reserva is None


def test_esforcos_configuraveis(config):
    s = config(GEMINI_API_KEY="g", ANTHROPIC_API_KEY="a", SEINFRA_PROVEDOR="claude", SEINFRA_CLAUDE_ESFORCO_PARECER="max")
    assert criar_provedores(s, **CLIENTES)[0].llm._esforcos["parecer"] == "max"


def test_reserva_nenhum_desliga_outro_provedor(config):
    s = config(GEMINI_API_KEY="g", ANTHROPIC_API_KEY="a", SEINFRA_PROVEDOR_RESERVA="nenhum")
    principal, reserva = criar_provedores(s, **CLIENTES)
    assert reserva is None and principal.llm._reserva == "gemini-3.5-flash-lite"


def test_reserva_igual_ao_principal_nao_cria_outra_camada(config):
    s = config(GEMINI_API_KEY="g", ANTHROPIC_API_KEY="a", SEINFRA_PROVEDOR="claude", SEINFRA_PROVEDOR_RESERVA="claude")
    assert criar_provedores(s, **CLIENTES)[1] is None


def test_provedor_sem_chave_recusa_com_nome_da_variavel(config):
    with pytest.raises(ConfiguracaoInvalida, match="ANTHROPIC_API_KEY"):
        criar_provedores(config(GEMINI_API_KEY="g", SEINFRA_PROVEDOR="claude"), **CLIENTES)


def test_gemini_e_sempre_exigido_pelos_embeddings(config):
    with pytest.raises(ConfiguracaoInvalida, match="GEMINI_API_KEY"):
        validar_chaves(config(ANTHROPIC_API_KEY="a", SEINFRA_PROVEDOR="claude"))


def test_reserva_explicita_sem_chave_recusa(config):
    with pytest.raises(ConfiguracaoInvalida, match="ANTHROPIC_API_KEY"):
        validar_chaves(config(GEMINI_API_KEY="g", SEINFRA_PROVEDOR_RESERVA="claude"))


def test_ocr_claude_sem_chave_recusa(config):
    with pytest.raises(ConfiguracaoInvalida, match="SEINFRA_OCR"):
        validar_chaves(config(GEMINI_API_KEY="g", SEINFRA_OCR="claude"))


def test_mensagem_de_erro_nao_ecoa_valor_de_chave(config):
    with pytest.raises(ConfiguracaoInvalida) as e:
        validar_chaves(config(GEMINI_API_KEY="segredo-xyz", SEINFRA_PROVEDOR="claude"))
    assert "segredo-xyz" not in str(e.value)


def test_via_proxy_conta_como_chave_presente(config):
    validar_chaves(config(GEMINI_API_KEY="via-proxy", ANTHROPIC_API_KEY="via-proxy", SEINFRA_PROVEDOR="claude"))


def test_chave_em_branco_nao_conta(config):
    with pytest.raises(ConfiguracaoInvalida):
        validar_chaves(config(GEMINI_API_KEY="  "))


def test_timeout_aceita_nome_antigo_e_novo(config, monkeypatch):
    assert config().llm_timeout_s == 120
    assert config(SEINFRA_GEMINI_TIMEOUT_S="30").llm_timeout_s == 30
    monkeypatch.delenv("SEINFRA_GEMINI_TIMEOUT_S")
    assert config(SEINFRA_LLM_TIMEOUT_S="45").llm_timeout_s == 45


def test_chave_claude_aceita_nome_alternativo(config, monkeypatch):
    # a sessão cloud do Claude Code não repassa ANTHROPIC_API_KEY aos comandos; o nome alternativo chega
    assert config(SEINFRA_ANTHROPIC_API_KEY="alt").anthropic_api_key == "alt"
    validar_chaves(config(GEMINI_API_KEY="g", SEINFRA_PROVEDOR="claude"))
    assert config(ANTHROPIC_API_KEY="principal").anthropic_api_key == "principal"  # o nome padrão vence


def test_sem_chave_claude_a_mensagem_cita_os_dois_nomes(config):
    with pytest.raises(ConfiguracaoInvalida, match="SEINFRA_ANTHROPIC_API_KEY"):
        validar_chaves(config(GEMINI_API_KEY="g", SEINFRA_PROVEDOR="claude"))


def test_provedor_e_dataclass_simples():
    p = Provedor("claude", object(), "c1", "c2")
    assert p.rotulo == "Claude" and p.modelo_parecer == "c2"


def test_reserva_vazia_e_automatica(config):  # revisão final M2 (promovida)
    assert config(GEMINI_API_KEY="g", SEINFRA_PROVEDOR_RESERVA="").provedor_reserva is None


def test_nemotron_principal_com_gemini_de_reserva(config):
    principal, reserva = criar_provedores(config(GEMINI_API_KEY="g", NVIDIA_API_KEY="n", SEINFRA_PROVEDOR="nemotron"),
                                          **CLIENTES)
    assert principal.nome == "nemotron" and isinstance(principal.llm, OpenAICompativelLLM)
    assert principal.modelo_consulta == principal.modelo_parecer == "nvidia/nemotron-3-ultra-550b-a55b"
    assert principal.rotulo == "Nemotron"
    assert reserva.nome == "gemini" and reserva.llm._reserva is None


def test_nemotron_raciocinio_por_modo(config):
    principal, _ = criar_provedores(config(GEMINI_API_KEY="g", NVIDIA_API_KEY="n", SEINFRA_PROVEDOR="nemotron"),
                                    **CLIENTES)
    assert principal.llm._raciocinio == {"consulta": False, "analise": True, "parecer": True}


def test_nemotron_sem_chave_recusa(config):
    with pytest.raises(ConfiguracaoInvalida, match="NVIDIA_API_KEY"):
        criar_provedores(config(GEMINI_API_KEY="g", SEINFRA_PROVEDOR="nemotron"), **CLIENTES)


def test_nemotron_so_e_reserva_se_pedido(config):
    _, reserva = criar_provedores(config(GEMINI_API_KEY="g", NVIDIA_API_KEY="n"), **CLIENTES)
    assert reserva is None
    _, reserva = criar_provedores(config(SEINFRA_PROVEDOR_RESERVA="nemotron"), **CLIENTES)
    assert reserva.nome == "nemotron"


def test_reserva_nemotron_explicita_sem_chave_recusa(config):
    with pytest.raises(ConfiguracaoInvalida, match="NVIDIA_API_KEY"):
        validar_chaves(config(GEMINI_API_KEY="g", SEINFRA_PROVEDOR_RESERVA="nemotron"))


def test_endereco_do_nemotron_configuravel(config):
    assert config().nemotron_base_url == "https://integrate.api.nvidia.com/v1"
    assert config(SEINFRA_NEMOTRON_BASE_URL="https://openrouter.ai/api/v1").nemotron_base_url == "https://openrouter.ai/api/v1"


def test_omniroute_principal_sem_controle_de_raciocinio(config):
    p, r = criar_provedores(config(**OMNIROUTE, GEMINI_API_KEY="g"), **CLIENTES)
    assert p.nome == "omniroute" and p.rotulo == "OmniRoute" and p.llm._raciocinio is None
    assert p.modelo_consulta == "combo-consulta" and p.modelo_parecer == "combo-parecer"
    assert isinstance(p.llm, OpenAICompativelLLM) and r.nome == "gemini"


def test_tudo_no_omniroute_sobe_sem_chave_do_gemini(config):
    s = config(**OMNIROUTE)
    validar_chaves(s)
    assert criar_provedores(s, **CLIENTES)[1] is None


def test_omniroute_com_chave_do_gemini_tem_o_gemini_de_reserva(config):
    assert criar_provedores(config(**OMNIROUTE, GEMINI_API_KEY="g"), **CLIENTES)[1].nome == "gemini"


def test_segurar_texto_vai_ao_llm(config):
    s = config(**OMNIROUTE, SEINFRA_OMNIROUTE_SEGURAR_TEXTO="true")
    assert criar_provedores(s, **CLIENTES)[0].llm._segurar_texto is True


@pytest.mark.parametrize("faltando, mensagem", [
    ("SEINFRA_OMNIROUTE_BASE_URL", "SEINFRA_PROVEDOR=omniroute exige SEINFRA_OMNIROUTE_BASE_URL."),
    ("OMNIROUTE_API_KEY", "SEINFRA_PROVEDOR=omniroute exige OMNIROUTE_API_KEY."),
    ("SEINFRA_OMNIROUTE_CHAT_MODEL", "SEINFRA_PROVEDOR=omniroute exige SEINFRA_OMNIROUTE_CHAT_MODEL."),
    ("SEINFRA_OMNIROUTE_PARECER_MODEL", "SEINFRA_PROVEDOR=omniroute exige SEINFRA_OMNIROUTE_PARECER_MODEL."),
])
def test_omniroute_sem_configuracao_recusa(config, faltando, mensagem):
    env = {k: v for k, v in OMNIROUTE.items() if k != faltando}
    with pytest.raises(ConfiguracaoInvalida) as e:
        validar_chaves(config(**env))
    assert str(e.value) == mensagem


def test_embeddings_omniroute_exigem_o_modelo(config):
    env = {k: v for k, v in OMNIROUTE.items() if k != "SEINFRA_OMNIROUTE_EMBED_MODEL"}
    with pytest.raises(ConfiguracaoInvalida) as e:
        validar_chaves(config(**env))
    assert str(e.value) == "SEINFRA_EMBEDDINGS=omniroute exige SEINFRA_OMNIROUTE_EMBED_MODEL."


def test_ocr_omniroute_exige_o_modelo(config):
    env = {k: v for k, v in OMNIROUTE.items() if k != "SEINFRA_OMNIROUTE_OCR_MODEL"}
    with pytest.raises(ConfiguracaoInvalida) as e:
        validar_chaves(config(**env))
    assert str(e.value) == "SEINFRA_OCR=omniroute exige SEINFRA_OMNIROUTE_OCR_MODEL."


def test_embeddings_omniroute_sem_chave_ou_url_recusa(config):
    env = {"SEINFRA_PROVEDOR": "claude", "ANTHROPIC_API_KEY": "a", "SEINFRA_EMBEDDINGS": "omniroute",
           "SEINFRA_OCR": "tesseract", "SEINFRA_OMNIROUTE_EMBED_MODEL": "m", "SEINFRA_OMNIROUTE_BASE_URL": "http://o/v1"}
    with pytest.raises(ConfiguracaoInvalida, match="SEINFRA_EMBEDDINGS=omniroute exige OMNIROUTE_API_KEY."):
        validar_chaves(config(**env))


def test_url_sem_v1_recusa(config):
    s = config(**{**OMNIROUTE, "SEINFRA_OMNIROUTE_BASE_URL": "http://omniroute:20128"})
    with pytest.raises(ConfiguracaoInvalida) as e:
        validar_chaves(s)
    assert str(e.value) == "SEINFRA_OMNIROUTE_BASE_URL deve terminar em /v1 (ex.: http://omniroute:20128/v1)."


def test_url_com_barra_final_e_aceita(config):
    s = config(**{**OMNIROUTE, "SEINFRA_OMNIROUTE_BASE_URL": "http://omniroute:20128/v1/"})
    assert s.omniroute_base_url == "http://omniroute:20128/v1"
    validar_chaves(s)


def test_url_so_e_conferida_quando_o_omniroute_e_usado(config):
    validar_chaves(config(GEMINI_API_KEY="g", SEINFRA_OMNIROUTE_BASE_URL="http://x"))


def test_gemini_so_exigido_por_quem_usa(config):
    env = {**OMNIROUTE, "SEINFRA_PROVEDOR": "claude", "ANTHROPIC_API_KEY": "a", "SEINFRA_OCR": "tesseract"}
    validar_chaves(config(**env))
    with pytest.raises(ConfiguracaoInvalida, match="SEINFRA_OCR=gemini exige GEMINI_API_KEY."):
        validar_chaves(config(**{**env, "SEINFRA_OCR": "gemini"}))


def test_embed_dim_aceita_qualquer_positivo_e_recusa_zero(config):
    assert config().embed_dim == 768
    assert config(SEINFRA_EMBED_DIM="1536").embed_dim == 1536
    for ruim in ("0", "-3"):
        with pytest.raises(ValueError):
            config(SEINFRA_EMBED_DIM=ruim)


def test_padroes_novos(config):
    s = config()
    assert s.embeddings == "gemini" and s.embed_prefixo_consulta == "" and s.embed_prefixo_documento == ""
    assert s.omniroute_embed_pedir_dimensao is False and s.omniroute_segurar_texto is False
    assert s.omniroute_chat_model is None and s.omniroute_base_url is None


def test_env_example_nao_exige_sempre_a_chave_do_gemini():  # revisão final: só quem usa o Gemini precisa da chave
    from pathlib import Path

    exemplo = (Path(__file__).resolve().parents[1] / ".env.example").read_text(encoding="utf-8")
    assert "sempre obrigatória" not in exemplo
    assert "GEMINI_API_KEY" in exemplo
