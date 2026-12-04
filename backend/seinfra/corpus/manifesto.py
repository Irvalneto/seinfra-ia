from pathlib import Path

import yaml

from .modelos import EntradaManifesto


def carregar_manifesto(path: Path) -> list[EntradaManifesto]:
    dados = yaml.safe_load(path.read_text(encoding="utf-8")) or []
    entradas = [EntradaManifesto.model_validate(d) for d in dados]
    for campo in ("id", "destino"):
        vistos: set[str] = set()
        for e in entradas:
            valor = getattr(e, campo)
            if valor in vistos:
                raise ValueError(f"Manifesto: {campo} repetido: {valor}")
            vistos.add(valor)
    return entradas
