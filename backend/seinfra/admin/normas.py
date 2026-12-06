"""Normas enviadas pela administração: PDF → conversão → relatório → aprovação → acervo.

A norma vive em `normas_enviadas` até ser aprovada; aprovada, é indexada nas mesmas tabelas `normas` e
`dispositivos` do acervo do git (e o `seinfra-corpus indexar` do git não a apaga: ele atualiza por id).
"""

import hashlib
import logging
import queue
import re
import tempfile
import threading
import unicodedata
from collections.abc import Callable
from dataclasses import asdict
from datetime import date
from pathlib import Path
from typing import Literal

import psycopg
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from ..busca.embeddings import CotaDiariaEsgotada, Embedder
from ..busca.indexador import indexar_norma
from ..corpus.chunker import dividir
from ..corpus.converter import converter
from ..corpus.fontes import Obtido
from ..corpus.frontmatter import norma_md
from ..corpus.modelos import SLUG, Fonte, Norma, Orgao, Situacao
from ..corpus.relatorio import gerar_relatorio

logger = logging.getLogger(__name__)

ERRO_LEITURA = "Não foi possível ler o PDF."
ERRO_CONVERSAO = "Falha na conversão. Confira o arquivo e envie de novo."
ERRO_INDEXACAO = "Não foi possível incluir no acervo agora. Tente aprovar de novo."
SEM_ARTIGOS = "Nenhum artigo detectado"
# O relatório do corpus fala com quem roda a linha de comando; na tela, as dicas apontam para os campos da ficha
_DICAS_WEB = {
    "(use --ocr)": "(envie de novo com a leitura de páginas escaneadas)",
    "(texto em colunas? use colunas: auto)": '(texto em colunas? envie de novo marcando "Diário oficial em duas colunas")',
    "Numeração reiniciada sem nome de bloco: defina 'nomes_blocos' no manifesto":
        "A numeração dos artigos recomeça no meio do texto (anexo ou mais de uma norma no PDF?): "
        "confira os dispositivos antes de aprovar",
}


def alertas_web(alertas: list[str]) -> list[str]:
    saida = []
    for a in alertas:
        for cli, web in _DICAS_WEB.items():
            a = a.replace(cli, web)
        saida.append(a)
    return saida
_INICIO = 160


class IdEmUso(Exception):
    pass


class SemArtigos(Exception):
    pass


class EstadoInvalido(Exception):
    pass


class FichaNorma(BaseModel):
    """Os dados que o administrador preenche no formulário."""

    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=SLUG, max_length=80)
    titulo: str = Field(min_length=1, max_length=300)
    tipo: str = Field(min_length=1, max_length=80)
    numero: str = Field(min_length=1, max_length=40)
    ano: int = Field(ge=1800, le=2100)
    orgao: Orgao
    ementa: str = Field("", max_length=2000)
    situacao: Situacao
    nota_vigencia: str = Field("", max_length=2000)
    apelidos: list[str] = Field([], max_length=20)
    ocr: bool = False
    colunas: Literal[1, "auto"] = 1


