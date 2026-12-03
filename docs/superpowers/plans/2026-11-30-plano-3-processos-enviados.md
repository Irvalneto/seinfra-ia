# Plano 3 — Processos Enviados — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** O servidor anexa um processo (PDF digital, escaneado ou misto, de 12 a 1.000+ páginas, ou DOCX) a uma conversa; o sistema extrai o texto página a página (OCR nas escaneadas), indexa, monta o sumário das peças e o agente passa a buscar, ler e citar "fls./pág. N" do processo — com a mesma verificação determinística do Plano 2.

**Architecture:** Arquivo salvo em disco, metadados e texto por página no Postgres. Um processador em segundo plano (uma thread, fila no banco) extrai e indexa as páginas em lotes, gravando o progresso a cada lote; retoma o que ficou pela metade quando a API reinicia. OCR: Gemini por padrão, com Tesseract local como reserva quando a cota do Gemini acaba. Busca no processo = busca híbrida por página (texto sempre; embeddings quando houver cota). O agente ganha ferramentas sobre os documentos da conversa e a verificação passa a cobrir páginas citadas.

**Tech Stack:** Python 3.12, PyMuPDF (texto, imagens, renderização), Tesseract 5 (`tesseract-ocr-por`, via subprocess), google-genai, python-docx, FastAPI (`UploadFile`, `python-multipart`), Postgres (tsvector + pgvector).

**Spec:** `docs/superpowers/specs/2026-11-28-ia-controle-interno-seinfra-design.md` (seções 3, 6.4, 6.5, 6.7, 7)

## Global Constraints

- Português do Brasil em tudo voltado ao usuário.
- Tipos aceitos: PDF (`%PDF` no início) e DOCX (zip com `word/document.xml`). Tamanho máximo `SEINFRA_MAX_UPLOAD_MB` (padrão 200); máximo de páginas `SEINFRA_MAX_PAGINAS` (padrão 2.000).
- Arquivos em `SEINFRA_UPLOADS_DIR` (padrão `<repo>/dados/uploads`, fora do git), nome no disco = `<documento_id>.<ext>`; nunca o nome enviado pelo usuário.
- Retenção: documentos enviados expiram em `SEINFRA_RETENCAO_DIAS` (padrão 90) — arquivo, páginas e índice apagados; a conversa e as mensagens ficam (spec 7).
- Página "sem texto" = menos de 50 caracteres não brancos **ou** imagem cobrindo ≥ 50 % da página com menos de 300 caracteres de texto (cabeçalho digital sobre página escaneada).
- OCR: `SEINFRA_OCR` = `gemini` (padrão) ou `tesseract`; com `gemini`, cota esgotada/erro de cota → Tesseract (se instalado); sem nenhum OCR disponível, a página fica `pendente_ocr` e o documento fica `parcial`.
- DOCX não tem páginas: o texto é dividido em **trechos** de até 3.000 caracteres nos limites de parágrafo; o agente cita "trecho N".
- Auditoria sem conteúdo: `documento_enviado`, `documento_processado`, `documento_apagado`, `documento_expirado` (detalhe: id, páginas, status).
- Testes sem rede: OCR, embeddings e LLM falsos; Tesseract real só em teste marcado `@pytest.mark.tesseract` (pulado se o binário não existir).

## Review Focus

1. **Página escaneada com cabeçalho digital** (texto curto sobre imagem) não pode pular o OCR. Teste na Task 2.
2. **Cota do OCR Gemini acaba no meio** de um processo grande → segue com Tesseract; sem Tesseract, páginas `pendente_ocr`, documento `parcial`, e `reprocessar` retoma só o que falta. Testes nas Tasks 2 e 4.
3. **Upload inválido** (PDF corrompido, criptografado, arquivo renomeado, acima do limite, zero páginas) → 4xx com mensagem clara, nada gravado em disco nem na fila. Teste na Task 6.
4. **Página citada que não foi lida** ("fls. 230", "pág. 12", "folha 7") → aviso "Página N do processo citada sem ter sido lida". Teste na Task 5.
5. **Documento de outro usuário ou expirado** → 404; após a expiração a conversa continua e a ferramenta responde que o documento expirou. Testes nas Tasks 6 e 7.

