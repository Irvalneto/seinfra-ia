"""CLI de administração: seinfra-admin criar-usuario | avaliar-agente."""

import typer

from .config import Settings
from .db.conn import aplicar_schema, connect

app = typer.Typer(help="Administração da IA do Controle Interno da SEINFRA", no_args_is_help=True)


@app.callback()
def _principal() -> None:
    """Comandos de administração."""


@app.command("criar-usuario")
def criar_usuario_cmd(email: str = typer.Option(..., "--email"), nome: str = typer.Option(..., "--nome")):
    """Cria um usuário (a senha é pedida no terminal)."""
    from .web.auth import criar_usuario

    senha = typer.prompt("Senha", hide_input=True, confirmation_prompt=True)
    conn = connect(Settings().database_url)
    aplicar_schema(conn)
    try:
        uid = criar_usuario(conn, email, nome, senha)
    except ValueError as e:
        typer.echo(f"Erro: {e}")
        raise typer.Exit(1)
    typer.echo(f"Usuário criado: {email} (id {uid})")
