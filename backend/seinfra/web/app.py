"""API FastAPI da IA do Controle Interno: login, conversas com respostas em SSE, normas, documentos e auditoria."""

import hashlib
import json
import logging
from contextlib import asynccontextmanager
from collections.abc import Callable, Iterator
from dataclasses import asdict
from datetime import date
from typing import Literal

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, field_validator

from ..agente.agente import Agente, EventoFim
from ..agente.documento import gerar_docx
from ..busca.hibrida import ler_dispositivo, listar_dispositivos, listar_normas, obter_norma
from ..config import Settings
from ..processos.indice import ler_paginas
from ..db.conn import aplicar_schema, connect
from . import repositorio as repo
from . import usuarios as us
from .auth import MuitasTentativas, abrir_sessao, autenticar, criar_usuario, fechar_sessao, usuario_da_sessao

logger = logging.getLogger(__name__)
COOKIE = "seinfra_sessao"
ERRO_INTERNO = "Erro interno ao gerar a resposta. Tente de novo."
MIME_DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


class Login(BaseModel):
    email: str
    senha: str


class NovoUsuario(BaseModel):
    email: str
    nome: str
    senha: str
    admin: bool = False


class AlterarUsuario(BaseModel):
    admin: bool | None = None
    ativo: bool | None = None


class NovaSenha(BaseModel):
    senha: str


class TrocaPropriaSenha(BaseModel):
    atual: str
    nova: str


ERRO_PROPRIA_CONTA = "Você não pode alterar a sua própria conta aqui."
ERRO_ULTIMO_ADMIN = "O sistema precisa de pelo menos um administrador ativo."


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
    from ..agente.harness import HARNESS_PADRAO, carregar_harness
    from ..agente.llm import criar_cliente_gemini
    from ..agente.provedores import criar_provedores
    from ..busca.identidade import criar_embedder

    cliente = criar_cliente_gemini(settings)
    principal, reserva = criar_provedores(settings, cliente_gemini=cliente)
    harness = carregar_harness(HARNESS_PADRAO)
    embedder = criar_embedder(settings, cliente_gemini=cliente)
    return lambda conn: Agente(principal, harness, conn, embedder, settings, reserva=reserva)


def _processador_padrao(settings: Settings):
    from ..agente.llm import criar_cliente_gemini
    from ..agente.provedores import criar_provedores
    from ..busca.identidade import criar_embedder
    from ..ocr import criar_ocr
    from ..processos.processador import Processador

    cliente = criar_cliente_gemini(settings)
    principal, _ = criar_provedores(settings, cliente_gemini=cliente)  # o sumário das peças usa o provedor da conversa
    return Processador(lambda: connect(settings.database_url), settings, lambda: criar_ocr(settings, cliente),
                       criar_embedder(settings, cliente_gemini=cliente),
                       principal.llm, principal.modelo_consulta)


def _fila_normas_padrao(settings: Settings):
    from ..admin.normas import FilaNormas
    from ..agente.llm import criar_cliente_gemini
    from ..busca.embeddings import CacheEmbedder
    from ..busca.identidade import criar_embedder, identidade_embeddings
    from ..config import RAIZ_REPO
    from ..ocr import criar_ocr

    cliente = criar_cliente_gemini(settings)
    # mesmo cache do `seinfra-corpus indexar` (volume embeddings na VM), com o embedder configurado
    embedder = CacheEmbedder(criar_embedder(settings, cliente_gemini=cliente),
                             RAIZ_REPO / "corpus" / "_embeddings" / identidade_embeddings(settings).pasta_cache)
    return FilaNormas(lambda: connect(settings.database_url), settings.uploads_dir,
                      lambda: criar_ocr(settings, cliente), embedder)


def _sse(tipo: str, dados: dict) -> str:
    return f"event: {tipo}\ndata: {json.dumps(dados, ensure_ascii=False, default=str)}\n\n"