---

## File Structure

```
backend/seinfra/
  config.py                         # + uploads_dir, max_upload_mb, max_paginas, retencao_dias, ocr
  db/schema.sql                     # + documentos_enviados, paginas_documento
  ocr.py                            # + TesseractOcr, OcrComReserva, erro de cota no GeminiOcr
  processos/
    __init__.py
    extracao.py                     # validar_arquivo(), extrair_paginas()
    indice.py                       # gravar_paginas(), buscar_no_processo(), ler_paginas()
    sumario.py                      # gerar_sumario()
    processador.py                  # Processador (fila no banco, thread, retomada)
    retencao.py                     # apagar_expirados()
  agente/
    ferramentas.py                  # + ferramentas de processo; ContextoFerramentas.documentos_conversa
    agente.py                       # + verificação de páginas citadas; documentos no prompt
  web/app.py, web/repositorio.py    # + upload, status, listar, apagar, reprocessar; processador no ciclo de vida
  admin_cli.py                      # + limpar-expirados
harness/skills/analise-documento/SKILL.md, harness/tool_descriptions/tool_guidance.md  # atualizados
backend/tests/                      # test_extracao.py, test_ocr.py, test_indice_processo.py, test_processador.py,
                                    # test_sumario.py, test_ferramentas_processo.py, test_api_documentos.py, test_retencao.py
```

---

### Task 1: Configuração e schema dos documentos enviados

**Files:** Modify `backend/seinfra/config.py`, `backend/seinfra/db/schema.sql`, `backend/tests/conftest.py`, `backend/pyproject.toml` (+ `python-multipart`), `.gitignore` (+ `/dados/`). Test: `backend/tests/test_db.py`.

**Interfaces — Produces:**
- `Settings.uploads_dir: Path` (`SEINFRA_UPLOADS_DIR`), `max_upload_mb: int = 200`, `max_paginas: int = 2000`, `retencao_dias: int = 90`, `ocr: Literal["gemini","tesseract"] = "gemini"`.
- `documentos_enviados(id bigserial pk, usuario_id bigint references usuarios on delete cascade, conversa_id bigint references conversas on delete set null, nome_original text not null, tipo text not null check (tipo in ('pdf','docx')), tamanho_bytes bigint not null, sha256 text not null, paginas_total int not null default 0, paginas_processadas int not null default 0, status text not null default 'recebido' check (status in ('recebido','processando','pronto','parcial','erro','expirado')), erro text, sumario jsonb, criado_em timestamptz default now(), expira_em timestamptz not null)`.
- `paginas_documento(documento_id bigint references documentos_enviados on delete cascade, numero int not null, texto text not null, origem text not null check (origem in ('texto','ocr_gemini','ocr_tesseract','pendente_ocr','vazia')), tsv tsvector generated always as (to_tsvector('portuguese', f_normalizar(texto))) stored, embedding vector(768), primary key (documento_id, numero))` + índices GIN (tsv) e (documento_id).

- [ ] **Step 1: Teste que falha** — `test_schema_documentos_enviados(db)`: tabelas existem; `status='invalido'` → `CheckViolation`; `Settings().retencao_dias == 90 and Settings().ocr == "gemini"`.
- [ ] **Step 2–4:** rodar → FAIL; implementar (TRUNCATE das novas tabelas no conftest); suíte inteira → PASS.
- [ ] **Step 5: Commit** `feat(processos): configuração e schema dos documentos enviados`

---

### Task 2: Validação, extração de páginas e OCR com reserva

