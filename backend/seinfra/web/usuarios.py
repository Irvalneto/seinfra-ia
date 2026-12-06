"""Gestão de usuários pela administração. Nenhuma função devolve hash de senha."""

import psycopg

from .auth import encerrar_sessoes, hash_senha, senha_confere

CAMPOS = "id, email, nome, admin, ativo, criado_em"


class UsuarioInexistente(Exception):
    pass


class ProprioUsuario(Exception):
    """Ninguém desativa nem rebaixa a si mesmo pela administração."""


class UltimoAdmin(Exception):
    """A alteração deixaria o sistema sem nenhum administrador ativo."""


class SenhaAtualErrada(Exception):
    pass


def listar(conn: psycopg.Connection) -> list[dict]:
    return [dict(l) for l in conn.execute(f"SELECT {CAMPOS} FROM usuarios ORDER BY nome, id").fetchall()]


def obter(conn: psycopg.Connection, usuario_id: int) -> dict | None:
    linha = conn.execute(f"SELECT {CAMPOS} FROM usuarios WHERE id = %s", (usuario_id,)).fetchone()
    return dict(linha) if linha else None


def alterar(conn: psycopg.Connection, ator_id: int, alvo_id: int, *, admin: bool | None = None,
            ativo: bool | None = None) -> dict:
    if ator_id == alvo_id:
        raise ProprioUsuario()
    try:
        # trava as linhas de admin ativo: dois pedidos simultâneos não deixam o sistema sem admin
        ativos = {l["id"] for l in conn.execute(
            "SELECT id FROM usuarios WHERE admin AND ativo ORDER BY id FOR UPDATE").fetchall()}
        alvo = conn.execute("SELECT id, admin, ativo FROM usuarios WHERE id = %s FOR UPDATE", (alvo_id,)).fetchone()
        if alvo is None:
            raise UsuarioInexistente()
        novo_admin = alvo["admin"] if admin is None else admin
        novo_ativo = alvo["ativo"] if ativo is None else ativo
        if alvo_id in ativos and not (novo_admin and novo_ativo) and not (ativos - {alvo_id}):
            raise UltimoAdmin()
        conn.execute("UPDATE usuarios SET admin = %s, ativo = %s WHERE id = %s", (novo_admin, novo_ativo, alvo_id))
        if not novo_ativo:
            encerrar_sessoes(conn, alvo_id)
    except BaseException:
        conn.rollback()
        raise
    conn.commit()
    return obter(conn, alvo_id)


def trocar_senha(conn: psycopg.Connection, alvo_id: int, nova: str) -> None:
    senha_hash = hash_senha(nova)  # ValueError com a regra mínima
    if conn.execute("UPDATE usuarios SET senha_hash = %s WHERE id = %s", (senha_hash, alvo_id)).rowcount == 0:
        conn.rollback()
        raise UsuarioInexistente()
    encerrar_sessoes(conn, alvo_id)
    conn.commit()


def trocar_propria_senha(conn: psycopg.Connection, usuario_id: int, atual: str, nova: str, token_atual: str) -> None:
    linha = conn.execute("SELECT senha_hash FROM usuarios WHERE id = %s", (usuario_id,)).fetchone()
    if linha is None or not senha_confere(linha["senha_hash"], atual):
        raise SenhaAtualErrada()
    senha_hash = hash_senha(nova)
    conn.execute("UPDATE usuarios SET senha_hash = %s WHERE id = %s", (senha_hash, usuario_id))
    encerrar_sessoes(conn, usuario_id, exceto_token=token_atual)
    conn.commit()
