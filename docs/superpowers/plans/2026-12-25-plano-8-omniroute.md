# Plano 8 — OmniRoute como provedor (respostas, OCR e busca): Plano de Implementação

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Com `SEINFRA_PROVEDOR=omniroute`, `SEINFRA_OCR=omniroute` e `SEINFRA_EMBEDDINGS=omniroute`, a SEINFRA IA inteira roda pelo OmniRoute, sem chave do Gemini nem do Claude, com qualquer modelo de embeddings (qualquer dimensão) e reindexação com a aplicação no ar.

**Architecture:** As respostas reaproveitam o `OpenAICompativelLLM` do Plano 6, endurecido para servidores variados e com um modo sem controle de raciocínio. O OCR ganha `OmniRouteOcr` (imagem por chat, formato OpenAI) sob o `OcrComReserva` com o Tesseract. A busca ganha `OmniRouteEmbedder` (`/v1/embeddings`), uma identidade de embeddings gravada no banco e conferida por todo comando que grava ou busca vetores, e `seinfra-corpus reindexar`, que calcula os vetores novos em colunas-sombra e troca tudo numa transação.

**Tech Stack:** Python 3.12, SDK `openai` (já instalado no Plano 6), pydantic-settings, Postgres 16 + pgvector, pytest com clientes falsos e o Postgres de teste (`SEINFRA_TEST_DATABASE_URL`). Frontend Next.js só para um rótulo.

**Spec:** `docs/superpowers/specs/2026-12-25-omniroute-design.md`

## Global Constraints

- Sem configurar nada, o comportamento observável não muda: o padrão continua Gemini em `SEINFRA_PROVEDOR`, `SEINFRA_OCR` e `SEINFRA_EMBEDDINGS`, com 768 dimensões e o cache `corpus/_embeddings/gemini-embedding-001/` válido.
- Variáveis novas (nomes exatos): `SEINFRA_EMBEDDINGS` (`gemini` | `omniroute`), `SEINFRA_OMNIROUTE_BASE_URL`, `OMNIROUTE_API_KEY`, `SEINFRA_OMNIROUTE_CHAT_MODEL`, `SEINFRA_OMNIROUTE_PARECER_MODEL`, `SEINFRA_OMNIROUTE_OCR_MODEL`, `SEINFRA_OMNIROUTE_EMBED_MODEL`, `SEINFRA_OMNIROUTE_EMBED_PEDIR_DIMENSAO` (padrão `false`), `SEINFRA_EMBED_PREFIXO_CONSULTA` e `SEINFRA_EMBED_PREFIXO_DOCUMENTO` (padrão vazio), `SEINFRA_OMNIROUTE_SEGURAR_TEXTO` (padrão `false`; ver Task 1). `SEINFRA_PROVEDOR`, `SEINFRA_PROVEDOR_RESERVA` e `SEINFRA_OCR` ganham `omniroute`. Nenhum modelo do OmniRoute tem padrão inventado.
- `SEINFRA_EMBED_DIM` aceita qualquer inteiro positivo (padrão 768). Com o OmniRoute é checagem; só com `SEINFRA_OMNIROUTE_EMBED_PEDIR_DIMENSAO=true` o app envia `dimensions`.
- Rótulo visível do provedor: `OmniRoute`. Mensagens ao usuário em português, fixas, sem corpo da resposta, cabeçalhos ou id de requisição.
- 402 é sobrecarga (vai à reserva, sem repetir); 403 é erro visível com o código, sem reserva — no OmniRoute e no Nemotron.
- Nunca misturar vetores de modelos ou dimensões diferentes. Não existe reserva de embeddings.
- HNSW só até 2.000 dimensões; acima, sem índice e busca exata.
- Páginas de processos nunca entram no cache `corpus/_embeddings` (que está no git).
- Chave nunca em código, git, log ou mensagem de erro; testes sem rede usam clientes falsos; teste ao vivo só com `SEINFRA_TESTE_VIVO=1`.
- Commits: autor `Claude <noreply@anthropic.com>` e os trailers da sessão; commit e push em comandos separados; branch `feat/plano-5-provedores`.

## Review Focus

1. **Aplicação antiga ainda no ar logo depois da troca** (antes do reinício): a pergunta continua respondida com busca só textual e aviso no log, e uma página enviada nesse intervalo é gravada sem embedding — nunca erro 500. Teste na Task 6 (o código de recuo é da Task 5).
2. **Página reprocessada durante a reindexação depois de já ter o vetor novo:** o vetor novo é recalculado antes da troca. Teste na Task 6.
3. **`/v1/embeddings` devolvendo itens fora de ordem ou em número diferente do pedido:** ordenados por `index`; quantidade errada é erro e nada é gravado. Teste na Task 4.
4. **`SEINFRA_OMNIROUTE_BASE_URL` sem `/v1` ou com barra no fim:** barra final removida; sem `/v1` no fim, a aplicação não sobe e a mensagem dá o exemplo. Teste na Task 2.
5. **OCR que devolve vazio ou só `<think>…</think>`:** a página vai ao Tesseract e nunca é gravada vazia como lida. Teste na Task 3.

---

### Task 1: Adaptador OpenAI-compatível pronto para servidores variados

**Files:**
- Modify: `backend/seinfra/agente/openai_compat.py`, `backend/seinfra/agente/llm.py` (só `FimModelo`)
- Test: `backend/tests/test_openai_compat.py`