**Files:** Create `backend/seinfra/processos/__init__.py`, `backend/seinfra/processos/extracao.py`; Modify `backend/seinfra/ocr.py`. Test: `backend/tests/test_extracao.py`, `backend/tests/test_ocr.py` (PDFs gerados com PyMuPDF em `tests/pdfs.py`, que já existe).

**Interfaces — Produces:**
- `class ArquivoInvalido(ValueError)` (mensagem em português).
- `validar_arquivo(conteudo: bytes, nome: str, max_bytes: int, max_paginas: int) -> tuple[Literal["pdf","docx"], int]` — devolve tipo e nº de páginas/trechos; recusa: vazio, acima do limite (`"O arquivo tem X MB; o limite é Y MB."`), tipo não suportado (`"Envie um PDF ou DOCX."`), PDF corrompido (`"Não foi possível abrir o PDF: arquivo corrompido."`), PDF criptografado (`"O PDF está protegido por senha."`), 0 páginas, páginas > limite.
- `@dataclass Pagina(numero: int, texto: str, origem: str)` (origens do schema).
- `pagina_precisa_ocr(pagina_pymupdf) -> bool` — regra dos Global Constraints (área de imagens via `page.get_image_info()`/`get_images` + `get_image_rects`).
- `extrair_paginas(conteudo: bytes, tipo: str, ocr: Ocr | None, inicio: int = 1) -> Iterator[Pagina]` — PDF: texto com `page.get_text("text", sort=True)`; se precisa de OCR, renderiza a 200 dpi e chama `ocr.texto_da_pagina(png)`; sem OCR disponível → `Pagina(n, "", "pendente_ocr")`; página sem texto e sem imagem → `"vazia"`. DOCX: trechos de até 3.000 caracteres nos limites de parágrafo, `origem="texto"`. `inicio` permite retomar (páginas anteriores não são lidas).
- Em `ocr.py`: `class CotaOcrEsgotada(Exception)`; `GeminiOcr.texto_da_pagina` levanta `CotaOcrEsgotada` em 429; `class TesseractOcr` (`disponivel() -> bool` via `shutil.which("tesseract")`; `texto_da_pagina(png)` roda `tesseract stdin stdout -l por --psm 3` com timeout 120 s); `class OcrComReserva(principal, reserva)` — usa o principal até a 1ª `CotaOcrEsgotada`, depois só o reserva; depois de cada `texto_da_pagina`, o atributo `ultimo_motor: Literal["gemini","tesseract"]` diz qual motor leu a página (vira a `origem` `ocr_gemini`/`ocr_tesseract`). `GeminiOcr` e `TesseractOcr` também expõem `ultimo_motor` fixo.
- `criar_ocr(settings, cliente_gemini) -> Ocr | None` — `gemini` → `OcrComReserva(GeminiOcr, TesseractOcr)` (reserva só se disponível); `tesseract` → `TesseractOcr` se disponível; nada disponível → `None`.

- [ ] **Step 1: Testes que falham**

