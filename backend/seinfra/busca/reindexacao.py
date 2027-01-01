"""Reindexação para outro modelo de embeddings com a aplicação no ar.

Os vetores do modelo novo vão para colunas-sombra (`embedding_novo`, na dimensão nova) enquanto a aplicação
segue buscando e gravando com o modelo antigo em `embedding`. Linhas novas nascem com `embedding_novo` nulo
(dispositivos são apagados e inseridos de novo; páginas novas não preenchem a coluna) e o gatilho
`paginas_texto_mudou` anula o vetor novo de uma página cujo texto mudou. `trocar` calcula o que faltar com as
tabelas bloqueadas para escrita e troca as colunas, o índice e a identidade numa transação só: nunca há vetores
de modelos diferentes na mesma coluna."""

import time
from collections.abc import Callable

import numpy as np
import psycopg

from ..processos.indice import texto_embedding_pagina
from .embeddings import Embedder
from .identidade import (
    LIMITE_HNSW,
    IdentidadeEmbeddings,
    embedder_confere,
    gravar_identidade,
)
from .indexador import texto_embedding_dispositivo

TABELAS = ("dispositivos", "paginas_documento")
LOTE = 200
# Páginas que recebem embedding: as mesmas de gravar_paginas (com texto, fora pendente_ocr/vazia).
_PAGINA_COM_TEXTO = r"origem NOT IN ('pendente_ocr', 'vazia') AND texto ~ '\S'"

_FUNCAO_GATILHO = """
CREATE OR REPLACE FUNCTION paginas_texto_mudou() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.texto IS DISTINCT FROM OLD.texto THEN
    NEW.embedding_novo := NULL;
  END IF;
  RETURN NEW;
END $$"""
_GATILHO = """CREATE TRIGGER paginas_texto_mudou BEFORE UPDATE ON paginas_documento
              FOR EACH ROW EXECUTE FUNCTION paginas_texto_mudou()"""


class ReindexacaoDeOutroModelo(RuntimeError):
    pass


class TabelasOcupadas(RuntimeError):
    """A aplicação segurou as tabelas da busca por mais tempo que a espera; nada mudou."""


def em_andamento(conn: psycopg.Connection) -> IdentidadeEmbeddings | None:
    r = conn.execute("SELECT chave, modelo, dim FROM reindexacao").fetchone()
    return None if r is None else IdentidadeEmbeddings(r["modelo"], r["dim"], r["chave"], "")


def _recusa(atual: IdentidadeEmbeddings) -> ReindexacaoDeOutroModelo:
    return ReindexacaoDeOutroModelo(
        f"Há uma reindexação para {atual.modelo} ({atual.dim}) em andamento; "
        "cancele com seinfra-corpus reindexar --cancelar.")


def _com_bloqueio(conn: psycopg.Connection, passo: Callable[[], None], mensagem: str, tentativas: int,
                  espera_lock_s: float, dormir: Callable[[float], None]) -> None:
    """Roda `passo` numa transação; cada bloqueio espera no máximo espera_lock_s. Uma transação da aplicação
    aberta na tabela não pode fazer a DDL esperar indefinidamente: enquanto ela espera, as leituras da
    aplicação ficam na fila atrás dela."""
    conn.commit()
    for n in range(tentativas):
        try:
            with conn.transaction():
                conn.execute("SELECT set_config('lock_timeout', %s, true)", (f"{int(espera_lock_s * 1000)}ms",))
                passo()
            conn.commit()
            return
        except (psycopg.errors.LockNotAvailable, psycopg.errors.DeadlockDetected):
            conn.rollback()
            if n == tentativas - 1:
                raise TabelasOcupadas(mensagem) from None
            dormir(min(30.0, 2.0 * 2**n))


def iniciar_ou_retomar(conn: psycopg.Connection, ident: IdentidadeEmbeddings, *, tentativas: int = 10,
                       espera_lock_s: float = 3.0, dormir: Callable[[float], None] = time.sleep) -> None:
    if not isinstance(ident.dim, int) or ident.dim <= 0:
        raise ValueError("dimensão inválida")
    if not ident.modelo.strip():
        raise ValueError("modelo de embeddings não definido")
    atual = em_andamento(conn)
    conn.commit()
    if atual is not None:
        if atual.chave != ident.chave:
            raise _recusa(atual)
        return  # colunas, gatilho e linha nascem e morrem juntos: retomar é só continuar a calcular

    def passo():
        for tabela in TABELAS:
            conn.execute(f"ALTER TABLE {tabela} DROP COLUMN IF EXISTS embedding_novo")
            conn.execute(f"ALTER TABLE {tabela} ADD COLUMN embedding_novo vector({ident.dim})")
        conn.execute(_FUNCAO_GATILHO)
        conn.execute("DROP TRIGGER IF EXISTS paginas_texto_mudou ON paginas_documento")
        conn.execute(_GATILHO)
        conn.execute("INSERT INTO reindexacao (chave, modelo, dim) VALUES (%s, %s, %s)",
                     (ident.chave, ident.modelo, ident.dim))

    _com_bloqueio(conn, passo, "A aplicação está usando as tabelas da busca; rode seinfra-corpus reindexar de novo.",
                  tentativas, espera_lock_s, dormir)