**Interfaces:**
- Consumes: o adaptador do Plano 6 e seu `ClienteOpenAIFalso`/`_chunk`/`_tc` em `tests/test_openai_compat.py` (os chunks ganham `model`).
- Produces:
  - `FimModelo(modelo: str | None = None)` em `llm.py` (os outros adaptadores continuam emitindo `FimModelo()`).
  - `OpenAICompativelLLM(client, rotulo: str, raciocinio: dict[str, bool] | None, dormir=None, segurar_texto: bool = False)`. `raciocinio=None` → nenhum `extra_body`.
  - `ERRO_CREDITO = "O crédito do {rotulo} acabou. Tente de novo mais tarde."` (402, `temporario=True, sobrecarga=True`, sem repetição).
  - O adaptador emite `FimModelo(modelo=<último chunk.model não vazio>)`.

Decisão do plano sobre "raciocínio sem `<think>` de abertura" (spec, Robustez): não dá para saber no início do stream se o texto é raciocínio sem segurar a resposta inteira. Por isso: com `segurar_texto=False` (padrão), um `</think>` sem abertura é removido, o que vier depois segue, e sai um `AvisoModelo(AVISO_RACIOCINIO = "Parte do raciocínio do {rotulo} pode ter aparecido na resposta.")`; com `segurar_texto=True`, o texto da rodada fica retido até o primeiro `</think>` (tudo antes dele é descartado) ou até o fim do stream (aí sai inteiro). Para modelos que raciocinam assim, o usuário liga `SEINFRA_OMNIROUTE_SEGURAR_TEXTO`.

- [ ] **Step 1: Escrever os testes que falham** em `tests/test_openai_compat.py`:

```python
def test_sem_controle_de_raciocinio_nao_manda_extra_body():  # raciocinio=None
    assert "extra_body" not in cliente.chamadas[0]

def test_nome_da_ferramenta_repetido_em_cada_pedaco_nao_e_concatenado():
    # 3 chunks do mesmo index com function.name="buscar_normas"
    assert pedidos[0].chamada.nome == "buscar_normas"

def test_nome_da_ferramenta_partido_e_juntado():  # "buscar_" + "normas"
    assert pedidos[0].chamada.nome == "buscar_normas"

def test_nome_cumulativo_substitui():  # "buscar_" depois "buscar_normas"
    assert pedidos[0].chamada.nome == "buscar_normas"

def test_argumentos_vazios_sao_reenviados_como_objeto_vazio():  # ferramenta sem obrigatórios, args ""
    assert rodada.conteudo["tool_calls"][0]["function"]["arguments"] == "{}"

def test_argumentos_reenviados_normalizados():  # '{ "consulta" :"x"}' → json.dumps({"consulta": "x"}, ensure_ascii=False)

def test_chamadas_sem_index_nao_se_fundem():
    # tool_calls com index=None: id "a" + args em 2 pedaços, depois id "b" + args
    assert [p.chamada.id for p in pedidos] == ["a", "b"] and pedidos[1].chamada.args == {...}

def test_fecho_de_think_sem_abertura_e_removido_e_avisa():  # segurar_texto=False
    # content: "pensando..." , "</think>Resposta"
    assert "</think>" not in texto and texto.endswith("Resposta")
    assert any("raciocínio" in a.texto for a in avisos)

def test_segurar_texto_descarta_o_raciocinio_sem_abertura():  # segurar_texto=True
    assert texto == "Resposta"

def test_segurar_texto_sem_fecho_solta_tudo_no_fim():
    assert texto == "Só a resposta."

def test_402_vai_a_reserva_sem_repetir():
    assert erro.sobrecarga and erro.temporario and len(cliente.chamadas) == 1
    assert erro.mensagem_usuario == "O crédito do Teste acabou. Tente de novo mais tarde."

def test_402_no_corpo_do_stream_vira_credito():  # openai.APIError com body {"code": 402}

def test_403_e_erro_visivel_sem_reserva():
    assert not erro.sobrecarga and "403" in erro.mensagem_usuario

def test_fim_traz_o_modelo_que_respondeu():  # chunks com model="groq/llama-x"
    assert fins[-1].modelo == "groq/llama-x"
```

- [ ] **Step 2: Rodar** `cd backend && uv run pytest tests/test_openai_compat.py -q` → as novas falham, as 30 antigas passam.
- [ ] **Step 3: Implementar** em `openai_compat.py`: `raciocinio=None`; acúmulo de chamadas por `index` e, sem `index`, por id novo; regra do nome (vazio → recebe; igual → mantém; recebido começa com o acumulado → substitui; senão concatena); argumentos no `RodadaBruta` como `json.dumps(args, ensure_ascii=False)`; 402 em `_traduzir_erro` (status e corpo do SSE); filtro do `</think>` sem abertura nos dois modos; `FimModelo(modelo=...)`.
- [ ] **Step 4: Rodar** `uv run pytest tests/test_openai_compat.py tests/test_provedores.py tests/test_agente.py -q` → tudo passa. `uv run ruff check seinfra tests/test_openai_compat.py` limpo.
- [ ] **Step 5: Commit** `feat(openai-compat): robustez para servidores variados, 402 vai à reserva, modelo servido no fim`.

---

### Task 2: Configuração, provedor `omniroute` nas respostas e registro do modelo