def _slug(texto: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", sem_acento.lower()).strip("-")


def id_sugerido(tipo: str, numero: str, ano: int) -> str:
    partes = [_slug(tipo), _slug(numero)]
    if not partes[1].endswith(str(ano)):
        partes.append(str(ano))
    return "-".join(p for p in partes if p)


def _pdf(uploads_dir: Path, norma_id: str) -> Path:
    return uploads_dir / "normas" / f"{norma_id}.pdf"


def _mudar(conn, norma_id: str, de: tuple[str, ...], para: str, *, geracao=None, **campos) -> bool:
    """Transição de status só a partir dos estados esperados (evita processar duas vezes).

    `geracao` é o criado_em lido pelo trabalho em segundo plano: se a norma foi descartada e reenviada com o
    mesmo id nesse meio-tempo, a linha é outra e o resultado atrasado não é gravado nela."""
    sets = ", ".join(f"{k} = %({k})s" for k in campos)
    sql = (f"UPDATE normas_enviadas SET status = %(para)s, atualizado_em = now(){', ' + sets if sets else ''} "
           "WHERE id = %(id)s AND status = ANY(%(de)s)"
           + (" AND criado_em = %(geracao)s" if geracao is not None else ""))
    return conn.execute(sql, {"para": para, "id": norma_id, "de": list(de), "geracao": geracao,
                              **campos}).rowcount == 1


def registrar(conn, ficha: FichaNorma, pdf: bytes, nome: str, usuario_id: int | None, uploads_dir: Path) -> dict:
    if conn.execute("SELECT 1 FROM normas WHERE id = %s UNION ALL SELECT 1 FROM normas_enviadas WHERE id = %s",
                    (ficha.id, ficha.id)).fetchone():
        conn.rollback()
        raise IdEmUso(ficha.id)
    try:
        linha = conn.execute(
            """INSERT INTO normas_enviadas (id, ficha, nome_original, sha256, enviado_por)
               VALUES (%s, %s, %s, %s, %s) RETURNING id, status, criado_em""",
            (ficha.id, Jsonb(ficha.model_dump()), nome, hashlib.sha256(pdf).hexdigest(), usuario_id),
        ).fetchone()
    except psycopg.errors.UniqueViolation as e:
        conn.rollback()
        raise IdEmUso(ficha.id) from e
    destino = _pdf(uploads_dir, ficha.id)
    try:
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_bytes(pdf)
    except OSError:
        conn.rollback()
        raise
    conn.commit()
    return dict(linha)


def converter_enviada(conn, norma_id: str, uploads_dir: Path, ocr) -> None:
    linha = conn.execute("SELECT ficha, status, criado_em FROM normas_enviadas WHERE id = %s",
                         (norma_id,)).fetchone()
    if linha is None or linha["status"] != "convertendo":
        conn.rollback()
        return
    ficha, geracao = FichaNorma(**linha["ficha"]), linha["criado_em"]
    try:
        import pymupdf

        conteudo = _pdf(uploads_dir, norma_id).read_bytes()
        pymupdf.open(stream=conteudo, filetype="pdf").close()
    except Exception:  # noqa: BLE001 — arquivo ilegível vira mensagem fixa
        logger.exception("PDF ilegível na norma enviada %s", norma_id)
        _mudar(conn, norma_id, ("convertendo",), "erro", geracao=geracao, erro=ERRO_LEITURA)
        conn.commit()
        return
    try:
        obtido = Obtido(conteudo, "pdf", "", hashlib.sha256(conteudo).hexdigest())
        conv = converter(obtido, Fonte(tipo="arquivo_local", colunas=ficha.colunas), ocr)
        dispositivos = dividir(norma_id, conv.markdown)
        relatorio = asdict(gerar_relatorio(norma_id, conv, dispositivos))
    except Exception:  # noqa: BLE001
        logger.exception("falha ao converter a norma enviada %s", norma_id)
        _mudar(conn, norma_id, ("convertendo",), "erro", geracao=geracao, erro=ERRO_CONVERSAO)
        conn.commit()
        return
    relatorio["alertas"] = alertas_web(relatorio["alertas"])
    dados_ficha = ficha.model_dump()
    if not dados_ficha["ementa"] and conv.ementa_detectada:
        dados_ficha["ementa"] = conv.ementa_detectada
    _mudar(conn, norma_id, ("convertendo",), "aguardando_aprovacao", geracao=geracao, markdown=conv.markdown,
           relatorio=Jsonb(relatorio), ficha=Jsonb(dados_ficha), erro=None,
           dispositivos=Jsonb([{"rotulo": d.rotulo, "inicio": d.texto[:_INICIO]} for d in dispositivos]))
    conn.commit()


def aprovar(conn, norma_id: str) -> None:
    linha = conn.execute("SELECT status, relatorio FROM normas_enviadas WHERE id = %s", (norma_id,)).fetchone()
    if linha is None or linha["status"] not in ("aguardando_aprovacao", "erro_cota"):
        conn.rollback()
        raise EstadoInvalido(norma_id)
    if SEM_ARTIGOS in (linha["relatorio"] or {}).get("alertas", []):
        conn.rollback()
        raise SemArtigos(norma_id)
    if not _mudar(conn, norma_id, ("aguardando_aprovacao", "erro_cota"), "indexando", erro=None):
        conn.rollback()
        raise EstadoInvalido(norma_id)
    conn.commit()


def _norma(linha: dict) -> Norma:
    f = {k: v for k, v in linha["ficha"].items() if k not in ("ocr", "colunas")}
    return Norma(**f, fonte_url=f"/api/normas/{linha['id']}/original", baixado_em=linha["criado_em"].date(),
                 sha256=linha["sha256"])


def markdown_completo(linha: dict) -> str:
    return norma_md(_norma(linha), linha["markdown"] or "")


def indexar_enviada(conn, norma_id: str, embedder: Embedder) -> None:
    linha = conn.execute("SELECT * FROM normas_enviadas WHERE id = %s", (norma_id,)).fetchone()
    if linha is None or linha["status"] != "indexando":
        conn.rollback()
        return
    with tempfile.TemporaryDirectory() as pasta:
        md = Path(pasta) / f"{norma_id}.md"
        md.write_text(markdown_completo(linha), encoding="utf-8")
        try:
            indexar_norma(conn, embedder, md)  # tudo numa transação: nada fica pela metade
        except CotaDiariaEsgotada:
            conn.rollback()
            _mudar(conn, norma_id, ("indexando",), "erro_cota")
            conn.commit()
            return
        except Exception:  # noqa: BLE001
            logger.exception("falha ao indexar a norma enviada %s", norma_id)
            conn.rollback()
            _mudar(conn, norma_id, ("indexando",), "aguardando_aprovacao", erro=ERRO_INDEXACAO)
            conn.commit()
            return
    _mudar(conn, norma_id, ("indexando",), "aprovada")
    conn.commit()


def descartar(conn, norma_id: str, uploads_dir: Path) -> None:
    apagada = conn.execute(
        "DELETE FROM normas_enviadas WHERE id = %s AND status NOT IN ('aprovada', 'indexando') RETURNING id",
        (norma_id,)).fetchone()
    if apagada is None:
        conn.rollback()
        raise EstadoInvalido(norma_id)
    # Apaga o PDF antes de liberar o id: um reenvio só consegue o id depois do commit, e o PDF dele fica
    _pdf(uploads_dir, norma_id).unlink(missing_ok=True)
    conn.commit()


class FilaNormas:
    """Converte e indexa normas enviadas numa thread; retoma o que ficou pela metade ao iniciar."""

    def __init__(self, fabrica_conexao: Callable, uploads_dir: Path, ocr_factory: Callable, embedder):
        self._conexao, self._uploads_dir = fabrica_conexao, uploads_dir
        self._ocr_factory, self._embedder = ocr_factory, embedder
        self._fila: queue.Queue[str] = queue.Queue()
        self._parar = threading.Event()
        self._thread: threading.Thread | None = None

    def iniciar(self) -> None:
        with self._conexao() as conn:
            for linha in conn.execute("SELECT id FROM normas_enviadas WHERE status IN ('convertendo', 'indexando') "
                                      "ORDER BY atualizado_em"):
                self._fila.put(linha["id"])
        self._parar.clear()
        self._thread = threading.Thread(target=self._laco, name="fila-normas", daemon=True)
        self._thread.start()

    def enfileirar(self, norma_id: str) -> None:
        self._fila.put(norma_id)

    def parar(self) -> None:
        self._parar.set()
        if self._thread:
            self._thread.join(timeout=10)

    def processar(self, norma_id: str) -> None:
        with self._conexao() as conn:
            linha = conn.execute("SELECT status, ficha FROM normas_enviadas WHERE id = %s", (norma_id,)).fetchone()
            conn.rollback()
            if linha is None:
                return
            if linha["status"] == "convertendo":
                ocr = self._ocr_factory() if linha["ficha"].get("ocr") else None
                converter_enviada(conn, norma_id, self._uploads_dir, ocr)
            elif linha["status"] == "indexando":
                indexar_enviada(conn, norma_id, self._embedder)

    def _laco(self) -> None:
        while not self._parar.is_set():
            try:
                norma_id = self._fila.get(timeout=0.5)
            except queue.Empty:
                continue
            try:
                self.processar(norma_id)
            except Exception:  # noqa: BLE001 — a thread não pode morrer
                logger.exception("falha na fila de normas (%s)", norma_id)