```python
def test_valida_pdf_e_conta_paginas(): assert validar_arquivo(pdf_com_textos(["a"*80]*3), "p.pdf", 10**7, 2000) == ("pdf", 3)
@pytest.mark.parametrize("conteudo,trecho", [(b"", "vazio"), (b"PK\x03\x04lixo", "PDF ou DOCX"), (b"%PDF-1.4 quebrado", "corrompido")])
def test_recusa_arquivos_invalidos(conteudo, trecho): ...  # ArquivoInvalido com trecho na mensagem
def test_recusa_pdf_com_senha(): ...   # doc.save(..., encryption=fitz.PDF_ENCRYPT_AES_256, user_pw="x")
def test_recusa_acima_do_limite_de_tamanho_e_de_paginas(): ...
def test_docx_vira_trechos_de_ate_3000(): ...  # docx com 10 parágrafos de 1.000 → 4 trechos, nenhum > 3000
def test_pagina_digital_nao_usa_ocr(): ...  # origem "texto"
def test_pagina_escaneada_usa_ocr(): ...  # pdf_sem_texto() + OcrFalso → origem "ocr_gemini", texto do OCR
def test_cabecalho_digital_sobre_imagem_usa_ocr():  # Review Focus 1
    # página com imagem 500x700 e um cabeçalho "DIÁRIO OFICIAL ... 2025" (~80 caracteres) → pagina_precisa_ocr == True
def test_sem_ocr_pagina_fica_pendente(): ...  # ocr=None → origem "pendente_ocr"
def test_retomar_a_partir_da_pagina_3(): ...  # inicio=3 → só páginas 3..n
# test_ocr.py
def test_ocr_com_reserva_troca_apos_cota(): ...  # principal levanta CotaOcrEsgotada na 2ª página → 2ª e 3ª pelo reserva; ultimo_motor == "tesseract"
def test_gemini_ocr_429_vira_cota_esgotada(): ...
@pytest.mark.tesseract
def test_tesseract_le_pagina_renderizada(): ...  # PDF com "CONTRATO Nº 12/2025" renderizado como imagem → texto contém "CONTRATO"
```
- [ ] **Step 2–4:** rodar → FAIL; implementar; rodar → PASS (o teste `tesseract` roda aqui; o binário está instalado).
- [ ] **Step 5: Commit** `feat(processos): validação, extração de páginas e OCR com reserva`

---

### Task 3: Índice e busca por página

**Files:** Create `backend/seinfra/processos/indice.py`. Test: `backend/tests/test_indice_processo.py`.

**Interfaces — Consumes:** `Pagina` (Task 2); `Embedder`, `CotaDiariaEsgotada` (Plano 1); `preparar_consulta_textual`, `RRF_K` (Plano 1, `busca.hibrida`).
**Produces:**
- `gravar_paginas(conn, documento_id: int, paginas: list[Pagina], embedder: Embedder | None) -> bool` — upsert por `(documento_id, numero)`; tenta embeddings do lote (texto `f"pág. {numero}\n{texto}"`); `CotaDiariaEsgotada`/qualquer erro do embedder → grava sem embedding e devolve `False` (sem embedding); páginas `pendente_ocr`/`vazia` nunca vão ao embedder.
- `@dataclass TrechoProcesso(documento_id, numero, texto, origem, score)`.
- `buscar_no_processo(conn, embedder, documento_id: int, consulta: str, k: int = 6) -> list[TrechoProcesso]` — RRF de texto (`ts_rank(tsv, q, 1)` com `f_normalizar`) e vetor (só páginas com embedding; consulta sem embedding → só texto); referência explícita a página na consulta ("fls. 23", "página 23", "pág. 23") devolve essa página primeiro.
- `ler_paginas(conn, documento_id: int, inicio: int, fim: int) -> list[TrechoProcesso]` — no máximo 10 páginas por chamada (`ValueError` em português acima disso).

- [ ] **Step 1: Testes que falham** — `test_busca_encontra_pagina_por_texto(db)` (documento de 5 páginas, "termo aditivo" só na pág. 4 → `[0].numero == 4`); `test_referencia_a_folha_vem_primeiro(db)`; `test_sem_embedding_busca_so_texto(db)` (embedder que levanta `CotaDiariaEsgotada` → `gravar_paginas` devolve `False` e a busca funciona); `test_ler_paginas_limita_a_10(db)`; `test_pendente_nao_vai_ao_embedder(db)`; `test_regravar_pagina_substitui(db)`.
- [ ] **Step 2–4:** rodar → FAIL; implementar; rodar → PASS.
- [ ] **Step 5: Commit** `feat(processos): índice e busca por página`

---

### Task 4: Processador em segundo plano e sumário do processo

**Files:** Create `backend/seinfra/processos/sumario.py`, `backend/seinfra/processos/processador.py`. Test: `backend/tests/test_sumario.py`, `backend/tests/test_processador.py`.