**Files:**
- Modify: `backend/seinfra/config.py`, `backend/seinfra/agente/provedores.py`, `backend/seinfra/agente/agente.py`, `backend/seinfra/web/app.py` (auditoria da pergunta), `backend/seinfra/processos/sumario.py`, `backend/seinfra/processos/processador.py`, `backend/.env.example`
- Test: `backend/tests/test_provedores.py`, `backend/tests/test_agente.py`, `backend/tests/test_api.py`, `backend/tests/test_sumario.py`, `backend/tests/test_processador.py`

**Interfaces:**
- Consumes: Task 1 (`OpenAICompativelLLM(..., raciocinio=None, segurar_texto=...)`, `FimModelo.modelo`).
- Produces:
  - Campos de `Settings`: `embeddings: Literal["gemini","omniroute"]`, `omniroute_base_url: str | None`, `omniroute_api_key: str | None`, `omniroute_chat_model`, `omniroute_parecer_model`, `omniroute_ocr_model`, `omniroute_embed_model: str | None`, `omniroute_embed_pedir_dimensao: bool`, `embed_prefixo_consulta: str`, `embed_prefixo_documento: str`, `omniroute_segurar_texto: bool`. `ocr` aceita `"omniroute"`. `embed_dim` sem o `_dim_fixa` (só `> 0`). Validador de `omniroute_base_url`: tira a barra final.
  - `validar_chaves(settings)` com as regras abaixo; `Provedor.nome` aceita `"omniroute"`; `_ROTULOS["omniroute"] = "OmniRoute"`; `_RESERVA_AUTOMATICA["omniroute"] = "gemini"`.
  - `EventoFim` ganha `provedor: str | None = None` e `modelo: str | None = None` (o modelo servido, senão o configurado do provedor que respondeu).
  - `gerar_sumario(llm, modelo, paginas, uso: dict | None = None)`: preenche `uso["modelo"]` com o modelo servido.

Regras de `validar_chaves` (mensagens exatas; nunca o valor):
- Funções que usam o Gemini: `provedor`, reserva explícita, `ocr == "gemini"`, `embeddings == "gemini"`. Só elas exigem `GEMINI_API_KEY`: embeddings → `"A busca do acervo usa os embeddings do Gemini: defina GEMINI_API_KEY."`; OCR → `"SEINFRA_OCR=gemini exige GEMINI_API_KEY."`; provedor/reserva → mensagens atuais.
- Qualquer função no OmniRoute exige `SEINFRA_OMNIROUTE_BASE_URL` e `OMNIROUTE_API_KEY`: `"SEINFRA_<VAR>=omniroute exige <VARIÁVEL>."`. A URL tem de terminar em `/v1`: `"SEINFRA_OMNIROUTE_BASE_URL deve terminar em /v1 (ex.: http://omniroute:20128/v1)."`.
- Modelos: provedor/reserva `omniroute` → `SEINFRA_OMNIROUTE_CHAT_MODEL` e `SEINFRA_OMNIROUTE_PARECER_MODEL`; `ocr` → `SEINFRA_OMNIROUTE_OCR_MODEL`; `embeddings` → `SEINFRA_OMNIROUTE_EMBED_MODEL`. Ex.: `"SEINFRA_EMBEDDINGS=omniroute exige SEINFRA_OMNIROUTE_EMBED_MODEL."`.

- [ ] **Step 1: Escrever os testes que falham:**

```python
# test_provedores.py (VARIAVEIS ganha as variáveis novas; CLIENTES ganha cliente_omniroute)
def test_omniroute_principal_sem_controle_de_raciocinio():
    p, r = criar_provedores(cfg(SEINFRA_PROVEDOR="omniroute", ...), cliente_omniroute=falso)
    assert p.rotulo == "OmniRoute" and p.llm._raciocinio is None and p.modelo_consulta == "combo-consulta"

def test_tudo_no_omniroute_sobe_sem_chave_do_gemini():  # provedor, ocr e embeddings omniroute, sem GEMINI_API_KEY
    validar_chaves(s)  # não levanta
    assert criar_provedores(s, cliente_omniroute=falso)[1] is None  # sem Gemini, sem reserva

def test_omniroute_com_chave_do_gemini_tem_o_gemini_de_reserva(): ...

@pytest.mark.parametrize("faltando, mensagem", [
    ("SEINFRA_OMNIROUTE_BASE_URL", "SEINFRA_PROVEDOR=omniroute exige SEINFRA_OMNIROUTE_BASE_URL."),
    ("OMNIROUTE_API_KEY", "SEINFRA_PROVEDOR=omniroute exige OMNIROUTE_API_KEY."),
    ("SEINFRA_OMNIROUTE_CHAT_MODEL", "SEINFRA_PROVEDOR=omniroute exige SEINFRA_OMNIROUTE_CHAT_MODEL."),
])
def test_omniroute_sem_configuracao_recusa(faltando, mensagem): ...

def test_embeddings_omniroute_exigem_o_modelo(): ...   # mensagem exata acima
def test_ocr_omniroute_exige_o_modelo(): ...
def test_url_sem_v1_recusa(): ...                      # "http://omniroute:20128" → mensagem com o exemplo
def test_url_com_barra_final_e_aceita(): ...           # "http://omniroute:20128/v1/" → settings.omniroute_base_url termina em "/v1"
def test_gemini_so_exigido_por_quem_usa(): ...         # provedor claude + ocr tesseract + embeddings omniroute, sem GEMINI_API_KEY → ok
def test_embed_dim_aceita_qualquer_positivo_e_recusa_zero(): ...

# test_agente.py
def test_fim_registra_provedor_e_modelo_servido():     # LLM falso emite FimModelo(modelo="x/y")
    assert fim.provedor == "gemini" and fim.modelo == "x/y"
def test_fim_sem_modelo_servido_usa_o_configurado(): ...
def test_fim_da_reserva_registra_a_reserva(): ...

# test_api.py: auditoria "pergunta" tem detalhe["provedor"] e detalhe["modelo"] e não tem o texto da pergunta
# test_sumario.py / test_processador.py: uso["modelo"] preenchido; auditoria "documento_processado" com "modelo_sumario"
```

