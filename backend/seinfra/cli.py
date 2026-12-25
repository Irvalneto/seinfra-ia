"""CLI do acervo: seinfra-corpus montar | indexar | buscar | avaliar | reindexar."""

import contextlib
import os
from datetime import date
from pathlib import Path

import typer
import yaml

from .busca.avaliacao import avaliar as _avaliar
from .busca.hibrida import Filtros, buscar as _buscar
from .busca.indexador import indexar_norma
from .config import Settings
from .corpus.fontes import novo_cliente_http
from .corpus.manifesto import carregar_manifesto
from .corpus.montar import montar_norma
from .db.conn import aplicar_schema, connect

app = typer.Typer(help="Acervo normativo da IA do Controle Interno da SEINFRA", no_args_is_help=True)

CORPUS_PADRAO = Path(__file__).resolve().parents[2] / "corpus"
OpcaoCorpus = typer.Option(CORPUS_PADRAO, "--corpus", help="Pasta do acervo (contém manifesto.yaml)")
OpcaoIds = typer.Option(None, "--ids", help="Ids separados por vírgula (padrão: todos)")


def _gemini_client(s: Settings):
    from google import genai

    if not s.gemini_api_key:
        raise typer.BadParameter("GEMINI_API_KEY não definida")
    from .agente.llm import criar_cliente_gemini

    return criar_cliente_gemini(s)


def _validar(s: Settings, *funcoes: str) -> None:
    """Confere a configuração do que o comando usa antes de criar qualquer cliente (mesmas mensagens da aplicação)."""
    from .agente.provedores import ConfiguracaoInvalida, validar_chaves

    if os.environ.get("SEINFRA_FAKE_EMBEDDER") == "1" and set(funcoes) == {"embeddings"}:
        return  # testes: embedder falso, sem cliente
    try:
        validar_chaves(s, set(funcoes))
    except ConfiguracaoInvalida as erro:
        typer.echo(str(erro))
        raise typer.Exit(1)


def _descrever_erro(erro: Exception) -> str:
    """Classe e código HTTP do erro, sem o texto: a mensagem de uma API pode repetir parte da chave."""
    status = getattr(erro, "status_code", None)
    return f"{erro.__class__.__name__}, código {status}" if status else erro.__class__.__name__


def _mensagem_de_erro(erro: Exception) -> str:
    import openai

    if isinstance(erro, openai.OpenAIError):
        return f"falha na chamada à API ({_descrever_erro(erro)})"
    return str(erro)


def _embedder_base(s: Settings):
    from .busca.embeddings import FakeEmbedder
    from .busca.identidade import criar_embedder, identidade_embeddings

    if os.environ.get("SEINFRA_FAKE_EMBEDDER") == "1":
        emb = FakeEmbedder(s.embed_dim)
        emb.chave = identidade_embeddings(s).chave
        return emb
    if s.embeddings == "gemini":
        return criar_embedder(s, cliente_gemini=_gemini_client(s))  # exige GEMINI_API_KEY
    return criar_embedder(s)


def _embedder(s: Settings):
    return _embedder_base(s)


def _embedder_com_cache(s: Settings, corpus: Path):
    """Embedder com cache em disco (corpus/_embeddings/<modelo>), para indexar em várias rodadas."""
    from .busca.embeddings import CacheEmbedder
    from .busca.identidade import identidade_embeddings

    return CacheEmbedder(_embedder_base(s), corpus / "_embeddings" / identidade_embeddings(s).pasta_cache)


def _conexao(s: Settings):
    from .busca.identidade import IdentidadeDiferente, conferir_identidade, identidade_embeddings

    conn = connect(s.database_url)
    aplicar_schema(conn)
    try:
        conferir_identidade(conn, identidade_embeddings(s))
    except IdentidadeDiferente as erro:
        conn.close()
        typer.echo(str(erro))
        raise typer.Exit(1)
    return conn


def _entradas(corpus: Path, ids: str | None):
    entradas = carregar_manifesto(corpus / "manifesto.yaml")
    if ids:
        pedidos = {i.strip() for i in ids.split(",")}
        desconhecidos = pedidos - {e.id for e in entradas}
        if desconhecidos:
            raise typer.BadParameter(f"Ids fora do manifesto: {', '.join(sorted(desconhecidos))}")
        entradas = [e for e in entradas if e.id in pedidos]
    return entradas