def criar_app(settings: Settings | None = None, fabrica_agente: Callable | None = None, processador=None,
              fila_normas=None) -> FastAPI:
    settings = settings or Settings()
    if fabrica_agente is None:  # montagem real: sem a chave do provedor escolhido a aplicação não sobe
        from ..agente.provedores import validar_chaves

        validar_chaves(settings)
    estado = {"fabrica": fabrica_agente, "processador": processador, "iniciado": False,
              "fila_normas": fila_normas, "fila_iniciada": False}

    def obter_processador():
        if estado["processador"] is None:
            estado["processador"] = _processador_padrao(settings)
        if not estado["iniciado"]:
            estado["processador"].iniciar()
            estado["iniciado"] = True
        return estado["processador"]

    def obter_fila_normas():
        if estado["fila_normas"] is None:
            estado["fila_normas"] = _fila_normas_padrao(settings)
        if not estado["fila_iniciada"]:
            estado["fila_normas"].iniciar()
            estado["fila_iniciada"] = True
        return estado["fila_normas"]

    @asynccontextmanager
    async def ciclo_de_vida(_app):
        obter_processador()  # retoma documentos que ficaram pela metade
        obter_fila_normas()  # e normas em conversão ou indexação
        yield
        if estado["iniciado"]:
            estado["processador"].parar()
        if estado["fila_iniciada"]:
            estado["fila_normas"].parar()

    app = FastAPI(title="IA do Controle Interno — SEINFRA/Belém", lifespan=ciclo_de_vida)

    with connect(settings.database_url) as c:
        aplicar_schema(c)
        if fabrica_agente is None:  # montagem real: o modelo de embeddings indexado tem de ser o configurado
            from ..busca.identidade import conferir_identidade, identidade_embeddings

            conferir_identidade(c, identidade_embeddings(settings))  # IdentidadeDiferente impede a subida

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

    def admin_atual(usuario=Depends(usuario_atual)) -> dict:
        if not usuario["admin"]:
            raise HTTPException(403, "Só administradores podem fazer isso.")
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

    @app.post("/api/me/senha", status_code=204)
    def trocar_minha_senha(dados: TrocaPropriaSenha, request: Request, usuario=Depends(usuario_atual),
                           conn=Depends(conexao)):
        try:
            us.trocar_propria_senha(conn, usuario["id"], dados.atual, dados.nova, request.cookies.get(COOKIE))
        except us.SenhaAtualErrada:
            raise HTTPException(422, "A senha atual não confere.")
        except ValueError as e:
            raise HTTPException(422, str(e))
        repo.registrar_auditoria(conn, usuario["id"], "senha_propria_trocada")
        return Response(status_code=204)

    @app.get("/api/admin/usuarios")
    def admin_usuarios(admin=Depends(admin_atual), conn=Depends(conexao)):
        return us.listar(conn)

    @app.post("/api/admin/usuarios", status_code=201)
    def admin_criar_usuario(dados: NovoUsuario, admin=Depends(admin_atual), conn=Depends(conexao)):
        try:
            uid = criar_usuario(conn, dados.email, dados.nome, dados.senha, admin=dados.admin)
        except ValueError as e:
            raise HTTPException(422, str(e))
        repo.registrar_auditoria(conn, admin["id"], "usuario_criado", detalhe={"alvo_id": uid, "admin": dados.admin})
        return us.obter(conn, uid)

    @app.patch("/api/admin/usuarios/{usuario_id}")
    def admin_alterar_usuario(usuario_id: int, dados: AlterarUsuario, admin=Depends(admin_atual),
                              conn=Depends(conexao)):
        try:
            alterado = us.alterar(conn, admin["id"], usuario_id, admin=dados.admin, ativo=dados.ativo)
        except us.UsuarioInexistente:
            raise HTTPException(404, "Usuário não encontrado.")
        except us.ProprioUsuario:
            raise HTTPException(409, ERRO_PROPRIA_CONTA)
        except us.UltimoAdmin:
            raise HTTPException(409, ERRO_ULTIMO_ADMIN)
        campos = {k: v for k, v in dados.model_dump().items() if v is not None}
        repo.registrar_auditoria(conn, admin["id"], "usuario_alterado", detalhe={"alvo_id": usuario_id, "campos": campos})
        return alterado

    @app.post("/api/admin/usuarios/{usuario_id}/senha", status_code=204)
    def admin_trocar_senha(usuario_id: int, dados: NovaSenha, admin=Depends(admin_atual), conn=Depends(conexao)):
        try:
            us.trocar_senha(conn, usuario_id, dados.senha)
        except us.UsuarioInexistente:
            raise HTTPException(404, "Usuário não encontrado.")
        except ValueError as e:
            raise HTTPException(422, str(e))
        repo.registrar_auditoria(conn, admin["id"], "senha_trocada", detalhe={"alvo_id": usuario_id})
        return Response(status_code=204)

    # ---- normas enviadas pela administração ----
    def norma_enviada(conn, norma_id: str) -> dict:
        linha = conn.execute("SELECT * FROM normas_enviadas WHERE id = %s", (norma_id,)).fetchone()
        if linha is None:
            raise HTTPException(404, "Norma não encontrada.")
        return linha

    @app.get("/api/admin/normas/sugerir-id")
    def admin_sugerir_id(tipo: str = "", numero: str = "", ano: int = 0, admin=Depends(admin_atual)):
        from ..admin.normas import id_sugerido

        return {"id": id_sugerido(tipo, numero, ano)}

    @app.get("/api/admin/normas")
    def admin_normas(admin=Depends(admin_atual), conn=Depends(conexao)):
        return conn.execute("""SELECT id, ficha->>'titulo' AS titulo, ficha->>'orgao' AS orgao, status, erro,
                                      criado_em, atualizado_em
                               FROM normas_enviadas ORDER BY criado_em DESC""").fetchall()

    @app.post("/api/admin/normas", status_code=201)
    def admin_enviar_norma(arquivo: UploadFile = File(...), ficha: str = Form(...), admin=Depends(admin_atual),
                           conn=Depends(conexao)):
        from pydantic import ValidationError

        from ..admin.normas import FichaNorma, IdEmUso, registrar
        from ..processos.extracao import ArquivoInvalido, validar_arquivo

        limite = settings.max_upload_mb * 2**20
        conteudo = arquivo.file.read(limite + 1)  # nunca lê mais que o limite na memória
        if len(conteudo) > limite:
            raise HTTPException(413, f"O arquivo passa do limite de {settings.max_upload_mb} MB.")
        try:
            dados = FichaNorma.model_validate_json(ficha)
        except ValidationError:
            raise HTTPException(422, "Confira os campos da ficha.")
        nome = (arquivo.filename or "norma.pdf").strip()[:200]
        try:
            tipo, _ = validar_arquivo(conteudo, nome, limite, settings.max_paginas)
        except ArquivoInvalido as e:
            raise HTTPException(422, str(e))
        if tipo != "pdf":
            raise HTTPException(422, "Envie a norma em PDF.")
        try:
            linha = registrar(conn, dados, conteudo, nome, admin["id"], settings.uploads_dir)
        except IdEmUso:
            raise HTTPException(409, "Já existe uma norma com este identificador.")
        except OSError:
            raise HTTPException(500, "Não foi possível guardar o arquivo. Tente de novo.")
        repo.registrar_auditoria(conn, admin["id"], "norma_enviada", detalhe={"norma_id": dados.id})
        obter_fila_normas().enfileirar(dados.id)
        return linha

    @app.get("/api/admin/normas/{norma_id}")
    def admin_norma(norma_id: str, admin=Depends(admin_atual), conn=Depends(conexao)):
        linha = norma_enviada(conn, norma_id)
        return {k: v for k, v in linha.items() if k != "markdown"}

    @app.post("/api/admin/normas/{norma_id}/aprovar", status_code=202)
    def admin_aprovar_norma(norma_id: str, admin=Depends(admin_atual), conn=Depends(conexao)):
        from ..admin.normas import EstadoInvalido, SemArtigos, aprovar

        norma_enviada(conn, norma_id)
        try:
            aprovar(conn, norma_id)
        except SemArtigos:
            raise HTTPException(409, "A conversão não encontrou artigos; descarte e envie de novo (talvez com OCR).")
        except EstadoInvalido:
            raise HTTPException(409, "Esta norma não pode ser aprovada agora.")
        repo.registrar_auditoria(conn, admin["id"], "norma_aprovada", detalhe={"norma_id": norma_id})
        obter_fila_normas().enfileirar(norma_id)
        return {"ok": True}

    @app.delete("/api/admin/normas/{norma_id}", status_code=204)
    def admin_descartar_norma(norma_id: str, admin=Depends(admin_atual), conn=Depends(conexao)):
        from ..admin.normas import EstadoInvalido, descartar

        norma_enviada(conn, norma_id)
        try:
            descartar(conn, norma_id, settings.uploads_dir)
        except EstadoInvalido:
            raise HTTPException(409, "Uma norma aprovada não pode ser descartada.")
        repo.registrar_auditoria(conn, admin["id"], "norma_descartada", detalhe={"norma_id": norma_id})
        return Response(status_code=204)

    @app.get("/api/admin/normas/{norma_id}/markdown")
    def admin_norma_markdown(norma_id: str, admin=Depends(admin_atual), conn=Depends(conexao)):
        from ..admin.normas import markdown_completo

        linha = norma_enviada(conn, norma_id)
        if not linha["markdown"]:
            raise HTTPException(409, "A conversão ainda não terminou.")
        return Response(markdown_completo(linha), media_type="text/markdown; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{norma_id}.md"'})

    @app.get("/api/normas/{norma_id}/original")
    def norma_original(norma_id: str, usuario=Depends(usuario_atual), conn=Depends(conexao)):
        import re

        from ..corpus.modelos import SLUG

        aprovada = re.fullmatch(SLUG.strip("^$"), norma_id) and conn.execute(
            "SELECT 1 FROM normas_enviadas WHERE id = %s AND status = 'aprovada'", (norma_id,)).fetchone()
        arquivo = settings.uploads_dir / "normas" / f"{norma_id}.pdf"
        if not aprovada or not arquivo.is_file():
            raise HTTPException(404, "Original não encontrado.")
        return Response(arquivo.read_bytes(), media_type="application/pdf",
                        headers={"Content-Disposition": f'inline; filename="{norma_id}.pdf"'})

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
        conversa_do_usuario(conn, usuario, conversa_id)
        apagados = repo.apagar_documentos_da_conversa(conn, usuario["id"], conversa_id)  # LGPD: anexos vão junto
        for d in apagados:
            (settings.uploads_dir / f"{d['id']}.{d['tipo']}").unlink(missing_ok=True)
        if not repo.apagar_conversa(conn, usuario["id"], conversa_id):
            raise HTTPException(404, "Conversa não encontrada.")
        repo.registrar_auditoria(conn, usuario["id"], "conversa_apagada",
                                 detalhe={"conversa_id": conversa_id, "documentos_apagados": [d["id"] for d in apagados]})
        return Response(status_code=204)

    @app.post("/api/conversas/{conversa_id}/mensagens")
    def perguntar(conversa_id: int, dados: NovaMensagem, usuario=Depends(usuario_atual), conn=Depends(conexao)):
        conversa_do_usuario(conn, usuario, conversa_id)
        historico = [(m["papel"], m["conteudo"]) for m in repo.mensagens(conn, conversa_id)]
        documentos = repo.documentos_da_conversa(conn, usuario["id"], conversa_id)
        repo.adicionar_mensagem(conn, conversa_id, "usuario", dados.texto, modo=dados.modo)
        repo.definir_titulo_se_padrao(conn, conversa_id, dados.texto)
        criar_agente = fabrica()

        def fluxo() -> Iterator[str]:
            # conexão própria: a do Depends fecha antes de a resposta em streaming terminar
            with connect(settings.database_url) as c:
                try:
                    agente = criar_agente(c)
                    for ev in agente.responder(dados.texto, historico, dados.modo, documentos=documentos):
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
                 "n_citacoes": len(fim.citacoes), "n_avisos": len(fim.avisos),
                 "provedor": fim.provedor, "modelo": fim.modelo},
            )

        return StreamingResponse(fluxo(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    # ---- processos enviados ----
    def documento_do_usuario(conn, usuario: dict, documento_id: int) -> dict:
        d = repo.obter_documento_enviado(conn, usuario["id"], documento_id)
        if d is None:
            raise HTTPException(404, "Documento não encontrado.")
        return d

    @app.post("/api/conversas/{conversa_id}/documentos", status_code=201)
    def enviar_documento(conversa_id: int, arquivo: UploadFile = File(...), usuario=Depends(usuario_atual), conn=Depends(conexao)):
        from ..processos.extracao import ArquivoInvalido, validar_arquivo

        conversa_do_usuario(conn, usuario, conversa_id)
        limite = settings.max_upload_mb * 2**20
        conteudo = arquivo.file.read(limite + 1)  # nunca lê mais que o limite na memória
        if len(conteudo) > limite:
            raise HTTPException(413, f"O arquivo passa do limite de {settings.max_upload_mb} MB.")
        nome = (arquivo.filename or "documento").strip()[:200]
        try:
            tipo, paginas = validar_arquivo(conteudo, nome, limite, settings.max_paginas)
        except ArquivoInvalido as e:
            raise HTTPException(422, str(e))
        doc = repo.criar_documento_enviado(conn, usuario["id"], conversa_id, nome, tipo, len(conteudo),
                                           hashlib.sha256(conteudo).hexdigest(), paginas, settings.retencao_dias)
        destino = settings.uploads_dir / f"{doc['id']}.{tipo}"
        try:
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_bytes(conteudo)
        except OSError:
            repo.apagar_documento_enviado(conn, usuario["id"], doc["id"])
            raise HTTPException(500, "Não foi possível guardar o arquivo. Tente de novo.")
        repo.registrar_auditoria(conn, usuario["id"], "documento_enviado",
                                 detalhe={"documento_id": doc["id"], "tipo": tipo, "paginas": paginas})
        obter_processador().enfileirar(doc["id"])
        return doc

    @app.get("/api/conversas/{conversa_id}/documentos")
    def documentos_conversa(conversa_id: int, usuario=Depends(usuario_atual), conn=Depends(conexao)):
        conversa_do_usuario(conn, usuario, conversa_id)
        return repo.documentos_da_conversa(conn, usuario["id"], conversa_id)

    @app.get("/api/documentos-enviados/{documento_id}")
    def documento_enviado(documento_id: int, usuario=Depends(usuario_atual), conn=Depends(conexao)):
        return documento_do_usuario(conn, usuario, documento_id)

    @app.delete("/api/documentos-enviados/{documento_id}", status_code=204)
    def apagar_documento(documento_id: int, usuario=Depends(usuario_atual), conn=Depends(conexao)):
        d = repo.apagar_documento_enviado(conn, usuario["id"], documento_id)
        if d is None:
            raise HTTPException(404, "Documento não encontrado.")
        (settings.uploads_dir / f"{d['id']}.{d['tipo']}").unlink(missing_ok=True)
        repo.registrar_auditoria(conn, usuario["id"], "documento_apagado", detalhe={"documento_id": documento_id})
        return Response(status_code=204)

    @app.post("/api/documentos-enviados/{documento_id}/reprocessar", status_code=202)
    def reprocessar(documento_id: int, usuario=Depends(usuario_atual), conn=Depends(conexao)):
        d = documento_do_usuario(conn, usuario, documento_id)
        if d["status"] not in ("parcial", "erro"):
            raise HTTPException(409, "O documento não precisa de reprocessamento.")
        obter_processador().enfileirar_reprocessamento(documento_id)
        return {"ok": True}

    @app.get("/api/documentos-enviados/{documento_id}/paginas/{numero}")
    def pagina_documento(documento_id: int, numero: int, usuario=Depends(usuario_atual), conn=Depends(conexao)):
        d = documento_do_usuario(conn, usuario, documento_id)
        if d["status"] == "expirado":
            raise HTTPException(410, "O documento expirou e foi apagado.")
        paginas = ler_paginas(conn, documento_id, numero, numero)
        if not paginas:
            raise HTTPException(404, "Página não encontrada.")
        p = paginas[0]
        return {"documento_id": documento_id, "numero": p.numero, "texto": p.texto, "origem": p.origem}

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

    @app.get("/api/normas/{norma_id}")
    def norma(norma_id: str, usuario=Depends(usuario_atual), conn=Depends(conexao)):
        n = obter_norma(conn, norma_id)
        if n is None:
            raise HTTPException(404, "Norma não encontrada.")
        return {**n, "dispositivos": listar_dispositivos(conn, norma_id)}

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