def pendentes(conn: psycopg.Connection) -> int:
    """Quantos textos ainda não têm o embedding novo (0 sem reindexação em andamento)."""
    if em_andamento(conn) is None:
        return 0
    return conn.execute(
        f"""SELECT (SELECT count(*) FROM dispositivos WHERE embedding_novo IS NULL)
                 + (SELECT count(*) FROM paginas_documento WHERE embedding_novo IS NULL AND {_PAGINA_COM_TEXTO}) AS n"""
    ).fetchone()["n"]


def _preencher(conn: psycopg.Connection, emb_acervo: Embedder, emb_paginas: Embedder, lote: int, commit: bool) -> None:
    """Uma passada por cada tabela. Com commit, salva a cada lote e não deixa transação aberta durante a
    chamada ao modelo. O vetor de uma página só é gravado se o texto ainda for o que foi enviado ao modelo."""
    ultimo = 0
    while True:
        linhas = conn.execute(
            """SELECT d.id, n.titulo, d.rotulo, d.hierarquia, d.texto FROM dispositivos d JOIN normas n ON n.id = d.norma_id
               WHERE d.embedding_novo IS NULL AND d.id > %s ORDER BY d.id LIMIT %s""", (ultimo, lote)).fetchall()
        if not linhas:
            break
        if commit:
            conn.commit()
        vetores = emb_acervo.embed_documentos(
            [texto_embedding_dispositivo(l["titulo"], l["rotulo"], l["hierarquia"], l["texto"]) for l in linhas])
        with conn.cursor() as cur:  # dispositivo reindexado no meio é outra linha (apagado e inserido): fica nulo
            cur.executemany("UPDATE dispositivos SET embedding_novo = %s WHERE id = %s",
                            [(np.array(v, dtype=np.float32), l["id"]) for l, v in zip(linhas, vetores, strict=True)])
        if commit:
            conn.commit()
        ultimo = linhas[-1]["id"]

    ultima = (0, 0)
    while True:
        linhas = conn.execute(
            f"""SELECT documento_id, numero, texto FROM paginas_documento
                WHERE embedding_novo IS NULL AND {_PAGINA_COM_TEXTO} AND (documento_id, numero) > (%s, %s)
                ORDER BY documento_id, numero LIMIT %s""", (*ultima, lote)).fetchall()
        if not linhas:
            break
        if commit:
            conn.commit()
        vetores = emb_paginas.embed_documentos([texto_embedding_pagina(l["numero"], l["texto"]) for l in linhas])
        with conn.cursor() as cur:
            cur.executemany(
                """UPDATE paginas_documento SET embedding_novo = %s
                   WHERE documento_id = %s AND numero = %s AND texto = %s""",
                [(np.array(v, dtype=np.float32), l["documento_id"], l["numero"], l["texto"])
                 for l, v in zip(linhas, vetores, strict=True)])
        if commit:
            conn.commit()
        ultima = (linhas[-1]["documento_id"], linhas[-1]["numero"])


def calcular(conn: psycopg.Connection, emb_acervo: Embedder, emb_paginas: Embedder, lote: int = LOTE) -> None:
    """Preenche embedding_novo onde está nulo, com commit a cada lote: CotaDiariaEsgotada sobe com o feito salvo."""
    _preencher(conn, emb_acervo, emb_paginas, lote, commit=True)