@app.command()
def montar(
    corpus: Path = OpcaoCorpus,
    ids: str | None = OpcaoIds,
    ocr: bool = typer.Option(False, "--ocr", help="Usar o OCR configurado (SEINFRA_OCR) nas páginas sem texto"),
    leis_repo: Path | None = typer.Option(None, "--leis-repo", help="Clone do repositório ctresb/leis"),
):
    """Baixa/copia, converte para Markdown e gera o relatório de cada norma."""
    s = Settings()
    motor_ocr = None
    if ocr:
        from .ocr import criar_ocr

        _validar(s, "ocr")
        motor_ocr = criar_ocr(s, _gemini_client(s) if s.ocr == "gemini" else None)
    falhou = False
    with novo_cliente_http() as http:
        for e in _entradas(corpus, ids):
            try:
                r = montar_norma(e, corpus, leis_repo, http, motor_ocr, date.today())
            except Exception as erro:  # noqa: BLE001 — segue para as demais normas
                typer.echo(f"{e.id:28} ERRO: {_mensagem_de_erro(erro)}")
                falhou = True
                continue
            lac = ", ".join(map(str, r.lacunas[:10])) + ("…" if len(r.lacunas) > 10 else "")
            sem = ", ".join(map(str, r.paginas_sem_texto)) or "-"
            typer.echo(f"{e.id:28} artigos={r.n_artigos:<4} lacunas=[{lac}] sem_texto=[{sem}] {'; '.join(r.alertas)}")
            if "Nenhum artigo detectado" in r.alertas:
                falhou = True
    raise typer.Exit(1 if falhou else 0)


@app.command()
def indexar(corpus: Path = OpcaoCorpus, ids: str | None = OpcaoIds):
    """Divide cada norma por dispositivo e grava no banco com embeddings."""
    from .busca.embeddings import CotaDiariaEsgotada

    s = Settings()
    _validar(s, "embeddings")
    conn, emb = _conexao(s), _embedder_com_cache(s, corpus)
    falhou = False
    entradas = _entradas(corpus, ids)
    for e in entradas:
        try:
            n = indexar_norma(conn, emb, corpus / e.destino)
            typer.echo(f"{e.id:28} {n} dispositivos")
        except CotaDiariaEsgotada:
            conn.rollback()
            typer.echo(f"{e.id:28} Cota de embeddings esgotada: o que já foi calculado está salvo; rode de novo mais tarde.")
            typer.echo(f"Textos sem embedding: {_contar_pendentes(emb, corpus, entradas)}")
            raise typer.Exit(2)
        except Exception as erro:  # noqa: BLE001
            conn.rollback()
            typer.echo(f"{e.id:28} ERRO: {_mensagem_de_erro(erro)}")
            falhou = True
    typer.echo(f"Textos sem embedding: {_contar_pendentes(emb, corpus, entradas)}")
    raise typer.Exit(1 if falhou else 0)


def _contar_pendentes(emb, corpus: Path, entradas) -> int:
    from .busca.indexador import preparar_norma

    return sum(len(emb.pendentes(preparar_norma(corpus / e.destino)[2])) for e in entradas)


@app.command()
def pendentes(corpus: Path = OpcaoCorpus, ids: str | None = OpcaoIds):
    """Quantos textos do acervo ainda não têm embedding no cache (0 = acervo completo)."""
    s = Settings()
    _validar(s, "embeddings")
    emb = _embedder_com_cache(s, corpus)
    typer.echo(f"Textos sem embedding: {_contar_pendentes(emb, corpus, _entradas(corpus, ids))}")