- [ ] **Step 2: Rodar** `uv run pytest tests/test_provedores.py tests/test_agente.py tests/test_api.py tests/test_sumario.py tests/test_processador.py -q` → as novas falham.
- [ ] **Step 3: Implementar** os campos de `Settings` (aliases = nomes das Global Constraints); `validar_chaves`; `montar("omniroute")` com `criar_cliente_openai(settings.omniroute_base_url, settings.omniroute_api_key, settings.llm_timeout_s)` e `OpenAICompativelLLM(cliente, "OmniRoute", None, segurar_texto=settings.omniroute_segurar_texto)`; `criar_provedores(..., cliente_omniroute=None)`; `EventoFim.provedor/modelo` no `Agente`; auditoria em `web/app.py` e no `Processador`; bloco do OmniRoute comentado em `.env.example` (todas as variáveis novas, com `OMNIROUTE_API_KEY=` vazio).
- [ ] **Step 4: Rodar** a suíte inteira `uv run pytest -q` → tudo passa (os ao vivo pulados); ruff limpo.
- [ ] **Step 5: Commit** `feat(provedores): OmniRoute nas respostas, chaves exigidas só por quem usa, modelo servido na auditoria`.

---

### Task 3: OCR pelo OmniRoute

**Files:**
- Modify: `backend/seinfra/ocr.py`, `backend/seinfra/db/schema.sql`, `backend/seinfra/processos/extracao.py` (comentário da origem), `backend/seinfra/web/app.py` (`_processador_padrao`), `backend/seinfra/cli.py` (`montar --ocr`), `frontend/components/Painel.tsx`
- Test: `backend/tests/test_ocr.py`, `backend/tests/test_db.py`, `frontend/tests/painel.test.tsx`

**Interfaces:**
- Consumes: Task 2 (`settings.ocr == "omniroute"`, `omniroute_ocr_model`, `omniroute_base_url`, `omniroute_api_key`); `criar_cliente_openai` (Plano 6).
- Produces: `class OmniRouteOcr(client, modelo: str)` com `ultimo_motor = "omniroute"`; `criar_ocr(settings, cliente_gemini, cliente_claude=None, cliente_omniroute=None) -> Ocr | None`; origem `ocr_omniroute` aceita no banco.

Comportamento: `client.chat.completions.create(model=modelo, max_tokens=8000, messages=[{"role": "user", "content": [{"type": "image_url", "image_url": {"url": "data:image/png;base64,..."}}, {"type": "text", "text": PROMPT_OCR}]}])` sem stream. 429 e 402 → `CotaOcrEsgotada("limite de uso do OmniRoute atingido")`; 403 e demais → exceção comum (só a página vai ao Tesseract). `finish_reason == "length"` → `RuntimeError("leitura do OmniRoute cortada por tamanho")`; `"content_filter"` → `RuntimeError`. Um `<think>…</think>` no começo do texto é removido. `montar --ocr` passa a usar `criar_ocr(s, ...)` (o motor configurado). No painel, `ocr_omniroute: "OCR"` — o spec dizia "OCR (OmniRoute)", mas o painel mostra só "OCR" para todos os motores; seguimos o painel.

- [ ] **Step 1: Escrever os testes que falham:**

```python
def test_omniroute_ocr_manda_imagem_e_instrucao():
    kw = cliente.chamadas[0]
    assert kw["model"] == "visao" and kw["messages"][0]["content"][0]["image_url"]["url"].startswith("data:image/png;base64,")
    assert kw["messages"][0]["content"][1]["text"] == PROMPT_OCR

@pytest.mark.parametrize("status", [429, 402])
def test_cota_ou_credito_passa_o_resto_ao_tesseract(status): ...  # OcrComReserva: 2ª página nem chama o OmniRoute

def test_403_so_esta_pagina_vai_ao_tesseract(): ...               # 2ª página volta a chamar o OmniRoute
def test_leitura_cortada_vai_ao_tesseract(): ...
def test_resposta_so_com_think_vai_ao_tesseract():                # Review Focus 5
    assert texto == "texto do tesseract" and ocr.ultimo_motor == "tesseract"
def test_think_no_comeco_e_removido(): ...
def test_criar_ocr_omniroute(): ...                               # OcrComReserva(OmniRouteOcr, tesseract)

# test_db.py
def test_origem_ocr_omniroute_aceita(db): ...                     # insere página com origem 'ocr_omniroute'
def test_migracao_da_origem_e_idempotente(db): ...                # aplicar_schema duas vezes
```

- [ ] **Step 2: Rodar** `uv run pytest tests/test_ocr.py tests/test_db.py -q` → as novas falham.
- [ ] **Step 3: Implementar** `OmniRouteOcr` e `criar_ocr`; no `schema.sql`, `ocr_omniroute` na lista do `CHECK` e o `DO $$` da migração passa a testar `LIKE '%ocr_omniroute%'`; `_processador_padrao` deixa `criar_ocr` montar o cliente; `montar --ocr`; rótulo no `Painel.tsx` e o teste do painel.
- [ ] **Step 4: Rodar** `uv run pytest -q` e `cd ../frontend && npm test -- painel` → tudo passa.
- [ ] **Step 5: Commit** `feat(ocr): OCR pelo OmniRoute com o Tesseract de reserva`.

