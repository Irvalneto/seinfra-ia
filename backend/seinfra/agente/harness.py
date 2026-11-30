"""Carrega o harness (layout Harness²) e compõe o prompt de sistema do agente."""

from dataclasses import dataclass, field
from pathlib import Path

import yaml

from ..corpus.frontmatter import separar_frontmatter

HARNESS_PADRAO = Path(__file__).resolve().parents[3] / "harness"

# modo pedido pela interface → skill carregada inteira no prompt
MODOS = {
    "consulta": "consulta-normativa",
    "analise": "analise-documento",
    "parecer": "parecer-controle-interno",
    "checklist": "checklist",
    "nota_tecnica": "nota-tecnica",
}

_COMPONENTES_PROSA = ("system_prompt", "guardrails", "long_term_memory", "tool_guidance")


@dataclass
class Skill:
    nome: str
    descricao: str
    corpo: str


@dataclass
class Harness:
    nome: str
    componentes: dict[str, str]
    skills: dict[str, Skill]
    ordem: list[str] = field(default_factory=list)

    def skill(self, nome: str) -> Skill:
        if nome not in self.skills:
            raise KeyError(f"Skill inexistente: {nome!r}. Válidas: {', '.join(sorted(self.skills))}")
        return self.skills[nome]


def _ler_skill(arquivo: Path) -> Skill:
    dados, corpo = separar_frontmatter(arquivo.read_text(encoding="utf-8"))
    if not dados or not dados.get("name") or not dados.get("description"):
        raise ValueError(f"{arquivo}: SKILL.md precisa de frontmatter com 'name' e 'description'")
    return Skill(dados["name"], dados["description"], corpo.strip())


def carregar_harness(pasta: Path) -> Harness:
    pasta = Path(pasta)
    manifesto = yaml.safe_load((pasta / "harness.yaml").read_text(encoding="utf-8"))
    comp = manifesto["components"]
    componentes = {c: (pasta / comp[c]).read_text(encoding="utf-8").strip() for c in _COMPONENTES_PROSA}
    skills = {}
    for arq in sorted((pasta / comp["skills_dir"]).glob("*/SKILL.md")):
        s = _ler_skill(arq)
        skills[s.nome] = s
    return Harness(manifesto["name"], componentes, skills, list(manifesto["compose_order"]))


def compor_prompt_sistema(h: Harness, modo: str | None = None) -> str:
    if modo is not None and modo not in MODOS:
        raise KeyError(f"Modo inexistente: {modo!r}. Válidos: {', '.join(MODOS)}")
    partes = []
    for componente in h.ordem:
        if componente == "skills":
            indice = "\n".join(f"- {s.nome}: {s.descricao}" for s in h.skills.values())
            texto = "Habilidades disponíveis (carregue com `carregar_skill` quando for usar):\n" + indice
            if modo:
                texto += f"\n\nHabilidade em uso nesta conversa:\n\n{h.skill(MODOS[modo]).corpo}"
        else:
            texto = h.componentes[componente]
        partes.append(f"## {componente}\n\n{texto}")
    return "\n\n".join(partes)
