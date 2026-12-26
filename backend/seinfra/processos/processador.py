"""Processa documentos enviados em segundo plano: extração por lotes, índice, sumário e retomada."""

import logging
import queue
import threading
import time
from collections.abc import Callable

from psycopg.types.json import Jsonb

from .extracao import extrair_paginas
from .indice import gravar_paginas
from .retencao import apagar_expirados
from .sumario import gerar_sumario

logger = logging.getLogger(__name__)
LOTE = 20


class Processador:
    def __init__(self, fabrica_conexao: Callable, settings, ocr_factory: Callable, embedder, llm, modelo_sumario: str,
                 intervalo_limpeza_s: float = 6 * 3600):
        self._intervalo_limpeza, self._ultima_limpeza = intervalo_limpeza_s, 0.0
        self._conexao, self._settings = fabrica_conexao, settings
        self._ocr_factory, self._embedder, self._llm, self._modelo_sumario = ocr_factory, embedder, llm, modelo_sumario
        self._fila: queue.Queue[tuple[str, int]] = queue.Queue()
        self._parar = threading.Event()
        self._thread: threading.Thread | None = None

    # ---- fila em segundo plano ----
    def iniciar(self) -> None:
        with self._conexao() as conn:
            for linha in conn.execute("SELECT id FROM documentos_enviados WHERE status IN ('recebido', 'processando') ORDER BY id"):
                self._fila.put(("processar", linha["id"]))
        self._parar.clear()
        self._thread = threading.Thread(target=self._laco, name="processador-documentos", daemon=True)
        self._thread.start()

    def enfileirar(self, documento_id: int) -> None:
        self._fila.put(("processar", documento_id))

    def enfileirar_reprocessamento(self, documento_id: int) -> None:
        self._fila.put(("reprocessar", documento_id))

    def parar(self) -> None:
        self._parar.set()
        if self._thread:
            self._thread.join(timeout=10)

    def _laco(self) -> None:
        while not self._parar.is_set():
            if time.monotonic() - self._ultima_limpeza >= self._intervalo_limpeza:
                self._limpar_expirados()
            try:
                acao, documento_id = self._fila.get(timeout=0.5)
            except queue.Empty:
                continue
            try:
                (self.reprocessar_pendentes if acao == "reprocessar" else self.processar)(documento_id)
            except Exception:  # noqa: BLE001 — a thread não pode morrer
                logger.exception("falha ao processar documento %s", documento_id)

    def _limpar_expirados(self) -> None:
        self._ultima_limpeza = time.monotonic()
        try:
            with self._conexao() as conn:
                n = apagar_expirados(conn, self._settings.uploads_dir)
            if n:
                logger.info("%s documento(s) expirado(s) apagado(s)", n)
        except Exception:  # noqa: BLE001
            logger.exception("falha na limpeza de documentos expirados")

    # ---- processamento ----
    def _arquivo(self, doc: dict):
        return self._settings.uploads_dir / f"{doc['id']}.{doc['tipo']}"

    @staticmethod
    def _status(conn, documento_id: int, status: str, erro: str | None = None) -> None:
        conn.execute("UPDATE documentos_enviados SET status = %s, erro = %s WHERE id = %s", (status, erro, documento_id))
        conn.commit()

    def _finalizar(self, conn, doc: dict) -> None:
        pendentes = conn.execute("SELECT count(*) n FROM paginas_documento WHERE documento_id = %s AND origem = 'pendente_ocr'",
                                 (doc["id"],)).fetchone()["n"]
        status = "parcial" if pendentes else "pronto"
        self._status(conn, doc["id"], status)
        paginas = [(r["numero"], r["texto"]) for r in conn.execute(
            "SELECT numero, texto FROM paginas_documento WHERE documento_id = %s ORDER BY numero", (doc["id"],))]
        uso: dict = {}
        try:
            sumario = gerar_sumario(self._llm, self._modelo_sumario, paginas, uso)
            conn.execute("UPDATE documentos_enviados SET sumario = %s WHERE id = %s", (Jsonb(sumario), doc["id"]))
            conn.commit()
        except Exception as e:  # noqa: BLE001 — sem sumário o documento continua utilizável
            conn.rollback()
            logger.warning("sumário do documento %s indisponível (%s)", doc["id"], e.__class__.__name__)
        conn.execute("INSERT INTO auditoria (usuario_id, acao, detalhe) VALUES (%s, 'documento_processado', %s)",
                     (doc["usuario_id"], Jsonb({"documento_id": doc["id"], "paginas": len(paginas), "status": status,
                                                 "pendentes_ocr": pendentes,
                                                 "modelo_sumario": uso.get("modelo")})))
        conn.commit()

    def processar(self, documento_id: int) -> None:
        with self._conexao() as conn:
            doc = conn.execute("SELECT * FROM documentos_enviados WHERE id = %s", (documento_id,)).fetchone()
            if doc is None or doc["status"] == "expirado":
                return
            arquivo = self._arquivo(doc)
            if not arquivo.exists():
                self._status(conn, documento_id, "erro", "Arquivo do documento não encontrado.")
                return
            self._status(conn, documento_id, "processando")
            conteudo, ocr = arquivo.read_bytes(), self._ocr_factory()
            feitas = doc["paginas_processadas"]
            lote = []
            try:
                for pagina in extrair_paginas(conteudo, doc["tipo"], ocr, inicio=feitas + 1):
                    lote.append(pagina)
                    if len(lote) == LOTE:
                        feitas = self._gravar_lote(conn, documento_id, lote)
                        lote = []
                if lote:
                    feitas = self._gravar_lote(conn, documento_id, lote)
            except Exception as e:  # noqa: BLE001
                conn.rollback()
                logger.exception("falha no documento %s", documento_id)
                self._status(conn, documento_id, "erro",
                             f"Falha ao processar a partir da página {feitas + 1}. Use reprocessar para continuar.")
                return
            self._finalizar(conn, doc)

    def _gravar_lote(self, conn, documento_id: int, lote) -> int:
        gravar_paginas(conn, documento_id, lote, self._embedder)
        conn.execute("UPDATE documentos_enviados SET paginas_processadas = %s WHERE id = %s", (lote[-1].numero, documento_id))
        conn.commit()
        return lote[-1].numero

    def reprocessar_pendentes(self, documento_id: int) -> None:
        """Refaz o que falta: páginas pendentes de OCR e, se o processamento parou no meio, o restante."""
        with self._conexao() as conn:
            doc = conn.execute("SELECT * FROM documentos_enviados WHERE id = %s", (documento_id,)).fetchone()
        if doc is None or doc["status"] == "expirado":
            return
        if doc["paginas_processadas"] < doc["paginas_total"]:
            self.processar(documento_id)  # parou no meio: continua de onde estava
            return
        with self._conexao() as conn:
            arquivo = self._arquivo(doc)
            if not arquivo.exists():
                self._status(conn, documento_id, "erro", "Arquivo do documento não encontrado.")
                return
            self._status(conn, documento_id, "processando")
            conteudo, ocr = arquivo.read_bytes(), self._ocr_factory()
            pendentes = [r["numero"] for r in conn.execute(
                "SELECT numero FROM paginas_documento WHERE documento_id = %s AND origem = 'pendente_ocr' ORDER BY numero",
                (documento_id,))]
            try:
                for numero in pendentes:
                    pagina = next(extrair_paginas(conteudo, doc["tipo"], ocr, inicio=numero), None)
                    if pagina is not None and pagina.numero == numero:
                        gravar_paginas(conn, documento_id, [pagina], self._embedder)
            except Exception:  # noqa: BLE001 — não deixa o documento preso em "processando"
                conn.rollback()
                logger.exception("falha ao reprocessar o documento %s", documento_id)
                self._status(conn, documento_id, "parcial",
                             "Falha ao reprocessar as páginas pendentes. Use reprocessar para tentar de novo.")
                return
            self._finalizar(conn, doc)