---

### Task 4: Embeddings pelo OmniRoute e identidade dos embeddings

**Files:**
- Modify: `backend/seinfra/busca/embeddings.py`, `backend/seinfra/cli.py`, `backend/seinfra/web/app.py`, `backend/seinfra/admin_cli.py`
- Create: `backend/seinfra/busca/identidade.py`
- Test: `backend/tests/test_embeddings.py`, `backend/tests/test_identidade.py`, `backend/tests/test_cli.py`

**Interfaces:**
- Consumes: Task 2 (campos de embeddings em `Settings`).
- Produces:
  - `class OmniRouteEmbedder(client, modelo: str, dim: int, prefixo_consulta: str = "", prefixo_documento: str = "", pedir_dimensao: bool = False, lote: int = 64, tentativas: int = 6, dormir=time.sleep)` com `.modelo` e `.dim`.
  - `class DimensaoInesperada(ValueError)` — mensagem: `"O modelo de embeddings {modelo} devolveu {n} dimensões; SEINFRA_EMBED_DIM={dim}."`.
  - `CotaDiariaEsgotada` passa a valer para qualquer cota de embeddings (docstring); a mensagem do `indexar` vira `"Cota de embeddings esgotada: o que já foi calculado está salvo; rode de novo mais tarde."`.
  - `FakeEmbedder(dim: int = DIMENSAO_EMBEDDING)` (para os testes de outras dimensões).
  - Em `identidade.py`: `@dataclass(frozen=True) class IdentidadeEmbeddings(modelo: str, dim: int, chave: str, pasta_cache: str)`; `identidade_embeddings(settings) -> IdentidadeEmbeddings`; `IDENTIDADE_LEGADA` (`gemini-embedding-001`, 768); `criar_embedder(settings, cliente_gemini=None, cliente_omniroute=None) -> Embedder`.

Regras da identidade: Gemini → `chave = f"gemini:{embed_model}:{dim}"`, `pasta_cache = embed_model` se `dim == 768`, senão `f"{embed_model}-{dim}"` (o cache atual continua válido). OmniRoute → `h = sha256(json.dumps([prefixo_consulta, prefixo_documento, pedir_dimensao]))[:12]`, `chave = f"omniroute:{modelo}:{dim}:{h}"`, `pasta_cache = f"{slug(modelo)}-{dim}-{h}"` (slug: `[^a-z0-9]+` → `-`). Com `SEINFRA_FAKE_EMBEDDER=1` (só a CLI), `chave = f"fake:{dim}"`.

Comportamento do embedder: `client.embeddings.create(model=modelo, input=lote, encoding_format="float")` + `dimensions=dim` só com `pedir_dimensao`; prefixo de documento antes de cada texto e prefixo de consulta antes da pergunta; resultado ordenado por `index`; quantidade diferente da pedida → `RuntimeError`; vetor de tamanho diferente de `dim` → `DimensaoInesperada`; normalizado como no Gemini. 429 e 5xx/tempo esgotado → repete com espera crescente (até 60 s) e, esgotadas as tentativas, 429 vira `CotaDiariaEsgotada`; 402 → `CotaDiariaEsgotada` na hora; outros 4xx → erro na hora.

- [ ] **Step 1: Escrever os testes que falham:**

```python
def test_omniroute_embedder_pede_o_modelo_e_aplica_prefixos():
    e.embed_consulta("art. 125")
    assert cliente.chamadas[-1]["input"] == ["query: art. 125"] and "dimensions" not in cliente.chamadas[-1]
def test_pedir_dimensao_envia_dimensions(): ...
def test_itens_fora_de_ordem_sao_ordenados_por_index(): ...          # Review Focus 3
def test_quantidade_errada_e_erro(): ...                             # Review Focus 3
def test_dimensao_diferente_e_erro_claro():
    with pytest.raises(DimensaoInesperada, match="devolveu 1024 dimensões; SEINFRA_EMBED_DIM=768"): ...
def test_lotes_de_64(): ...                                          # 130 textos → 3 chamadas
def test_429_repete_e_depois_vira_cota(): ...
def test_402_vira_cota_na_hora(): ...
def test_vetores_normalizados(): ...

# test_identidade.py
def test_identidade_do_gemini_mantem_a_pasta_do_cache():
    assert identidade_embeddings(cfg()).pasta_cache == "gemini-embedding-001"
def test_prefixos_mudam_a_chave_e_a_pasta(): ...
def test_criar_embedder_omniroute(): ...                             # OmniRouteEmbedder com os campos da configuração

# test_cli.py: a mensagem de cota do indexar passa a ser "Cota de embeddings esgotada"
```

- [ ] **Step 2: Rodar** `uv run pytest tests/test_embeddings.py tests/test_identidade.py tests/test_cli.py -q` → as novas falham.
- [ ] **Step 3: Implementar** `OmniRouteEmbedder`, `FakeEmbedder(dim)`, `identidade.py`; `web/app.py` (`_fabrica_padrao`, `_processador_padrao`) e `admin_cli._criar_agente` passam a usar `criar_embedder`; a CLI usa `criar_embedder` e `identidade_embeddings(s).pasta_cache` no `CacheEmbedder`.
- [ ] **Step 4: Rodar** `uv run pytest -q` → tudo passa.
- [ ] **Step 5: Commit** `feat(busca): embeddings pelo OmniRoute e identidade dos embeddings`.