**Interfaces — Consumes:** Tasks 2–3; `ModeloLLM`, `ErroModelo` (Plano 2).
**Produces:**
- `gerar_sumario(llm: ModeloLLM, modelo: str, paginas: list[tuple[int, str]]) -> list[dict]` — monta um índice com os primeiros 400 caracteres de cada página (cortando o total em 400 mil caracteres) e pede ao modelo um JSON `[{"peca": str, "paginas": "inicio-fim", "observacao": str}]` (tipos de peça: edital, contrato, termo aditivo, apostilamento, medição, nota de empenho, ART/RRT, publicação, parecer jurídico, projeto básico, planilha orçamentária, outros); valida o JSON (lista, campos, páginas dentro do documento) e descarta itens inválidos; JSON ilegível → `[]`.
- `class Processador`: `__init__(fabrica_conexao: Callable[[], Connection], settings, ocr_factory, embedder, llm, modelo_sumario)`; `iniciar()` (thread daemon; ao iniciar, retoma documentos `recebido`/`processando`); `enfileirar(documento_id)`; `processar(documento_id)` (síncrono, usado pela thread e pelos testes); `parar()`.
  - Fluxo de `processar`: status `processando` → `extrair_paginas(inicio=paginas_processadas+1)` em lotes de 20 → `gravar_paginas` → `paginas_processadas` atualizado a cada lote (commit) → ao fim: `parcial` se houver `pendente_ocr`, senão `pronto`; gera sumário (falha do modelo → `sumario = null`, não muda o status); auditoria `documento_processado`. Exceção inesperada → `erro` com mensagem curta em português; arquivo ausente → `erro "Arquivo do documento não encontrado."`.
  - `reprocessar_pendentes(documento_id)`: refaz só as páginas `pendente_ocr`.

- [ ] **Step 1: Testes que falham**
  - `test_sumario_valida_json(db)`: `ModeloFalso` devolve JSON com um item com páginas fora do documento → descartado; resposta não-JSON → `[]`.
  - `test_processa_pdf_misto(db, tmp_path)`: 3 páginas digitais + 2 escaneadas, OCR falso → `pronto`, 5 páginas, origens corretas, sumário gravado, auditoria `documento_processado`.
  - `test_progresso_gravado_por_lote_e_retomada(db, tmp_path)`: 45 páginas; OCR/extração interrompida por exceção na página 30 → `paginas_processadas == 20`, status `erro`; `processar` de novo retoma da 21 e termina `pronto` sem reler 1–20.
  - `test_sem_ocr_fica_parcial_e_reprocessa(db, tmp_path)` (Review Focus 2): sem OCR → `parcial` com páginas `pendente_ocr`; com OCR, `reprocessar_pendentes` → `pronto`.
  - `test_falha_no_sumario_nao_impede_pronto(db, tmp_path)`.
  - `test_thread_processa_fila(db, tmp_path)`: `iniciar()` + `enfileirar` → em até 5 s o status vira `pronto`.
- [ ] **Step 2–4:** rodar → FAIL; implementar; rodar → PASS.
- [ ] **Step 5: Commit** `feat(processos): processador em segundo plano e sumário`

---

### Task 5: Ferramentas do agente sobre o processo e verificação de páginas

**Files:** Modify `backend/seinfra/agente/ferramentas.py`, `backend/seinfra/agente/agente.py`, `harness/skills/analise-documento/SKILL.md`, `harness/tool_descriptions/tool_guidance.md`. Test: `backend/tests/test_ferramentas_processo.py`, `backend/tests/test_agente.py`.

