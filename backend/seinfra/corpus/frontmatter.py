from pathlib import Path

import yaml

from .modelos import Norma

_ORDEM = list(Norma.model_fields)


def escrever_norma_md(path: Path, norma: Norma, corpo: str) -> None:
    dados = norma.model_dump(mode="json")
    dados = {k: dados[k] for k in _ORDEM}
    cabecalho = yaml.safe_dump(dados, allow_unicode=True, sort_keys=False, width=10_000)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"---\n{cabecalho}---\n\n{corpo.strip()}\n", encoding="utf-8")


def separar_frontmatter(texto: str) -> tuple[dict, str]:
    """Separa um bloco YAML inicial delimitado por '---' do corpo."""
    if not texto.startswith("---"):
        return {}, texto
    fim = texto.find("\n---", 3)
    if fim == -1:
        return {}, texto
    dados = yaml.safe_load(texto[3:fim]) or {}
    corpo = texto[fim + 4 :].lstrip("\n")
    return dados, corpo


def ler_norma_md(path: Path) -> tuple[Norma, str]:
    dados, corpo = separar_frontmatter(path.read_text(encoding="utf-8"))
    if not dados:
        raise ValueError(f"{path}: frontmatter ausente")
    return Norma.model_validate(dados), corpo