---

### Task 5: Dimensão variável no banco e checagem do modelo indexado

**Files:**
- Modify: `backend/seinfra/db/schema.sql`, `backend/seinfra/busca/identidade.py`, `backend/seinfra/busca/hibrida.py`, `backend/seinfra/processos/indice.py`, `backend/seinfra/web/app.py`, `backend/seinfra/cli.py`, `backend/seinfra/admin_cli.py`, `backend/tests/conftest.py`
- Test: `backend/tests/test_identidade.py`, `backend/tests/test_hibrida.py`, `backend/tests/test_indice_processo.py`, `backend/tests/test_cli.py`, `backend/tests/test_api.py`

**Interfaces:**
- Consumes: Task 4 (`IdentidadeEmbeddings`, `identidade_embeddings`, `IDENTIDADE_LEGADA`, `FakeEmbedder(dim)`).
- Produces (em `identidade.py`):
  - Tabela `identidade_busca (id boolean PRIMARY KEY DEFAULT true CHECK (id), chave text NOT NULL, modelo text NOT NULL, dim int NOT NULL, gravado_em timestamptz NOT NULL DEFAULT now())` no `schema.sql`.
  - `class IdentidadeDiferente(RuntimeError)` — mensagem: ``"Os embeddings indexados são de {modelo} ({dim}); a configuração pede {modelo} ({dim}). Rode `seinfra-corpus reindexar`."``.
  - `identidade_gravada(conn) -> IdentidadeEmbeddings | None`; `conferir_identidade(conn, ident) -> None`; `dimensao_das_colunas(conn) -> int`; `ajustar_dimensao(conn, dim: int) -> None` (só com as colunas sem vetor); `recriar_indice(conn, dim: int) -> None` (HNSW se `dim <= 2000`, senão nenhum); `gravar_identidade(conn, ident) -> None`.

`conferir_identidade`: linha gravada → igual passa, diferente levanta. Sem linha e com algum vetor em `dispositivos` ou `paginas_documento` → grava `IDENTIDADE_LEGADA` e compara. Sem linha e sem vetores (banco novo) → `ajustar_dimensao`, `recriar_indice` e grava a da configuração. No `schema.sql`, o `CREATE INDEX ... dispositivos_emb` passa para um `DO $$` que só cria o índice se a dimensão da coluna (`atttypmod`) for `<= 2000`.

Quem confere: `criar_app` na montagem real (`fabrica_agente is None`), logo após `aplicar_schema`; na CLI, `_conexao` (usado por `indexar`, `buscar`, `avaliar`); `avaliar-agente`. Na CLI, `IdentidadeDiferente` vira a mensagem e saída 1, sem traceback.

Recuo (Review Focus 1): em `hibrida.py` e `indice.py` a consulta vetorial roda dentro de `with conn.transaction():` e `psycopg.errors.DataException` cai na busca só textual com o aviso de log atual; em `gravar_paginas`, `DataException` no `INSERT` repete o `INSERT` sem embeddings e devolve `False`.

- [ ] **Step 1: Escrever os testes que falham** (com o Postgres de teste):

```python
def test_banco_novo_adota_a_configuracao(db):
    conferir_identidade(db, ident(dim=1024))
    assert dimensao_das_colunas(db) == 1024 and identidade_gravada(db).dim == 1024
def test_banco_antigo_com_vetores_e_tratado_como_gemini_768(db_mini):
    with pytest.raises(IdentidadeDiferente, match=r"gemini-embedding-001 \(768\).*Rode `seinfra-corpus reindexar`"):
        conferir_identidade(db_mini, ident(modelo="jina", dim=1024))
def test_mesma_identidade_passa(db): ...
def test_acima_de_2000_sem_indice_e_a_busca_funciona(db, tmp_path): ...   # dim 2048, FakeEmbedder(2048): buscar acha o artigo
def test_ate_2000_com_indice_hnsw(db): ...
def test_aplicar_schema_com_coluna_de_2048_nao_falha(db): ...
def test_cli_buscar_com_outro_modelo_recusa_sem_traceback(...):           # exit 1 e a mensagem
def test_app_nao_sobe_com_outro_modelo(...): ...
def test_busca_cai_no_textual_se_a_dimensao_do_banco_mudou(db_mini): ...  # coluna 1024 + consulta 768 → resultados textuais
def test_gravar_paginas_sem_embedding_se_a_dimensao_mudou(db): ...         # devolve False e grava o texto
```

- [ ] **Step 2: Rodar** `uv run pytest tests/test_identidade.py tests/test_hibrida.py tests/test_indice_processo.py tests/test_cli.py tests/test_api.py -q` → as novas falham.
- [ ] **Step 3: Implementar** o `schema.sql` (tabela e índice condicional), as funções de `identidade.py`, as chamadas a `conferir_identidade`, os recuos; no `conftest.py`, o `db` também esvazia `identidade_busca` e volta as colunas a 768 (`ajustar_dimensao` + `recriar_indice`) quando estiverem diferentes.
- [ ] **Step 4: Rodar** `uv run pytest -q` → tudo passa.
- [ ] **Step 5: Commit** `feat(busca): dimensão de embeddings variável e checagem do modelo indexado`.

---

### Task 6: `seinfra-corpus reindexar` com a aplicação no ar

