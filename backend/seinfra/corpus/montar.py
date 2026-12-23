"""Orquestra obtenção, conversão, gravação do .md e do relatório de uma norma."""

from datetime import date
from pathlib import Path

import httpx

from ..ocr import Ocr
from .chunker import dividir
from .converter import converter
from .fontes import obter
from .frontmatter import escrever_norma_md
from .modelos import EntradaManifesto, Norma
from .relatorio import RelatorioConversao, gerar_relatorio, relatorio_md


def montar_norma(
    entrada: EntradaManifesto,
    raiz_corpus: Path,
    leis_repo: Path | None,
    http: httpx.Client | None,
    ocr: Ocr | None,
    hoje: date,
) -> RelatorioConversao:
    obtido = obter(entrada, raiz_corpus, leis_repo, http)
    conv = converter(obtido, entrada.fonte, ocr)
    dados = entrada.model_dump(exclude={"fonte", "destino"})
    dados["ementa"] = entrada.ementa or conv.ementa_detectada or ""
    norma = Norma(**dados, fonte_url=obtido.fonte_url, baixado_em=hoje, sha256=obtido.sha256)
    escrever_norma_md(raiz_corpus / entrada.destino, norma, conv.markdown)
    dispositivos = dividir(entrada.id, conv.markdown, nomes_blocos=entrada.nomes_blocos, alteradora=entrada.alteradora)
    relatorio = gerar_relatorio(entrada.id, conv, dispositivos, alteradora=entrada.alteradora)
    destino_rel = raiz_corpus / "_relatorios" / f"{entrada.id}.md"
    destino_rel.parent.mkdir(parents=True, exist_ok=True)
    destino_rel.write_text(relatorio_md(relatorio), encoding="utf-8")
    return relatorio
