"""CLI de administração: seinfra-admin criar-usuario | avaliar-agente."""

from pathlib import Path

import typer
import yaml

from .config import Settings
from .db.conn import aplicar_schema, connect

app = typer.Typer(help="Administração da IA do Controle Interno da SEINFRA", no_args_is_help=True)


@app.callback()
def _principal() -> None:
    """Comandos de administração."""


@app.command("criar-usuario")
def criar_usuario_cmd(email: str = typer.Option(..., "--email"), nome: str = typer.Option(..., "--nome")):
    """Cria um usuário administrador (a senha é pedida no terminal)."""
    from .web.auth import criar_usuario

    senha = typer.prompt("Senha", hide_input=True, confirmation_prompt=True)
    conn = connect(Settings().database_url)
    aplicar_schema(conn)
    try:
        uid = criar_usuario(conn, email, nome, senha, admin=True)
    except ValueError as e:
        typer.echo(f"Erro: {e}")
        raise typer.Exit(1)
    typer.echo(f"Usuário criado: {email} (id {uid})")


CORPUS_PADRAO = Path(__file__).resolve().parents[2] / "corpus"


def _criar_agente(s: Settings, conn):
    from .agente.agente import Agente
    from .agente.harness import HARNESS_PADRAO, carregar_harness
    from .agente.llm import criar_cliente_gemini
    from .agente.provedores import criar_provedores
    from .busca.identidade import criar_embedder

    cliente = criar_cliente_gemini(s)
    principal, reserva = criar_provedores(s, cliente_gemini=cliente)
    return Agente(principal, carregar_harness(HARNESS_PADRAO), conn, criar_embedder(s, cliente_gemini=cliente), s,
                  reserva=reserva)


@app.command("avaliar-agente")
def avaliar_agente_cmd(
    corpus: Path = typer.Option(CORPUS_PADRAO, "--corpus"),
    limite: int | None = typer.Option(None, "--limite", help="Avalia só as N primeiras perguntas"),
    espera_s: float = typer.Option(7.0, "--espera-s", help="Pausa entre perguntas (cota por minuto)"),
):
    """Roda o agente nas perguntas-gabarito e mede o acerto de citação."""
    from .agente.avaliacao import avaliar_agente, relatorio_md
    from .agente.provedores import ConfiguracaoInvalida, validar_chaves

    s = Settings()
    try:  # antes de gravar a identidade no banco ou criar qualquer cliente
        validar_chaves(s)
    except ConfiguracaoInvalida as erro:
        typer.echo(str(erro))
        raise typer.Exit(1)
    perguntas = yaml.safe_load((corpus / "perguntas-gabarito.yaml").read_text(encoding="utf-8")) or []
    conn = connect(s.database_url)
    aplicar_schema(conn)
    from .busca.identidade import (
        IdentidadeDiferente,
        conferir_identidade,
        identidade_embeddings,
    )

    try:
        conferir_identidade(conn, identidade_embeddings(s))
    except IdentidadeDiferente as erro:
        typer.echo(str(erro))
        raise typer.Exit(1)
    rel = avaliar_agente(_criar_agente(s, conn), perguntas[:limite] if limite else perguntas, espera_s)
    destino = corpus / "_relatorios" / "avaliacao-agente.md"
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(relatorio_md(rel), encoding="utf-8")
    typer.echo(f"Acerto de citação: {rel.acertos_citacao:.0%} | citação não verificada: {rel.com_aviso_nao_verificada} "
               f"| incompletas: {rel.incompletas} — relatório em {destino}")


@app.command("limpar-expirados")
def limpar_expirados_cmd():
    """Apaga arquivos, páginas e sumários dos documentos enviados com retenção vencida."""
    from .processos.retencao import apagar_expirados

    s = Settings()
    conn = connect(s.database_url)
    aplicar_schema(conn)
    typer.echo(f"{apagar_expirados(conn, s.uploads_dir)} documento(s) expirado(s) apagado(s).")
