"""Usuários, senhas (argon2), sessões por token e limite de tentativas de login."""

import hashlib
import secrets

import psycopg
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

MIN_SENHA = 10
MAX_FALHAS = 5
JANELA_MINUTOS = 15

_hasher = PasswordHasher()
# hash fixo para gastar o mesmo tempo quando o e-mail não existe (evita descobrir e-mails pelo tempo de resposta)
_HASH_FALSO = _hasher.hash("senha-que-nao-existe-123")


class MuitasTentativas(Exception):
    pass


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def validar_senha(senha: str) -> None:
    if len(senha) < MIN_SENHA:
        raise ValueError(f"A senha precisa ter pelo menos {MIN_SENHA} caracteres.")


def hash_senha(senha: str) -> str:
    validar_senha(senha)
    return _hasher.hash(senha)


def senha_confere(senha_hash: str, senha: str) -> bool:
    try:
        return _hasher.verify(senha_hash, senha)
    except (VerificationError, InvalidHashError):
        return False


def criar_usuario(conn: psycopg.Connection, email: str, nome: str, senha: str, admin: bool = False) -> int:
    email = email.strip().lower()
    senha_hash = hash_senha(senha)
    try:
        uid = conn.execute(
            "INSERT INTO usuarios (email, nome, senha_hash, admin) VALUES (%s, %s, %s, %s) RETURNING id",
            (email, nome.strip(), senha_hash, admin),
        ).fetchone()["id"]
    except psycopg.errors.UniqueViolation as e:
        conn.rollback()
        raise ValueError(f"Usuário já existe: {email}") from e
    conn.commit()
    return uid


def autenticar(conn: psycopg.Connection, email: str, senha: str) -> int | None:
    email = email.strip().lower()
    falhas = conn.execute(
        "SELECT count(*) n FROM tentativas_login WHERE email = %s AND NOT sucesso "
        f"AND quando > now() - interval '{JANELA_MINUTOS} minutes'",
        (email,),
    ).fetchone()["n"]
    if falhas >= MAX_FALHAS:
        raise MuitasTentativas(email)
    linha = conn.execute("SELECT id, senha_hash, ativo FROM usuarios WHERE email = %s", (email,)).fetchone()
    # conta desativada: mesma verificação (mesmo tempo) e mesma recusa da senha errada
    ok = senha_confere(linha["senha_hash"] if linha else _HASH_FALSO, senha) and linha is not None and linha["ativo"]
    conn.execute("INSERT INTO tentativas_login (email, sucesso) VALUES (%s, %s)", (email, ok))
    conn.commit()
    return linha["id"] if ok else None


def abrir_sessao(conn: psycopg.Connection, usuario_id: int, horas: int) -> str:
    token = secrets.token_urlsafe(32)
    conn.execute(
        "INSERT INTO sessoes (token_hash, usuario_id, expira_em) VALUES (%s, %s, now() + make_interval(hours => %s))",
        (_hash_token(token), usuario_id, horas),
    )
    conn.commit()
    return token


def usuario_da_sessao(conn: psycopg.Connection, token: str | None) -> dict | None:
    if not token:
        return None
    linha = conn.execute(
        """SELECT u.id, u.email, u.nome, u.admin FROM sessoes s JOIN usuarios u ON u.id = s.usuario_id
           WHERE s.token_hash = %s AND s.expira_em > now() AND u.ativo""",
        (_hash_token(token),),
    ).fetchone()
    return dict(linha) if linha else None


def fechar_sessao(conn: psycopg.Connection, token: str) -> None:
    conn.execute("DELETE FROM sessoes WHERE token_hash = %s", (_hash_token(token),))
    conn.commit()


def encerrar_sessoes(conn: psycopg.Connection, usuario_id: int, exceto_token: str | None = None) -> None:
    """Apaga as sessões do usuário (todas, ou todas menos a do token informado). Não faz commit."""
    if exceto_token:
        conn.execute("DELETE FROM sessoes WHERE usuario_id = %s AND token_hash <> %s",
                     (usuario_id, _hash_token(exceto_token)))
    else:
        conn.execute("DELETE FROM sessoes WHERE usuario_id = %s", (usuario_id,))
