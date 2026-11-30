"""API FastAPI da IA do Controle Interno: login, conversas com respostas em SSE, normas, documentos e auditoria."""

import json
import logging
from collections.abc import Callable, Iterator
from dataclasses import asdict
from datetime import date
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, field_validator

from ..agente.agente import Agente, EventoFim
from ..agente.documento import gerar_docx
from ..busca.hibrida import ler_dispositivo, listar_normas
from ..config import Settings
from ..db.conn import aplicar_schema, connect
from . import repositorio as repo
from .auth import MuitasTentativas, abrir_sessao, autenticar, fechar_sessao, usuario_da_sessao

logger = logging.getLogger(__name__)
COOKIE = "seinfra_sessao"
ERRO_INTERNO = "Erro interno ao gerar a resposta. Tente de novo."
MIME_DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


class Login(BaseModel):
    email: str
    senha: str


class NovaConversa(BaseModel):
    titulo: str | None = None


class NovaMensagem(BaseModel):
    texto: str
    modo: Literal["consulta", "analise", "parecer", "checklist", "nota_tecnica"] | None = None

    @field_validator("texto")
    @classmethod
    def _nao_vazio(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("A mensagem não pode ser vazia.")
        return v.strip()


def _fabrica_padrao(settings: Settings) -> Callable:
    from google import genai

    from ..agente.harness import HARNESS_PADRAO, carregar_harness
    from ..agente.llm import GeminiLLM
    from ..busca.embeddings import GeminiEmbedder

    from ..agente.llm import criar_cliente_gemini

    cliente = criar_cliente_gemini(settings)
    harness = carregar_harness(HARNESS_PADRAO)
    llm = GeminiLLM(cliente, reserva=settings.modelo_reserva or None)
    embedder = GeminiEmbedder(cliente, settings.embed_model, settings.embed_dim)
    return lambda conn: Agente(llm, harness, conn, embedder, settings)


def _sse(tipo: str, dados: dict) -> str:
    return f"event: {tipo}\ndata: {json.dumps(dados, ensure_ascii=False, default=str)}\n\n"


def criar_app(settings: Settings | None = None, fabrica_agente: Callable | None = None) -> FastAPI:
    settings = settings or Settings()
    app = FastAPI(title="IA do Controle Interno — SEINFRA/Belém")
    estado = {"fabrica": fabrica_agente}

    with connect(settings.database_url) as c:
        aplicar_schema(c)

    def fabrica() -> Callable:
        if estado["fabrica"] is None:
            estado["fabrica"] = _fabrica_padrao(settings)
        return estado["fabrica"]

    def conexao() -> Iterator:
        conn = connect(settings.database_url)
        try:
            yield conn
        finally:
            conn.close()

    def usuario_atual(request: Request, conn=Depends(conexao)) -> dict:
        usuario = usuario_da_sessao(conn, request.cookies.get(COOKIE))
        if usuario is None:
            raise HTTPException(401, "Faça login.")
        return usuario

    def conversa_do_usuario(conn, usuario: dict, conversa_id: int) -> dict:
        conversa = repo.obter_conversa(conn, usuario["id"], conversa_id)
        if conversa is None:
            raise HTTPException(404, "Conversa não encontrada.")
        return conversa

    @app.get("/api/saude")
    def saude():
        return {"ok": True}

    @app.post("/api/login")
    def login(dados: Login, response: Response, conn=Depends(conexao)):
        try:
            uid = autenticar(conn, dados.email, dados.senha)
        except MuitasTentativas:
            raise HTTPException(429, "Muitas tentativas. Aguarde 15 minutos.")
        if uid is None:
            repo.registrar_auditoria(conn, None, "login_falhou", detalhe={"email": dados.email.strip().lower()})
            raise HTTPException(401, "E-mail ou senha incorretos.")
        token = abrir_sessao(conn, uid, settings.sessao_horas)
        response.set_cookie(COOKIE, token, httponly=True, samesite="lax", secure=settings.cookie_seguro,
                            max_age=settings.sessao_horas * 3600)
        repo.registrar_auditoria(conn, uid, "login_ok")
        return usuario_da_sessao(conn, token)

    @app.post("/api/logout", status_code=204)
    def logout(request: Request, response: Response, conn=Depends(conexao)):
        token = request.cookies.get(COOKIE)
        if token:
            fechar_sessao(conn, token)
        response.delete_cookie(COOKIE)
        return Response(status_code=204, headers=dict(response.headers))

    @app.get("/api/me")
    def me(usuario=Depends(usuario_atual)):
        return usuario

    @app.get("/api/conversas")
    def conversas(usuario=Depends(usuario_atual), conn=Depends(conexao)):
        return repo.listar_conversas(conn, usuario["id"])

    @app.post("/api/conversas")
    def nova_conversa(dados: NovaConversa, usuario=Depends(usuario_atual), conn=Depends(conexao)):
        return repo.criar_conversa(conn, usuario["id"], dados.titulo)

    @app.get("/api/conversas/{conversa_id}")
    def conversa(conversa_id: int, usuario=Depends(usuario_atual), conn=Depends(conexao)):
        c = conversa_do_usuario(conn, usuario, conversa_id)
        return {**c, "mensagens": repo.mensagens(conn, conversa_id)}

    @app.delete("/api/conversas/{conversa_id}", status_code=204)
    def apagar(conversa_id: int, usuario=Depends(usuario_atual), conn=Depends(conexao)):
        if not repo.apagar_conversa(conn, usuario["id"], conversa_id):
            raise HTTPException(404, "Conversa não encontrada.")
        repo.registrar_auditoria(conn, usuario["id"], "conversa_apagada", detalhe={"conversa_id": conversa_id})
        return Response(status_code=204)

    @app.post("/api/conversas/{conversa_id}/mensagens")
    def perguntar(conversa_id: int, dados: NovaMensagem, usuario=Depends(usuario_atual), conn=Depends(conexao)):
        conversa_do_usuario(conn, usuario, conversa_id)
        historico = [(m["papel"], m["conteudo"]) for m in repo.mensagens(conn, conversa_id)]
        repo.adicionar_mensagem(conn, conversa_id, "usuario", dados.texto, modo=dados.modo)
        repo.definir_titulo_se_padrao(conn, conversa_id, dados.texto)
        criar_agente = fabrica()

        def fluxo() -> Iterator[str]:
            # conexão própria: a do Depends fecha antes de a resposta em streaming terminar
            with connect(settings.database_url) as c:
                try:
                    agente = criar_agente(c)
                    for ev in agente.responder(dados.texto, historico, dados.modo):
                        if isinstance(ev, EventoFim):
                            yield from _finalizar(c, ev)
                        yield _sse(ev.tipo, asdict(ev))
                except Exception:  # noqa: BLE001 — toda resposta termina com `fim`, mesmo em falha inesperada
                    logger.exception("falha ao responder na conversa %s", conversa_id)
                    c.rollback()
                    yield _sse("erro", {"mensagem": ERRO_INTERNO, "temporario": True, "tipo": "erro"})
                    yield _sse("fim", {"resposta": "", "citacoes": [], "avisos": [], "documentos": [],
                                       "completa": False, "tipo": "fim"})

        def _finalizar(c, fim: EventoFim) -> Iterator[str]:
            if fim.completa:
                repo.adicionar_mensagem(c, conversa_id, "assistente", fim.resposta, fim.citacoes, fim.avisos, dados.modo)
            for d in fim.documentos:
                did = repo.salvar_documento(c, usuario["id"], conversa_id, d["tipo"], d["titulo"],
                                            gerar_docx(d["tipo"], d["titulo"], d["conteudo_markdown"], date.today()))
                repo.registrar_auditoria(c, usuario["id"], "documento_gerado", detalhe={"documento_id": did, "tipo": d["tipo"]})
                yield _sse("documento", {"id": did, "tipo": d["tipo"], "titulo": d["titulo"],
                                         "url": f"/api/documentos/{did}", "avisos": d.get("avisos", [])})
            repo.registrar_auditoria(
                c, usuario["id"], "pergunta", [x["norma_id"] for x in fim.citacoes if "norma_id" in x],
                {"conversa_id": conversa_id, "modo": dados.modo, "completa": fim.completa,
                 "n_citacoes": len(fim.citacoes), "n_avisos": len(fim.avisos)},
            )

        return StreamingResponse(fluxo(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.get("/api/documentos/{documento_id}")
    def documento(documento_id: int, usuario=Depends(usuario_atual), conn=Depends(conexao)):
        d = repo.obter_documento(conn, usuario["id"], documento_id)
        if d is None:
            raise HTTPException(404, "Documento não encontrado.")
        return Response(bytes(d["conteudo"]), media_type=MIME_DOCX,
                        headers={"Content-Disposition": f'attachment; filename="{d["tipo"]}-{d["id"]}.docx"'})

    @app.get("/api/normas")
    def normas(orgao: str | None = None, usuario=Depends(usuario_atual), conn=Depends(conexao)):
        return listar_normas(conn, orgao)

    @app.get("/api/normas/{norma_id}/dispositivos/{artigo}")
    def dispositivo(norma_id: str, artigo: str, usuario=Depends(usuario_atual), conn=Depends(conexao)):
        partes = ler_dispositivo(conn, norma_id, artigo)
        if not partes:
            raise HTTPException(404, "Dispositivo não encontrado.")
        return [asdict(p) for p in partes]

    return app


def _app_padrao() -> FastAPI:
    return criar_app()


def __getattr__(nome: str):  # `uvicorn seinfra.web.app:app` cria a aplicação só quando for usada
    if nome == "app":
        return _app_padrao()
    raise AttributeError(nome)