**Files:**
- Create: `backend/seinfra/busca/reindexacao.py`
- Modify: `backend/seinfra/db/schema.sql`, `backend/seinfra/busca/indexador.py`, `backend/seinfra/processos/indice.py`, `backend/seinfra/cli.py`, `backend/tests/conftest.py`
- Test: `backend/tests/test_reindexacao.py`, `backend/tests/test_cli.py`

**Interfaces:**
- Consumes: Task 4 (`identidade_embeddings`, `criar_embedder`, `CacheEmbedder`, `CotaDiariaEsgotada`), Task 5 (`identidade_gravada`, `gravar_identidade`, `recriar_indice`, `IdentidadeDiferente`).
- Produces:
  - Tabela `reindexacao (id boolean PRIMARY KEY DEFAULT true CHECK (id), chave text NOT NULL, modelo text NOT NULL, dim int NOT NULL, iniciado_em timestamptz NOT NULL DEFAULT now())`.
  - `texto_embedding_dispositivo(titulo: str, rotulo: str, hierarquia: list[str], texto: str) -> str` em `indexador.py` (o formato atual de `preparar_norma`, que passa a usá-la) e `texto_embedding_pagina(numero: int, texto: str) -> str` em `indice.py` (`f"pág. {numero}\n{texto}"`, usado por `gravar_paginas`).
  - Em `reindexacao.py`: `class ReindexacaoDeOutroModelo(RuntimeError)`; `iniciar_ou_retomar(conn, ident) -> None`; `pendentes(conn) -> int`; `calcular(conn, emb_acervo, emb_paginas, lote: int = 200) -> None` (commit a cada lote; `CotaDiariaEsgotada` sobe com o feito salvo); `trocar(conn, ident, emb_acervo, emb_paginas) -> None`; `cancelar(conn) -> None`; `em_andamento(conn) -> IdentidadeEmbeddings | None`.

Mecanismo: `iniciar_ou_retomar` cria `embedding_novo vector(dim)` em `dispositivos` e `paginas_documento`, o gatilho `paginas_texto_mudou` (`BEFORE UPDATE` em `paginas_documento`: se `NEW.texto IS DISTINCT FROM OLD.texto`, `NEW.embedding_novo := NULL`) e a linha em `reindexacao`; se já houver uma com outra chave, levanta `ReindexacaoDeOutroModelo` (`"Há uma reindexação para {modelo} ({dim}) em andamento; cancele com seinfra-corpus reindexar --cancelar."`). `calcular` preenche `embedding_novo` onde está nulo: dispositivos com o texto de `texto_embedding_dispositivo` (de `normas.titulo` + colunas) e páginas com texto (fora `pendente_ocr`/`vazia`). `trocar`, numa transação: `LOCK TABLE dispositivos, paginas_documento IN SHARE ROW EXCLUSIVE MODE`, calcula o que faltar, apaga o índice, apaga `embedding`, renomeia `embedding_novo` → `embedding`, apaga o gatilho, `recriar_indice`, `gravar_identidade`, apaga a linha de `reindexacao`. `cancelar` apaga colunas-sombra, gatilho e linha. Linhas novas (norma reindexada pelo `indexar` antigo, página enviada) nascem com `embedding_novo` nulo e entram no próximo `calcular` ou na troca.

CLI `seinfra-corpus reindexar [--cancelar] [--corpus]` (mensagens exatas):
- `--cancelar` → `"Reindexação cancelada; nada mudou na busca."`, saída 0.
- Identidade gravada igual à da configuração e nada em andamento → `"Os embeddings já são de {modelo} ({dim}); nada a fazer."`, saída 0.
- Cota → `"Cota de embeddings esgotada: {n} textos ainda sem o embedding novo. O que já foi calculado está salvo; rode seinfra-corpus reindexar de novo para continuar."`, saída 2.
- Troca feita → `"Troca feita: a busca agora usa {modelo} ({dim}). Reinicie a aplicação com a configuração nova."`, saída 0.
- O acervo usa `CacheEmbedder(criar_embedder(s), corpus / "_embeddings" / ident.pasta_cache)`; as páginas, o embedder sem cache. Este comando não chama `conferir_identidade` (é ele que muda a identidade).

- [ ] **Step 1: Escrever os testes que falham** (Postgres de teste, `FakeEmbedder(1024)`/`(2048)` como modelo novo):

```python
def test_reindexa_e_troca_para_1024(db_mini):
    iniciar_ou_retomar(db, novo); calcular(...); trocar(...)
    assert dimensao_das_colunas(db) == 1024 and identidade_gravada(db).chave == novo.chave
    assert buscar(db, FakeEmbedder(1024), "art. 1")  # acha
def test_antes_da_troca_a_busca_antiga_funciona(db_mini): ...
def test_antes_da_troca_a_configuracao_nova_nao_sobe(db_mini):
    with pytest.raises(IdentidadeDiferente): conferir_identidade(db, novo)
def test_retoma_depois_da_cota(db_mini): ...               # embedder que esgota no 3º texto; 2ª rodada termina sem recalcular os já feitos
def test_pagina_enviada_durante_a_reindexacao_entra_na_troca(db): ...
def test_pagina_reprocessada_depois_do_vetor_novo_e_recalculada(db): ...   # Review Focus 2
def test_app_antiga_depois_da_troca_busca_textual_e_grava_sem_embedding(db_mini): ...  # Review Focus 1
def test_cancelar_nao_muda_nada(db_mini): ...
def test_outra_reindexacao_em_andamento_recusa(db): ...
def test_troca_para_2048_fica_sem_indice(db_mini): ...
def test_texto_do_dispositivo_igual_ao_do_indexador(md_exemplo): ...      # texto_embedding_dispositivo == textos de preparar_norma
# test_cli.py: as quatro mensagens e saídas acima, com SEINFRA_FAKE_EMBEDDER=1 e SEINFRA_EMBED_DIM=1024
```