**Interfaces — Consumes:** Task 3; `ContextoFerramentas`, `Agente` (Plano 2).
**Produces:**
- `ContextoFerramentas.documentos_conversa: list[dict]` (`id, nome_original, tipo, status, paginas_total, paginas_processadas, expirado`) e `paginas_lidas: set[tuple[int, int]]`.
- Novas declarações (só incluídas quando a conversa tem documentos): `listar_documentos()`, `sumario_do_processo(documento_id)`, `buscar_no_processo(documento_id, consulta, k?)`, `ler_paginas(documento_id, inicio, fim)`. Documento fora da conversa → `{"erro": "Documento não encontrado nesta conversa."}`; expirado → `{"erro": "O documento <nome> expirou e foi apagado (retenção de 90 dias)."}`; em processamento → resultado normal + `"aviso": "Processamento em andamento: N de M páginas."`; sumário ausente → `{"erro": "Sumário indisponível; use buscar_no_processo."}`. Cada página devolvida entra em `paginas_lidas`.
- `Agente.responder(pergunta, historico, modo=None, documentos=None)` — `documentos` (lista acima) vai para o contexto e para o prompt (seção `## documentos_da_conversa` com id, nome, status e páginas; DOCX como "trechos").
- Verificação: no texto final (e nas minutas), `fl./fls./folha(s)/pág./página(s)/p. N` (e intervalos "fls. 10-12", "fls. 10 a 12") com documentos na conversa → para cada página não lida: `EventoAviso(f"Página {n} do processo citada sem ter sido lida. Confira antes de usar.")` (Review Focus 4). Sem documentos na conversa, menções a páginas não geram aviso.
- Citações: `EventoFim.citacoes` ganha itens `{"documento_id", "nome", "pagina"}` para páginas lidas e citadas.
- Skill `analise-documento`: primeiro passo `sumario_do_processo`; conferir exigências buscando no processo e no acervo; citar "fls. N"; o restante da v1 continua (sem cálculos).

- [ ] **Step 1: Testes que falham**
  - `test_ferramentas_de_processo_so_com_documentos(db_mini)`: sem documentos → declarações do Plano 2 apenas; com documento → +4.
  - `test_buscar_e_ler_paginas_registram_lidas(db_mini)`; `test_documento_de_outra_conversa_da_erro(db_mini)`; `test_documento_expirado_da_erro_claro(db_mini)`; `test_processamento_em_andamento_avisa(db_mini)`.
  - `test_pagina_citada_sem_leitura_gera_aviso(agente)`: lê pág. 3; texto "conforme fls. 3 e fls. 230" → aviso só para 230.
  - `test_intervalo_de_folhas(agente)`: lê 10–12; "fls. 10 a 12" → sem aviso; "fls. 10-14" → avisos para 13 e 14.
  - `test_citacao_de_pagina_vai_para_citacoes(agente)`.
- [ ] **Step 2–4:** rodar → FAIL; implementar; rodar → PASS.
- [ ] **Step 5: Commit** `feat(agente): ferramentas sobre o processo e verificação de páginas citadas`

---

### Task 6: API de documentos enviados

**Files:** Modify `backend/seinfra/web/app.py`, `backend/seinfra/web/repositorio.py`. Test: `backend/tests/test_api_documentos.py`.

**Interfaces — Consumes:** Tasks 2, 4, 5.
**Produces:**
- `criar_app(settings=None, fabrica_agente=None, processador=None)` — em produção cria `Processador` e o inicia no `lifespan` (e para no desligamento); nos testes recebe um processador falso/síncrono.
- Rotas (todas exigem login e posse da conversa/documento; alheio → 404):
  - `POST /api/conversas/{cid}/documentos` (multipart `arquivo`) → valida (Task 2) **antes** de gravar; grava o arquivo em `uploads_dir/<id>.<ext>`; cria a linha (`expira_em = now() + retencao_dias`); `enfileirar`; auditoria `documento_enviado`; 201 `{id, nome_original, tipo, paginas_total, status}`. Inválido → 422 com a mensagem do `ArquivoInvalido`; acima do limite → 413.
  - `GET /api/conversas/{cid}/documentos` → lista; `GET /api/documentos-enviados/{id}` → `{..., paginas_processadas, status, erro, sumario}`.
  - `DELETE /api/documentos-enviados/{id}` → apaga arquivo e linhas; auditoria `documento_apagado`; 204.
  - `POST /api/documentos-enviados/{id}/reprocessar` → `reprocessar_pendentes` (só `parcial`/`erro`; outros → 409 `"O documento não precisa de reprocessamento."`).
  - `POST /api/conversas/{cid}/mensagens` passa os documentos da conversa ao agente.