def trocar(conn: psycopg.Connection, ident: IdentidadeEmbeddings, emb_acervo: Embedder, emb_paginas: Embedder, *,
           tentativas: int = 20, espera_lock_s: float = 3.0, dormir: Callable[[float], None] = time.sleep) -> None:
    """Calcula o que faltar com as tabelas bloqueadas para escrita e troca colunas, índice e identidade numa
    transação. O SHARE ROW EXCLUSIVE para as escritas e deixa as leituras; o ACCESS EXCLUSIVE vem por último,
    com tudo já calculado e o índice novo montado, e a leitura da aplicação só espera o instante da troca."""
    atual = em_andamento(conn)
    conn.commit()
    if atual is None:
        raise RuntimeError("Não há reindexação em andamento.")
    if atual.chave != ident.chave:
        raise _recusa(atual)
    calcular(conn, emb_acervo, emb_paginas)  # o grosso fora do bloqueio

    def passo():
        conn.execute("LOCK TABLE dispositivos, paginas_documento IN SHARE ROW EXCLUSIVE MODE")
        _preencher(conn, emb_acervo, emb_paginas, LOTE, commit=False)
        faltam = pendentes(conn)
        if faltam:
            raise RuntimeError(f"{faltam} textos ficaram sem o embedding novo; nada foi trocado.")
        # o índice novo é montado antes do ACCESS EXCLUSIVE: a aplicação segue lendo enquanto ele é construído
        conn.execute("DROP INDEX IF EXISTS dispositivos_emb_novo")
        if ident.dim <= LIMITE_HNSW:
            conn.execute("CREATE INDEX dispositivos_emb_novo ON dispositivos USING hnsw (embedding_novo vector_cosine_ops)")
        conn.execute("LOCK TABLE dispositivos, paginas_documento IN ACCESS EXCLUSIVE MODE")
        conn.execute("DROP TRIGGER IF EXISTS paginas_texto_mudou ON paginas_documento")
        conn.execute("DROP FUNCTION IF EXISTS paginas_texto_mudou()")
        conn.execute("DROP INDEX IF EXISTS dispositivos_emb")
        for tabela in TABELAS:
            conn.execute(f"ALTER TABLE {tabela} DROP COLUMN embedding")
            conn.execute(f"ALTER TABLE {tabela} RENAME COLUMN embedding_novo TO embedding")
        conn.execute("ALTER INDEX IF EXISTS dispositivos_emb_novo RENAME TO dispositivos_emb")
        gravar_identidade(conn, ident)
        conn.execute("DELETE FROM reindexacao")

    _com_bloqueio(conn, passo, "A aplicação está usando as tabelas da busca e a troca não pôde ser feita; o que já "
                  "foi calculado está salvo; rode seinfra-corpus reindexar de novo.", tentativas, espera_lock_s, dormir)


def paginas_sem_embedding(conn: psycopg.Connection) -> int:
    """Páginas com texto e sem vetor: enviadas entre a troca e o reinício da aplicação, ou sem cota no envio."""
    return conn.execute(
        f"SELECT count(*) AS n FROM paginas_documento WHERE embedding IS NULL AND {_PAGINA_COM_TEXTO}").fetchone()["n"]


def completar_paginas(conn: psycopg.Connection, emb_paginas: Embedder, lote: int = LOTE) -> int:
    """Calcula o vetor das páginas com texto e sem embedding, com commit a cada lote; devolve quantas completou.
    Só grava se o modelo do embedder é o indexado e o texto ainda é o que foi enviado ao modelo."""
    feitas, ultima = 0, (0, 0)
    while True:
        linhas = conn.execute(
            f"""SELECT documento_id, numero, texto FROM paginas_documento
                WHERE embedding IS NULL AND {_PAGINA_COM_TEXTO} AND (documento_id, numero) > (%s, %s)
                ORDER BY documento_id, numero LIMIT %s""", (*ultima, lote)).fetchall()
        conn.commit()
        if not linhas:
            return feitas
        vetores = emb_paginas.embed_documentos([texto_embedding_pagina(l["numero"], l["texto"]) for l in linhas])
        with conn.transaction(), conn.cursor() as cur:
            if not embedder_confere(conn, emb_paginas, "paginas_documento", escrita=True):
                return feitas
            cur.executemany(
                """UPDATE paginas_documento SET embedding = %s
                   WHERE documento_id = %s AND numero = %s AND texto = %s AND embedding IS NULL""",
                [(np.array(v, dtype=np.float32), l["documento_id"], l["numero"], l["texto"])
                 for l, v in zip(linhas, vetores, strict=True)])
            feitas += cur.rowcount
        conn.commit()
        ultima = (linhas[-1]["documento_id"], linhas[-1]["numero"])


def _ha_sombra(conn: psycopg.Connection) -> bool:
    return bool(conn.execute(
        """SELECT EXISTS (SELECT 1 FROM reindexacao)
               OR EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'paginas_texto_mudou')
               OR EXISTS (SELECT 1 FROM pg_attribute WHERE attname = 'embedding_novo' AND NOT attisdropped
                          AND attrelid IN ('dispositivos'::regclass, 'paginas_documento'::regclass)) AS h"""
    ).fetchone()["h"])


def cancelar(conn: psycopg.Connection, *, tentativas: int = 10, espera_lock_s: float = 3.0,
             dormir: Callable[[float], None] = time.sleep) -> None:
    """Apaga colunas-sombra, gatilho e a linha da reindexação; a busca fica como estava."""
    if not _ha_sombra(conn):
        conn.commit()
        return

    def passo():
        conn.execute("DROP TRIGGER IF EXISTS paginas_texto_mudou ON paginas_documento")
        conn.execute("DROP FUNCTION IF EXISTS paginas_texto_mudou()")
        for tabela in TABELAS:
            conn.execute(f"ALTER TABLE {tabela} DROP COLUMN IF EXISTS embedding_novo")
        conn.execute("DELETE FROM reindexacao")

    _com_bloqueio(conn, passo, "A aplicação está usando as tabelas da busca; rode seinfra-corpus reindexar "
                  "--cancelar de novo.", tentativas, espera_lock_s, dormir)
