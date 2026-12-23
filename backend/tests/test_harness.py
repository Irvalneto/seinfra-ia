import pytest

from seinfra.agente.harness import HARNESS_PADRAO, carregar_harness, compor_prompt_sistema

SKILLS = {"consulta-normativa", "analise-documento", "parecer-controle-interno", "checklist", "nota-tecnica"}


def test_carrega_harness_do_repositorio():
    h = carregar_harness(HARNESS_PADRAO)
    assert h.ordem == ["system_prompt", "guardrails", "long_term_memory", "tool_guidance", "skills"]
    assert set(h.skills) == SKILLS
    assert all(s.descricao for s in h.skills.values())


def test_prompt_composto_tem_guardrails_e_indice_de_skills():
    p = compor_prompt_sistema(carregar_harness(HARNESS_PADRAO))
    assert p.index("## system_prompt") < p.index("## guardrails") < p.index("## skills")
    assert "nunca invente" in p.lower()
    assert "- parecer-controle-interno:" in p and "## Estrutura do parecer" not in p  # só o índice


def test_modo_inclui_corpo_da_skill():
    h = carregar_harness(HARNESS_PADRAO)
    p = compor_prompt_sistema(h, modo="parecer")
    assert "## Estrutura do parecer" in p and h.skill("parecer-controle-interno").corpo.strip()[:80] in p


def test_modo_invalido_falha():
    with pytest.raises(KeyError, match="parecer"):
        compor_prompt_sistema(carregar_harness(HARNESS_PADRAO), modo="poema")


def test_skill_inexistente_lista_validas():
    with pytest.raises(KeyError, match="consulta-normativa"):
        carregar_harness(HARNESS_PADRAO).skill("inexistente")


def test_harness_sem_frontmatter_na_skill_falha(tmp_path):
    (tmp_path / "skills" / "x").mkdir(parents=True)
    (tmp_path / "skills" / "x" / "SKILL.md").write_text("sem frontmatter", encoding="utf-8")
    for nome in ("systemprompt.md", "guardrails.md", "LongTermMEMORY.md"):
        (tmp_path / nome).write_text("texto", encoding="utf-8")
    (tmp_path / "tool_guidance.md").write_text("texto", encoding="utf-8")
    (tmp_path / "harness.yaml").write_text(
        "name: t\ncomponents: {system_prompt: systemprompt.md, guardrails: guardrails.md, long_term_memory: "
        "LongTermMEMORY.md, tool_guidance: tool_guidance.md, skills_dir: skills/}\n"
        "compose_order: [system_prompt, guardrails, long_term_memory, tool_guidance, skills]\n", encoding="utf-8")
    with pytest.raises(ValueError, match="SKILL.md"):
        carregar_harness(tmp_path)