- O upload lê o corpo em blocos e para ao passar do limite (não carrega 2 GB na memória).

- [ ] **Step 1: Testes que falham** — `test_upload_pdf_valido_enfileira_e_lista`; `test_upload_invalido_nao_grava_nada` (corrompido, renomeado, com senha, acima do limite — Review Focus 3: diretório vazio, nenhuma linha, fila vazia); `test_status_e_sumario`; `test_documento_de_outro_usuario_404` (Review Focus 5); `test_apagar_remove_arquivo`; `test_reprocessar_so_parcial_ou_erro`; `test_pergunta_com_documento_usa_ferramentas_do_processo` (ModeloFalso chama `ler_paginas` → evento `ferramenta` e citação de página).
- [ ] **Step 2–4:** rodar → FAIL; implementar; rodar → PASS.
- [ ] **Step 5: Commit** `feat(web): API de documentos enviados`

---

### Task 7: Retenção de 90 dias

**Files:** Create `backend/seinfra/processos/retencao.py`; Modify `backend/seinfra/admin_cli.py`, `backend/seinfra/processos/processador.py` (limpeza a cada 6 h na thread). Test: `backend/tests/test_retencao.py`.

**Interfaces — Produces:** `apagar_expirados(conn, uploads_dir: Path, agora=None) -> int` — para cada documento com `expira_em < now()` e status ≠ `expirado`: apaga o arquivo, as páginas, `sumario = null`, status `expirado`, auditoria `documento_expirado`; devolve quantos. A linha fica (com nome e datas), para a ferramenta responder que expirou. CLI `seinfra-admin limpar-expirados`.

- [ ] **Step 1: Testes que falham** — `test_expira_apaga_arquivo_e_paginas_mas_mantem_conversa(db, tmp_path)`; `test_nao_mexe_nos_validos(db, tmp_path)`; `test_cli_limpar_expirados(db, tmp_path, monkeypatch)`; `test_ferramenta_apos_expiracao` (Review Focus 5) — via Task 5.
- [ ] **Step 2–4:** rodar → FAIL; implementar; rodar → PASS.
- [ ] **Step 5: Commit** `feat(processos): retenção de 90 dias`

---

### Task 8: Verificação ao vivo

- [ ] **Step 1:** Subir a API (`uvicorn seinfra.web.app:app`), criar conversa e enviar dois arquivos: (a) o PDF real da IN 22/2021 do TCM-PA (30 páginas, digital); (b) um PDF de teste de 4 páginas renderizadas como imagem (escaneado), gerado com PyMuPDF a partir de texto de contrato fictício.
- [ ] **Step 2:** Acompanhar `GET /api/documentos-enviados/{id}` até `pronto`; conferir origens (`texto` em (a); `ocr_gemini` ou `ocr_tesseract` em (b)) e o sumário.
- [ ] **Step 3:** Perguntar "Quais documentos o art. 1º desta IN exige para obras? Cite as folhas." e conferir: ferramentas `sumario_do_processo`/`buscar_no_processo`/`ler_paginas`, citações de página, sem aviso de página não lida.
- [ ] **Step 4:** Registrar no ledger o resultado (ou o bloqueio, se o Gemini estiver indisponível — o Tesseract cobre o OCR).
- [ ] **Step 5:** Atualizar o script de configuração do ambiente `seinfra-ia` para instalar `tesseract-ocr tesseract-ocr-por` (proposta ao usuário via ferramenta de ambiente).

---

## Fora deste plano

- Conferência de números (limites de aditivo, BDI, quantitativos, SINAPI/SICRO, planilhas Excel) — v2 (spec 1).
- Plano 4 (interface) consome as rotas desta API.
