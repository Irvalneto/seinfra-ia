"""Acesso a dados da aplicação: conversas, mensagens, documentos gerados e auditoria."""

import psycopg
from psycopg.types.json import Jsonb

TITULO_PADRAO = "Nova conversa"


def criar_conversa(conn: psycopg.Connection, usuario_id: int, titulo: str | None = None) -> dict:
    linha = conn.execute(
        "INSERT INTO conversas (usuario_id, titulo) VALUES (%s, %s) RETURNING id, titulo, atualizada_em",
        (usuario_id, (titulo or "").strip() or TITULO_PADRAO),
    ).fetchone()
    conn.commit()
    return dict(linha)


def listar_conversas(conn: psycopg.Connection, usuario_id: int) -> list[dict]:
    return [dict(r) for r in conn.execute(
        "SELECT id, titulo, atualizada_em FROM conversas WHERE usuario_id = %s ORDER BY atualizada_em DESC, id DESC",
        (usuario_id,))]


def obter_conversa(conn: psycopg.Connection, usuario_id: int, conversa_id: int) -> dict | None:
    linha = conn.execute("SELECT id, titulo, atualizada_em FROM conversas WHERE id = %s AND usuario_id = %s",
                         (conversa_id, usuario_id)).fetchone()
    return dict(linha) if linha else None


def apagar_conversa(conn: psycopg.Connection, usuario_id: int, conversa_id: int) -> bool:
    n = conn.execute("DELETE FROM conversas WHERE id = %s AND usuario_id = %s", (conversa_id, usuario_id)).rowcount
    conn.commit()
    return n > 0


def mensagens(conn: psycopg.Connection, conversa_id: int) -> list[dict]:
    return [dict(r) for r in conn.execute(
        "SELECT papel, conteudo, citacoes, avisos, modo, criada_em FROM mensagens WHERE conversa_id = %s ORDER BY id",
        (conversa_id,))]


def adicionar_mensagem(conn: psycopg.Connection, conversa_id: int, papel: str, conteudo: str,
                       citacoes: list | None = None, avisos: list | None = None, modo: str | None = None) -> None:
    conn.execute(
        "INSERT INTO mensagens (conversa_id, papel, conteudo, citacoes, avisos, modo) VALUES (%s, %s, %s, %s, %s, %s)",
        (conversa_id, papel, conteudo, Jsonb(citacoes or []), Jsonb(avisos or []), modo),
    )
    conn.execute("UPDATE conversas SET atualizada_em = now() WHERE id = %s", (conversa_id,))
    conn.commit()


def definir_titulo_se_padrao(conn: psycopg.Connection, conversa_id: int, pergunta: str) -> None:
    titulo = " ".join(pergunta.split())[:60]
    conn.execute("UPDATE conversas SET titulo = %s WHERE id = %s AND titulo = %s", (titulo, conversa_id, TITULO_PADRAO))
    conn.commit()


def salvar_documento(conn: psycopg.Connection, usuario_id: int, conversa_id: int | None, tipo: str, titulo: str,
                     conteudo: bytes) -> int:
    did = conn.execute(
        "INSERT INTO documentos_gerados (usuario_id, conversa_id, tipo, titulo, conteudo) VALUES (%s, %s, %s, %s, %s) RETURNING id",
        (usuario_id, conversa_id, tipo, titulo, conteudo),
    ).fetchone()["id"]
    conn.commit()
    return did


def obter_documento(conn: psycopg.Connection, usuario_id: int, documento_id: int) -> dict | None:
    linha = conn.execute("SELECT id, tipo, titulo, conteudo FROM documentos_gerados WHERE id = %s AND usuario_id = %s",
                         (documento_id, usuario_id)).fetchone()
    return dict(linha) if linha else None


def registrar_auditoria(conn: psycopg.Connection, usuario_id: int | None, acao: str,
                        normas_citadas=(), detalhe: dict | None = None) -> None:
    """Registra quem fez o quê e quais normas foram citadas — nunca o texto das perguntas."""
    conn.execute(
        "INSERT INTO auditoria (usuario_id, acao, normas_citadas, detalhe) VALUES (%s, %s, %s, %s)",
        (usuario_id, acao, list(dict.fromkeys(normas_citadas)), Jsonb(detalhe or {})),
    )
    conn.commit()


_CAMPOS_DOC = "id, conversa_id, nome_original, tipo, tamanho_bytes, paginas_total, paginas_processadas, status, erro, criado_em, expira_em"


def criar_documento_enviado(conn: psycopg.Connection, usuario_id: int, conversa_id: int, nome: str, tipo: str,
                            tamanho: int, sha256: str, paginas_total: int, retencao_dias: int) -> dict:
    linha = conn.execute(
        f"""INSERT INTO documentos_enviados (usuario_id, conversa_id, nome_original, tipo, tamanho_bytes, sha256,
                                             paginas_total, expira_em)
            VALUES (%s, %s, %s, %s, %s, %s, %s, now() + make_interval(days => %s)) RETURNING {_CAMPOS_DOC}""",
        (usuario_id, conversa_id, nome, tipo, tamanho, sha256, paginas_total, retencao_dias),
    ).fetchone()
    conn.commit()
    return dict(linha)


def documentos_da_conversa(conn: psycopg.Connection, usuario_id: int, conversa_id: int) -> list[dict]:
    linhas = conn.execute(f"SELECT {_CAMPOS_DOC} FROM documentos_enviados WHERE usuario_id = %s AND conversa_id = %s ORDER BY id",
                          (usuario_id, conversa_id)).fetchall()
    return [{**dict(l), "expirado": l["status"] == "expirado"} for l in linhas]


def obter_documento_enviado(conn: psycopg.Connection, usuario_id: int, documento_id: int) -> dict | None:
    linha = conn.execute(f"SELECT {_CAMPOS_DOC}, sumario FROM documentos_enviados WHERE id = %s AND usuario_id = %s",
                         (documento_id, usuario_id)).fetchone()
    return dict(linha) if linha else None


def apagar_documento_enviado(conn: psycopg.Connection, usuario_id: int, documento_id: int) -> dict | None:
    linha = conn.execute("DELETE FROM documentos_enviados WHERE id = %s AND usuario_id = %s RETURNING id, tipo",
                         (documento_id, usuario_id)).fetchone()
    conn.commit()
    return dict(linha) if linha else None


def apagar_documentos_da_conversa(conn: psycopg.Connection, usuario_id: int, conversa_id: int) -> list[dict]:
    """Apaga os processos enviados numa conversa (com páginas e índice, em cascata); devolve id e tipo dos arquivos."""
    linhas = conn.execute("DELETE FROM documentos_enviados WHERE usuario_id = %s AND conversa_id = %s RETURNING id, tipo",
                          (usuario_id, conversa_id)).fetchall()
    conn.commit()
    return [dict(l) for l in linhas]
