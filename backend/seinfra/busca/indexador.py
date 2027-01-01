"""Indexação de uma norma (.md com frontmatter) no Postgres: tabela normas + dispositivos com embeddings."""

from pathlib import Path

import numpy as np
import psycopg

from ..corpus.chunker import dividir
from ..corpus.frontmatter import ler_norma_md
from .embeddings import Embedder


class NormaVaziaError(Exception):
    pass


def texto_embedding_dispositivo(titulo: str, rotulo: str, hierarquia: list[str], texto: str) -> str:
    """Texto enviado ao modelo de embeddings para um dispositivo (o mesmo no indexar e no reindexar)."""
    return f"{titulo} — {rotulo}\n{' > '.join(hierarquia)}\n{texto}"


def preparar_norma(md_path: Path):
    """Lê a norma, divide por dispositivo, aplica notas de vigência e monta o texto de cada embedding."""
    norma, corpo = ler_norma_md(md_path)
    dispositivos = dividir(norma.id, corpo, nomes_blocos=norma.nomes_blocos, alteradora=norma.alteradora)
    tem_artigo = any(d.artigo for d in dispositivos)
    tem_anexo = any(d.rotulo.startswith("Anexo") for d in dispositivos)
    if not (tem_artigo or tem_anexo):
        raise NormaVaziaError(f"{norma.id}: nenhum artigo nem anexo detectado — revise a conversão antes de indexar")

    artigos = {d.artigo for d in dispositivos}
    faltando = sorted(set(norma.notas_dispositivos) - artigos)
    if faltando:
        raise ValueError(f"{norma.id}: notas_dispositivos citam artigos inexistentes: {', '.join(faltando)}")
    for d in dispositivos:
        if d.artigo in norma.notas_dispositivos:
            d.texto = f"{d.texto}\n\n[Nota de vigência: {norma.notas_dispositivos[d.artigo]}]"

    textos = [texto_embedding_dispositivo(norma.titulo, d.rotulo, d.hierarquia, d.texto) for d in dispositivos]
    return norma, dispositivos, textos


def indexar_norma(conn: psycopg.Connection, embedder: Embedder, md_path: Path) -> int:
    norma, dispositivos, textos = preparar_norma(md_path)
    vetores = embedder.embed_documentos(textos)

    with conn.transaction():
        conn.execute(
            """
            INSERT INTO normas (id, titulo, tipo, numero, ano, orgao, ementa, situacao, nota_vigencia,
                                fonte_url, sha256, apelidos, indexado_em)
            VALUES (%(id)s, %(titulo)s, %(tipo)s, %(numero)s, %(ano)s, %(orgao)s, %(ementa)s, %(situacao)s,
                    %(nota_vigencia)s, %(fonte_url)s, %(sha256)s, %(apelidos)s, now())
            ON CONFLICT (id) DO UPDATE SET
              titulo = EXCLUDED.titulo, tipo = EXCLUDED.tipo, numero = EXCLUDED.numero, ano = EXCLUDED.ano,
              orgao = EXCLUDED.orgao, ementa = EXCLUDED.ementa, situacao = EXCLUDED.situacao,
              nota_vigencia = EXCLUDED.nota_vigencia, fonte_url = EXCLUDED.fonte_url, sha256 = EXCLUDED.sha256,
              apelidos = EXCLUDED.apelidos, indexado_em = now()
            """,
            norma.model_dump(),
        )
        conn.execute("DELETE FROM dispositivos WHERE norma_id = %s", (norma.id,))
        with conn.cursor() as cur:
            cur.executemany(
                """INSERT INTO dispositivos (norma_id, ordem, rotulo, artigo, parte, hierarquia, texto, embedding)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
                [
                    (norma.id, d.ordem, d.rotulo, d.artigo, d.parte, d.hierarquia, d.texto,
                     np.array(v, dtype=np.float32))
                    for d, v in zip(dispositivos, vetores)
                ],
            )
    return len(dispositivos)