- [ ] **Step 2: Rodar** `uv run pytest tests/test_reindexacao.py tests/test_cli.py -q` → as novas falham.
- [ ] **Step 3: Implementar** `reindexacao.py`, a tabela no `schema.sql`, as funções de texto, o comando; no `conftest.py`, o `db` chama `cancelar` antes de voltar as colunas a 768 e esvazia `reindexacao`.
- [ ] **Step 4: Rodar** `uv run pytest -q` → tudo passa; ruff limpo.
- [ ] **Step 5: Commit** `feat(busca): reindexar para outro modelo de embeddings com a aplicação no ar`.

---

### Task 7: Documentação, teste ao vivo e verificação

**Files:**
- Create: `docs/omniroute.md`, `backend/tests/test_omniroute_vivo.py`
- Modify: este plano (seção **Resultados**)

**Interfaces:**
- Consumes: tudo acima.
- Produces: guia de instalação e um teste ao vivo opcional.

- [ ] **Step 1: Escrever `docs/omniroute.md`** (curto): o serviço `omniroute` no Docker Compose, na mesma rede do app, com `SEINFRA_OMNIROUTE_BASE_URL=http://omniroute:20128/v1`; as variáveis; os combos de consulta e parecer e o modelo com visão; o modelo de embeddings no formato `provedor/modelo` (combos não servem em `/v1/embeddings`); `SEINFRA_EMBED_DIM` e quando ligar `PEDIR_DIMENSAO`; prefixos para modelos assimétricos; `SEINFRA_OMNIROUTE_SEGURAR_TEXTO`; o passo a passo da reindexação (rodar `reindexar` com a configuração nova enquanto o app segue com a antiga; reiniciar depois da troca; `--cancelar`); as recomendações do spec (desligar provedores por cookie do navegador e o modo "stealth"; preferir modelos que chamam ferramentas bem; `STRICT_ZERO_COST` se a intenção for só gratuito).
- [ ] **Step 2: Escrever `tests/test_omniroute_vivo.py`**, pulado sem `SEINFRA_TESTE_VIVO=1` e sem `SEINFRA_OMNIROUTE_BASE_URL`, no molde de `test_nemotron_vivo.py`: uma resposta que chama `listar_normas`; o OCR de uma página PNG gerada com o texto "Art. 1º Teste" (deve conter "Art"); um lote de 2 embeddings com a dimensão configurada.
- [ ] **Step 3: Verificação ao vivo** — exige um OmniRoute acessível daqui (endereço público via Caddy, host liberado no ambiente e `OMNIROUTE_API_KEY` como segredo de rede, `Authorization: Bearer`). Sem isso, registrar em Resultados como pendente e seguir. Com ele, nesta ordem, registrando cada número:
  1. `SEINFRA_TESTE_VIVO=1 uv run pytest tests/test_omniroute_vivo.py -v`.
  2. Num banco de avaliação: `seinfra-corpus reindexar` com o modelo escolhido, depois `seinfra-corpus avaliar` (recall@k) comparado com o do Gemini.
  3. Pergunta de ponta a ponta sobre o art. 125 da Lei 14.133: `completa: true` e citação.
  4. Pedir aprovação ao usuário (com estimativa de custo, se houver) e rodar `SEINFRA_PROVEDOR_RESERVA=nenhum seinfra-admin avaliar-agente`; comparar com 90% de acerto de citação e `com_aviso_nao_verificada == 0`.
- [ ] **Step 4: Rodar** `uv run pytest -q` e `uv run ruff check seinfra tests` → tudo passa.
- [ ] **Step 5: Commit** `docs(omniroute): guia de instalação, teste ao vivo e resultados`.

## Resultados

Suíte (Step 4): `uv run pytest -q` → 534 passed, 5 skipped (linha de base antes do Plano 7: 428 passed, 2 skipped; os 3 novos pulados são os testes ao vivo). `ruff` nos arquivos novos: limpo; o restante de `seinfra` e `tests` mantém os avisos antigos.

Verificação ao vivo (Step 3, itens 3.1 a 3.4): **pendente**. O ambiente em nuvem onde o plano foi executado não alcança um OmniRoute (`SEINFRA_OMNIROUTE_BASE_URL` indefinida e nenhum host de OmniRoute liberado na rede). Falta, com um OmniRoute acessível: 3.1 `SEINFRA_TESTE_VIVO=1 uv run pytest tests/test_omniroute_vivo.py -v`; 3.2 `seinfra-corpus reindexar` num banco de avaliação e `seinfra-corpus avaliar` (recall@k) contra o do Gemini; 3.3 pergunta de ponta a ponta sobre o art. 125 da Lei 14.133 (`completa: true` e citação); 3.4 `SEINFRA_PROVEDOR_RESERVA=nenhum seinfra-admin avaliar-agente`, com aprovação prévia do usuário, comparando com 90% de acerto de citação e `com_aviso_nao_verificada == 0`. O teste ao vivo pula sozinho sem as variáveis (3 skipped aqui).