@app.command()
def reindexar(
    cancelar: bool = typer.Option(False, "--cancelar", help="Desiste da reindexação em andamento; nada muda na busca"),
    corpus: Path = OpcaoCorpus,
):
    """Recalcula os embeddings com o modelo configurado, com a aplicação no ar, e troca tudo de uma vez.
    Sem reindexação pendente, completa as páginas com texto e sem vetor (enviadas entre a troca e o reinício)."""
    from .busca import reindexacao as r
    from .busca.embeddings import CacheEmbedder, CotaDiariaEsgotada, DimensaoInesperada
    from .busca.identidade import identidade_embeddings, identidade_gravada

    s = Settings()
    if not cancelar:
        _validar(s, "embeddings")
    ident = identidade_embeddings(s)
    conn = connect(s.database_url)  # sem conferir_identidade: é este comando que muda a identidade
    try:
        aplicar_schema(conn)
        if cancelar:
            r.cancelar(conn)
            typer.echo("Reindexação cancelada; nada mudou na busca.")
            raise typer.Exit(0)
        gravada = identidade_gravada(conn)
        if r.em_andamento(conn) is None and gravada is not None and gravada.chave == ident.chave:
            if not r.paginas_sem_embedding(conn):
                typer.echo(f"Os embeddings já são de {ident.modelo} ({ident.dim}); nada a fazer.")
                raise typer.Exit(0)
            n = r.completar_paginas(conn, _embedder_base(s))
            typer.echo(f"Embeddings de {ident.modelo} ({ident.dim}) completados em {n} página(s) sem vetor.")
            raise typer.Exit(0)
        base = _embedder_base(s)
        acervo = CacheEmbedder(base, corpus / "_embeddings" / ident.pasta_cache)  # páginas de processos: sem cache
        r.iniciar_ou_retomar(conn, ident)
        typer.echo(f"Reindexando para {ident.modelo} ({ident.dim}): {r.pendentes(conn)} textos sem o embedding novo.")
        r.calcular(conn, acervo, base)
        r.trocar(conn, ident, acervo, base)
        typer.echo(f"Troca feita: a busca agora usa {ident.modelo} ({ident.dim}). "
                   "Reinicie a aplicação com a configuração nova.")
    except typer.Exit:
        raise
    except CotaDiariaEsgotada:
        conn.rollback()
        faltam = r.pendentes(conn) if r.em_andamento(conn) else r.paginas_sem_embedding(conn)
        typer.echo(f"Cota de embeddings esgotada: {faltam} textos ainda sem o embedding novo. "
                   "O que já foi calculado está salvo; rode seinfra-corpus reindexar de novo para continuar.")
        raise typer.Exit(2)
    except DimensaoInesperada as erro:
        _desfazer(conn)
        typer.echo(f"{erro} Corrija SEINFRA_EMBED_DIM e rode seinfra-corpus reindexar --cancelar antes de começar de novo.")
        raise typer.Exit(1)
    except RuntimeError as erro:  # recusas da reindexação (outro modelo, tabelas ocupadas, troca incompleta)
        _desfazer(conn)
        typer.echo(str(erro))
        raise typer.Exit(1)
    except Exception as erro:  # noqa: BLE001 — erro da API ou do banco: mensagem fixa, sem o texto do erro
        _desfazer(conn)
        typer.echo(f"Erro na reindexação ({_descrever_erro(erro)}); nada foi trocado e o que já foi calculado está "
                   "salvo. Corrija a causa e rode seinfra-corpus reindexar de novo.")
        raise typer.Exit(1)
    finally:
        conn.close()


def _desfazer(conn) -> None:
    with contextlib.suppress(Exception):  # conexão perdida: não há o que desfazer
        conn.rollback()


@app.command()
def buscar(
    consulta: str,
    k: int = typer.Option(8, "-k"),
    orgao: str | None = typer.Option(None, "--orgao", help="União, Pará, TCM-PA ou Belém"),
):
    """Busca no acervo e mostra os dispositivos encontrados."""
    s = Settings()
    _validar(s, "embeddings")
    conn = _conexao(s)
    filtros = Filtros(orgaos=[orgao]) if orgao else None
    for r in _buscar(conn, _embedder(s), consulta, filtros, k=k):
        aviso = "" if r.situacao == "vigente" else f" [{r.situacao.upper()}]"
        typer.echo(f"- {r.rotulo} — {r.norma_id}{aviso} ({r.origem}, {r.score:.3f})")
        typer.echo("  " + " ".join(r.texto.split())[:300])


@app.command()
def avaliar(corpus: Path = OpcaoCorpus, k: int = typer.Option(8, "--k")):
    """Mede recall@k da busca com as perguntas-gabarito."""
    s = Settings()
    _validar(s, "embeddings")
    perguntas = yaml.safe_load((corpus / "perguntas-gabarito.yaml").read_text(encoding="utf-8")) or []
    rec, falhas = _avaliar(_conexao(s), _embedder(s), perguntas, k)
    typer.echo(f"recall@{k} = {rec:.2f} ({len(perguntas) - len(falhas)}/{len(perguntas)})")
    for f in falhas:
        typer.echo(f"  FALHOU: {f}")
