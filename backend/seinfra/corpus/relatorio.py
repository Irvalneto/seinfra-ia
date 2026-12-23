"""Relatório de conversão de uma norma, para revisão humana antes da indexação."""

import re
from dataclasses import dataclass, field

from .chunker import Dispositivo
from .converter import Convertido

_ARTIGO_PRINCIPAL = re.compile(r"^(\d+)(?:-[A-Z])?$")


@dataclass
class RelatorioConversao:
    norma_id: str
    n_dispositivos: int
    n_artigos: int
    ultimo_artigo: int | None
    lacunas: list[int]
    paginas_sem_texto: list[int]
    alertas: list[str] = field(default_factory=list)


def _alertas_estrutura(dispositivos: list[Dispositivo], alteradora: bool) -> list[str]:
    alertas = []
    primeiras = [d for d in dispositivos if d.artigo and d.parte == 1 and _ARTIGO_PRINCIPAL.match(d.artigo)]
    if not alteradora:
        fora = [f"{a.rotulo} → {d.rotulo}" for a, d in zip(primeiras, primeiras[1:])
                if int(_ARTIGO_PRINCIPAL.match(d.artigo).group(1)) < int(_ARTIGO_PRINCIPAL.match(a.artigo).group(1))]
        if fora:
            alertas.append(f"Artigos fora de ordem: {', '.join(fora[:10])} (texto em colunas? use colunas: auto)")
        vistos: dict[str, int] = {}
        for d in primeiras:
            vistos[d.artigo] = vistos.get(d.artigo, 0) + 1
        dup = [a for a, n in vistos.items() if n > 1]
        if dup:
            alertas.append(f"Artigos duplicados: {', '.join(dup[:10])}")
    tamanhos: dict[str, int] = {}
    for d in dispositivos:
        if d.artigo:
            tamanhos[d.artigo] = tamanhos.get(d.artigo, 0) + len(d.texto)
    if len(tamanhos) >= 5:
        ultimo = next(d for d in reversed(dispositivos) if d.artigo)
        mediana = sorted(tamanhos.values())[len(tamanhos) // 2]
        if tamanhos[ultimo.artigo] > max(3000, 8 * mediana):
            alertas.append(
                f"{ultimo.rotulo} tem {tamanhos[ultimo.artigo]} caracteres (mediana {mediana}): "
                "revise o marcador de fim ou um anexo não detectado"
            )
    return alertas


def gerar_relatorio(
    norma_id: str, conv: Convertido, dispositivos: list[Dispositivo], alteradora: bool = False
) -> RelatorioConversao:
    artigos = {d.artigo for d in dispositivos if d.artigo}
    principais = {int(m.group(1)) for a in artigos if (m := _ARTIGO_PRINCIPAL.match(a))}
    ultimo = max(principais) if principais else None
    lacunas = [n for n in range(1, ultimo + 1) if n not in principais] if ultimo else []
    alertas = []
    if not artigos and not any(d.rotulo.startswith("Anexo") for d in dispositivos):
        alertas.append("Nenhum artigo detectado")
    if conv.paginas_sem_texto:
        alertas.append(f"Páginas sem texto: {', '.join(map(str, conv.paginas_sem_texto))} (use --ocr)")
    if any(a.startswith("BLOCO-") for a in artigos):
        alertas.append("Numeração reiniciada sem nome de bloco: defina 'nomes_blocos' no manifesto")
    alertas += _alertas_estrutura(dispositivos, alteradora)
    return RelatorioConversao(
        norma_id, len(dispositivos), len(artigos), ultimo, lacunas, list(conv.paginas_sem_texto), alertas
    )


def relatorio_md(r: RelatorioConversao) -> str:
    def lista(xs: list) -> str:
        return ", ".join(map(str, xs)) if xs else "nenhuma"

    linhas = [
        f"# Relatório de conversão — {r.norma_id}",
        "",
        f"- Dispositivos: {r.n_dispositivos}",
        f"- Artigos distintos: {r.n_artigos}",
        f"- Último artigo (numeração principal): {r.ultimo_artigo if r.ultimo_artigo is not None else '—'}",
        f"- Lacunas: {lista(r.lacunas)}",
        f"- Páginas sem texto: {lista(r.paginas_sem_texto)}",
        "",
        "## Alertas",
        "",
        *([f"- {a}" for a in r.alertas] or ["- nenhum"]),
        "",
        "Lacunas podem ser artigos revogados ou vetados (aceitável) ou falha de conversão (corrigir).",
    ]
    return "\n".join(linhas) + "\n"
