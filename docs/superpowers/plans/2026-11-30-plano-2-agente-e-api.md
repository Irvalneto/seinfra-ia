# Plano 2 — Agente Gemini e API — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Um agente Gemini que responde perguntas de controle interno usando o acervo do Plano 1 como ferramentas, com o comportamento definido em arquivos de harness, exposto por uma API FastAPI com login, histórico de conversas, auditoria e exportação de minutas em DOCX.

**Architecture:** `harness/` (layout Harness²) é lido e composto no prompt de sistema. O agente roda um laço de *function calling* manual sobre uma abstração `ModeloLLM` (adaptador Gemini em produção, roteiro falso nos testes), executa as ferramentas sobre `seinfra.busca` e devolve eventos (texto, ferramenta, citações, aviso, fim). Depois de cada resposta, uma verificação determinística confere se todo artigo citado no texto foi de fato lido pelas ferramentas. A API FastAPI transmite esses eventos por SSE, persiste conversas e mensagens no Postgres e grava auditoria sem o texto das perguntas.

**Tech Stack:** Python 3.12, FastAPI, uvicorn, sse-starlette (ou `StreamingResponse` com `text/event-stream`), google-genai 3.x (`generate_content_stream`, `types.FunctionDeclaration`), argon2-cffi, python-docx, psycopg 3, pytest + `fastapi.testclient`.

**Spec:** `docs/superpowers/specs/2026-11-28-ia-controle-interno-seinfra-design.md` (seções 2, 6.3, 6.4, 6.6, 6.7, 7)

## Global Constraints

- Tudo voltado ao usuário em português do Brasil.
- Modelos só por variável de ambiente: `SEINFRA_GEMINI_CHAT_MODEL` (padrão `gemini-2.5-flash`), `SEINFRA_GEMINI_PARECER_MODEL` (padrão `gemini-2.5-pro`, usado nos modos `parecer` e `nota_tecnica`). Chave em `GEMINI_API_KEY` (no ambiente de nuvem é injetada pelo proxy; o valor local pode ser um marcador).
- Guardrails mínimos (spec 6.3), sempre ativos: só afirmar regra normativa com citação vinda das ferramentas; se não achar, dizer que não encontrou no acervo; avisar quando citar norma revogada ou com vigência condicionada; terminar pareceres/notas com aviso de minuta para revisão do servidor; nunca inventar números de norma, artigos, prazos ou valores.
- Texto fixo do aviso de minuta: `Minuta elaborada com apoio de IA, para revisão e assinatura do servidor responsável. Não substitui a análise técnica do Controle Interno.`
- Login: sem cadastro aberto; usuário criado por CLI; senha com argon2; sessão por cookie `seinfra_sessao` (HttpOnly, SameSite=Lax, Secure fora de testes) com expiração de 12 h; após 5 tentativas erradas em 15 min para o mesmo e-mail, responder 429.
- v1 tem um único usuário, mas toda conversa, mensagem e documento guarda `usuario_id` e a API só devolve o que é do usuário logado.
- Auditoria (spec 6.7/7): quando, usuário, ação, normas citadas — **sem** o texto das perguntas.
- Testes nunca chamam a API Gemini: usam `ModeloFalso` e `FakeEmbedder`. Banco de teste em `SEINFRA_TEST_DATABASE_URL` (fixtures do Plano 1).
- Plano 3 (processos enviados) e Plano 4 (interface) ficam fora; a skill `analise-documento` só trabalha com texto colado na conversa nesta versão.

## Review Focus

1. **Artigo citado na resposta que as ferramentas não leram** (alucinação ou memória do modelo) → a resposta recebe aviso "citação não verificada no acervo: art. N da X". Teste na Task 5.
2. **Laço de ferramentas sem fim** (o modelo chama ferramenta após ferramenta) → para em 8 rodadas e responde com o que tem, avisando. Teste na Task 5.
3. **Erro do Gemini no meio da resposta** (429 de cota, 5xx, timeout) → evento de erro em português, a mensagem parcial não é salva como resposta completa, e a conversa continua utilizável. Testes nas Tasks 5 e 8.
4. **Conversa longa** que estoura o contexto → o histórico enviado ao modelo é cortado por orçamento de caracteres (as mensagens mais recentes primeiro), sem perder a pergunta atual. Teste na Task 5.
5. **Acesso indevido**: conversa de outro usuário, cookie expirado ou forjado, força bruta no login → 404/401/429. Testes nas Tasks 7 e 8.

---

## File Structure

```
harness/
  harness.yaml                     # manifesto Harness²: components + compose_order
  systemprompt.md                  # papel do assistente do Controle Interno da SEINFRA
  guardrails.md                    # regras sempre ativas (Global Constraints)
  LongTermMEMORY.md                # fatos duráveis: SEINFRA, CGM, TCM-PA, Mural, GEO-Obras, e-Contas, glossário
  tool_descriptions/tool_guidance.md
  skills/<nome>/SKILL.md           # consulta-normativa, analise-documento, parecer-controle-interno, checklist, nota-tecnica
backend/seinfra/
  config.py                        # + chat_model, parecer_model, sessao_horas
  db/schema.sql                    # + usuarios, sessoes, tentativas_login, conversas, mensagens, auditoria, documentos_gerados
  agente/
    harness.py                     # carregar_harness(), compor_prompt_sistema(), Harness.skill()
    ferramentas.py                 # DECLARACOES + executar_ferramenta()
    llm.py                         # ModeloLLM, eventos do modelo, GeminiLLM, ModeloFalso
    agente.py                      # Agente.responder() → eventos; verificação de citações; corte de histórico
    documento.py                   # gerar_docx()
  web/
    auth.py                        # hash, criar_usuario, sessões, limite de tentativas
    app.py                         # criar_app(): rotas FastAPI, SSE, persistência, auditoria
    repositorio.py                 # conversas, mensagens, auditoria, documentos (SQL)
  admin_cli.py                     # seinfra-admin criar-usuario | avaliar-agente
backend/tests/                     # test_harness.py, test_ferramentas.py, test_llm.py, test_agente.py,
                                   # test_documento.py, test_auth.py, test_api.py, test_avaliacao_agente.py
```

---

### Task 1: Configuração e schema da aplicação

**Files:**
- Modify: `backend/pyproject.toml` (deps `fastapi`, `uvicorn[standard]`, `argon2-cffi`, `python-docx`, `httpx` já existe; script `seinfra-admin = "seinfra.admin_cli:app"`), `backend/seinfra/config.py`, `backend/seinfra/db/schema.sql`, `backend/tests/conftest.py` (TRUNCATE das novas tabelas)
- Test: `backend/tests/test_db.py`

**Interfaces:**
- Produces: `Settings.chat_model` (`SEINFRA_GEMINI_CHAT_MODEL`), `Settings.parecer_model` (`SEINFRA_GEMINI_PARECER_MODEL`), `Settings.sessao_horas: int = 12`, `Settings.cookie_seguro: bool = True` (`SEINFRA_COOKIE_SEGURO`).
- Tabelas (todas `IF NOT EXISTS`, aditivas):
  - `usuarios(id bigserial pk, email text unique not null, nome text not null, senha_hash text not null, admin bool not null default true, criado_em timestamptz default now())`
  - `sessoes(token_hash text pk, usuario_id bigint references usuarios on delete cascade, expira_em timestamptz not null)`
  - `tentativas_login(id bigserial pk, email text not null, quando timestamptz default now(), sucesso bool not null)`
  - `conversas(id bigserial pk, usuario_id bigint references usuarios on delete cascade, titulo text not null, criada_em timestamptz default now(), atualizada_em timestamptz default now())`
  - `mensagens(id bigserial pk, conversa_id bigint references conversas on delete cascade, papel text not null check (papel in ('usuario','assistente')), conteudo text not null, citacoes jsonb not null default '[]', avisos jsonb not null default '[]', modo text, criada_em timestamptz default now())`
  - `auditoria(id bigserial pk, usuario_id bigint, quando timestamptz default now(), acao text not null, normas_citadas text[] not null default '{}', detalhe jsonb not null default '{}')`
  - `documentos_gerados(id bigserial pk, usuario_id bigint references usuarios on delete cascade, conversa_id bigint references conversas on delete set null, tipo text not null, titulo text not null, conteudo bytea not null, criado_em timestamptz default now())`

- [ ] **Step 1: Teste que falha** — `test_schema_cria_tabelas_da_aplicacao(db)`: as 7 tabelas existem; `test_mensagem_papel_invalido_falha(db)`: inserir `papel='sistema'` levanta `psycopg.errors.CheckViolation`.
- [ ] **Step 2: Rodar** `uv run pytest tests/test_db.py -q` → FAIL.
- [ ] **Step 3: Implementar** schema, settings e TRUNCATE no conftest (`usuarios, sessoes, tentativas_login, conversas, mensagens, auditoria, documentos_gerados, normas, dispositivos ... CASCADE`).
- [ ] **Step 4: Rodar** a suíte inteira → PASS (as do Plano 1 continuam verdes).
- [ ] **Step 5: Commit** `feat(app): configuração e schema da aplicação`

---

### Task 2: Harness em arquivos e composição do prompt

**Files:**
- Create: `harness/harness.yaml`, `harness/systemprompt.md`, `harness/guardrails.md`, `harness/LongTermMEMORY.md`, `harness/tool_descriptions/tool_guidance.md`, `harness/skills/{consulta-normativa,analise-documento,parecer-controle-interno,checklist,nota-tecnica}/SKILL.md`, `backend/seinfra/agente/__init__.py`, `backend/seinfra/agente/harness.py`
- Test: `backend/tests/test_harness.py`

**Interfaces:**
- Produces:
  - `@dataclass Skill`: `nome: str`, `descricao: str`, `corpo: str`.
  - `@dataclass Harness`: `nome: str`, `componentes: dict[str, str]` (texto de cada componente de prosa), `skills: dict[str, Skill]`, `ordem: list[str]`; método `skill(nome: str) -> Skill` (`KeyError` com a lista de nomes válidos).
  - `carregar_harness(pasta: Path) -> Harness` — lê `harness.yaml` (`name`, `components`: `system_prompt`, `guardrails`, `long_term_memory`, `tool_guidance`, `skills_dir`; `compose_order`); cada `SKILL.md` tem frontmatter YAML `name`, `description`.
  - `compor_prompt_sistema(h: Harness, modo: str | None = None) -> str` — concatena os componentes na `compose_order`, cada um sob um título `## <componente>`; no lugar de `skills` põe o **índice** (`- nome: descrição`) e, se `modo` for dado, o corpo completo da skill correspondente (`MODOS = {"consulta": "consulta-normativa", "analise": "analise-documento", "parecer": "parecer-controle-interno", "checklist": "checklist", "nota_tecnica": "nota-tecnica"}`).
  - `HARNESS_PADRAO = <repo>/harness`.
- `harness.yaml` (fixo):
```yaml
name: seinfra_controle_interno
components:
  system_prompt: systemprompt.md
  guardrails: guardrails.md
  long_term_memory: LongTermMEMORY.md
  tool_guidance: tool_descriptions/tool_guidance.md
  skills_dir: skills/
compose_order: [system_prompt, guardrails, long_term_memory, tool_guidance, skills]
```
- Conteúdo dos arquivos de prosa (o implementador redige, em português, com estes pontos obrigatórios):
  - `systemprompt.md`: papel (assistente do Controle Interno da SEINFRA/Belém, apoio a servidor público, não substitui o parecer); públicos e tarefas (consultar, analisar, produzir); sempre responder em português, de forma objetiva, com a base normativa citada como "art. N, § X, da Lei nº …"; estrutura sugerida das respostas (resposta direta → fundamentação com citações → ressalvas de vigência).
  - `guardrails.md`: as 5 regras dos Global Constraints, literalmente, mais: "Se a pergunta depender de data (qual regra valia quando), diga isso e cite a nota de vigência" e "Lei 8.666/93 só para contratos firmados sob ela".
  - `LongTermMEMORY.md`: SEINFRA (Lei 10.143/2025), CGM/Lei 8.496/2006 (sistema de controle interno de Belém), TCM-PA (LC 109/2016, Regimento Ato 23/2020), Mural de Licitações e GEO-Obras (IN 22/2021, RA 40/2017), e-Contas/remessas (IN 02/2019), IN 05/2025 (UCCI, prazos da IN 10/2025), glossário (UCCI, ART, RRT, BDI, SINAPI, SICRO, ETP, TR, medição, aditivo, apostilamento) — e o aviso de que as leis de Belém ainda não estão no acervo.
  - `tool_guidance.md`: quando usar cada ferramenta da Task 3; buscar antes de afirmar; usar `ler_dispositivo` para conferir o texto exato antes de citar; `listar_normas` para saber se uma norma existe no acervo; `carregar_skill` ao iniciar uma tarefa de produção; `gerar_documento` só quando o usuário pedir o arquivo.
  - Skills: `consulta-normativa` (responder e citar), `analise-documento` (texto colado: identificar o tipo de peça, conferir requisitos documentais por norma, listar conformes/não conformes/a verificar; números e preços ficam para a v2), `parecer-controle-interno` (estrutura: ementa, relatório, fundamentação, conclusão, recomendações, aviso de minuta), `checklist` (tabela item | base normativa | atende/não atende/não se aplica | observação), `nota-tecnica` (assunto, contexto, análise, encaminhamento, aviso de minuta).

- [ ] **Step 1: Testes que falham**

```python
def test_carrega_harness_do_repositorio():
    h = carregar_harness(HARNESS_PADRAO)
    assert h.ordem == ["system_prompt", "guardrails", "long_term_memory", "tool_guidance", "skills"]
    assert set(h.skills) == {"consulta-normativa", "analise-documento", "parecer-controle-interno", "checklist", "nota-tecnica"}
    assert all(s.descricao for s in h.skills.values())

def test_prompt_composto_tem_guardrails_e_indice_de_skills():
    p = compor_prompt_sistema(carregar_harness(HARNESS_PADRAO))
    assert p.index("## system_prompt") < p.index("## guardrails") < p.index("## skills")
    assert "nunca invente" in p.lower() or "nunca inventar" in p.lower()
    assert "- parecer-controle-interno:" in p and "## Estrutura" not in p  # só o índice

def test_modo_inclui_corpo_da_skill():
    p = compor_prompt_sistema(carregar_harness(HARNESS_PADRAO), modo="parecer")
    assert carregar_harness(HARNESS_PADRAO).skill("parecer-controle-interno").corpo.strip()[:80] in p

def test_skill_inexistente_lista_validas(tmp_path): ...  # KeyError cuja mensagem contém "consulta-normativa"
def test_harness_sem_frontmatter_na_skill_falha(tmp_path): ...  # ValueError com o caminho do SKILL.md
```
(O `## Estrutura` é um título que a skill de parecer deve usar; ajuste a asserção ao título real escolhido.)
- [ ] **Step 2: Rodar** `uv run pytest tests/test_harness.py -q` → FAIL.
- [ ] **Step 3: Implementar** os arquivos de `harness/` e `seinfra/agente/harness.py`.
- [ ] **Step 4: Rodar** → PASS.
- [ ] **Step 5: Commit** `feat(agente): harness em arquivos e composição do prompt`

---

### Task 3: Ferramentas do agente

**Files:**
- Create: `backend/seinfra/agente/ferramentas.py`
- Test: `backend/tests/test_ferramentas.py`

**Interfaces:**
- Consumes: `buscar`, `ler_dispositivo`, `listar_normas`, `Filtros`, `Resultado` (Plano 1, `seinfra.busca.hibrida`); `Harness.skill` (Task 2).
- Produces:
  - `@dataclass ContextoFerramentas`: `conn`, `embedder`, `harness: Harness`, `lidos: dict[tuple[str, str | None], Resultado]` (chave `(norma_id, artigo)`; tudo que as ferramentas devolveram nesta resposta), `documentos: list[dict]` (pedidos de `gerar_documento`).
  - `DECLARACOES: list[dict]` — declarações no formato JSON Schema aceito por `types.FunctionDeclaration(name, description, parameters)`:
    - `buscar_normas(consulta: string, orgaos?: array<enum União|Pará|TCM-PA|Belém>, incluir_revogadas?: boolean=true, k?: integer=8)`
    - `ler_dispositivo(norma_id: string, artigo: string)`
    - `listar_normas(orgao?: enum)`
    - `carregar_skill(nome: enum dos 5 nomes)`
    - `gerar_documento(tipo: enum parecer|checklist|nota_tecnica, titulo: string, conteudo_markdown: string)`
  - `executar_ferramenta(nome: str, args: dict, ctx: ContextoFerramentas) -> dict` — nunca levanta para o modelo: erro vira `{"erro": "<mensagem em português>"}`. Resultados de busca/leitura viram `{"resultados": [ {norma_id, norma_titulo, rotulo, artigo, situacao, nota_vigencia, texto} ]}` com `texto` cortado em 2.500 caracteres por item (`"… [texto cortado; use ler_dispositivo]"`), e cada item vai para `ctx.lidos`. `ler_dispositivo` inexistente → `{"erro": "Dispositivo não encontrado no acervo: art. N da norma X."}`. `gerar_documento` só registra em `ctx.documentos` e devolve `{"ok": true, "aviso": "O documento será gerado ao final da resposta."}`.

- [ ] **Step 1: Testes que falham** (com `db_mini` e `FakeEmbedder` do Plano 1)

```python
def test_buscar_normas_registra_lidos_e_corta_texto(db_mini): ...
    # args {"consulta": "art. 125 da Lei 14.133"} → resultados[0]["artigo"] == "125"; ("lei-14133-2021","125") in ctx.lidos
def test_ler_dispositivo_inexistente_devolve_erro_legivel(db_mini):
    r = executar_ferramenta("ler_dispositivo", {"norma_id": "lei-14133-2021", "artigo": "999"}, ctx)
    assert r == {"erro": "Dispositivo não encontrado no acervo: art. 999 da norma lei-14133-2021."}
def test_ferramenta_desconhecida_e_argumento_invalido_viram_erro(db_mini): ...  # nunca levanta
def test_carregar_skill_devolve_corpo(db_mini): ...
def test_gerar_documento_so_registra(db_mini): ...
def test_declaracoes_validas_para_o_sdk():
    from google.genai import types
    [types.FunctionDeclaration(**d) for d in DECLARACOES]  # não levanta
```
- [ ] **Step 2: Rodar** → FAIL. **Step 3: Implementar.** **Step 4: Rodar** → PASS.
- [ ] **Step 5: Commit** `feat(agente): ferramentas sobre o acervo`

---

### Task 4: Abstração do modelo e adaptador Gemini

**Files:**
- Create: `backend/seinfra/agente/llm.py`
- Test: `backend/tests/test_llm.py`

**Interfaces:**
- Produces:
  - Mensagens para o modelo: `@dataclass Turno`: `papel: Literal["usuario","modelo","ferramenta"]`, `texto: str | None = None`, `chamadas: list[ChamadaFerramenta] = []`, `respostas: list[RespostaFerramenta] = []`.
  - `@dataclass ChamadaFerramenta(nome: str, args: dict, id: str | None = None)`; `@dataclass RespostaFerramenta(nome: str, resposta: dict, id: str | None = None)`.
  - Eventos do modelo: `TextoParcial(texto: str)`, `PedidoFerramenta(chamada: ChamadaFerramenta)`, `FimModelo()`.
  - `class ErroModelo(Exception)`: `mensagem_usuario: str` (português), `temporario: bool`.
  - `class ModeloLLM(Protocol)`: `def gerar(self, sistema: str, turnos: list[Turno], ferramentas: list[dict], modelo: str) -> Iterator[TextoParcial | PedidoFerramenta | FimModelo]`.
  - `class GeminiLLM`: `__init__(client)`; usa `client.models.generate_content_stream(model=…, contents=[types.Content…], config=types.GenerateContentConfig(system_instruction=sistema, tools=[types.Tool(function_declarations=[…])], automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True), temperature=0.2))`; converte `Turno` ↔ `types.Content` (papel `user`/`model`; respostas de ferramenta como `Part.from_function_response(name, response)` em papel `user`); emite `TextoParcial` para cada `part.text` e `PedidoFerramenta` para cada `part.function_call`. Erros: 429 → `ErroModelo("O limite de uso do Gemini foi atingido. Tente de novo em alguns minutos.", temporario=True)`; 5xx/timeout → `ErroModelo("O Gemini não respondeu. Tente de novo.", temporario=True)`; outros → `ErroModelo("Erro ao consultar o Gemini: <resumo>", temporario=False)`.
  - `class ModeloFalso`: `__init__(roteiro: list[list[evento]])` — cada chamada a `gerar` consome a próxima lista; registra em `self.chamadas` um dict `{"sistema", "turnos", "ferramentas", "modelo"}` por chamada, para asserções; um item do roteiro pode ser uma exceção (é levantada).

- [ ] **Step 1: Testes que falham** (cliente Gemini falso com `generate_content_stream` devolvendo objetos com `.candidates[0].content.parts`)

```python
def test_gemini_converte_texto_e_chamada_de_ferramenta(): ...
    # stream com part.text="Segundo " , part.text="o art. 125", part.function_call(name="ler_dispositivo", args={...})
    # → [TextoParcial("Segundo "), TextoParcial("o art. 125"), PedidoFerramenta(...), FimModelo()]
def test_gemini_envia_resposta_de_ferramenta_e_desliga_chamada_automatica(): ...
    # o config recebido tem automatic_function_calling.disable is True, temperature == 0.2 e a Content da ferramenta
def test_gemini_429_vira_erro_modelo_temporario(): ...
def test_modelo_falso_segue_roteiro_e_registra_chamadas(): ...
```
- [ ] **Step 2–4:** Rodar → FAIL; implementar; rodar → PASS.
- [ ] **Step 5: Commit** `feat(agente): abstração do modelo e adaptador Gemini`

---

### Task 5: Laço do agente, verificação de citações e corte de histórico

**Files:**
- Create: `backend/seinfra/agente/agente.py`
- Test: `backend/tests/test_agente.py`

**Interfaces:**
- Consumes: Tasks 2–4; `extrair_referencias`, `resolver` (Plano 1).
- Produces:
  - Eventos do agente (serializáveis com `asdict`): `EventoTexto(texto)`, `EventoFerramenta(nome, args)`, `EventoCitacoes(itens: list[dict])` (cada item: `norma_id, norma_titulo, rotulo, artigo, situacao, nota_vigencia, fonte_url`), `EventoAviso(texto)`, `EventoErro(mensagem, temporario: bool)`, `EventoFim(resposta: str, citacoes: list[dict], avisos: list[str], documentos: list[dict], completa: bool)`. Todos têm `tipo` (`"texto"`, `"ferramenta"`, `"citacoes"`, `"aviso"`, `"erro"`, `"fim"`).
  - `class Agente`: `__init__(modelo: ModeloLLM, harness: Harness, conn, embedder, settings, max_rodadas: int = 8, orcamento_historico: int = 60_000)`; `responder(pergunta: str, historico: list[tuple[str, str]], modo: str | None = None) -> Iterator[Evento]` — `historico` é `[(papel, conteudo)]` com papel `usuario`/`assistente`.
  - Regras:
    1. Prompt = `compor_prompt_sistema(harness, modo)`; modelo = `settings.parecer_model` se `modo in {"parecer","nota_tecnica"}`, senão `settings.chat_model`.
    2. Histórico cortado das mensagens mais antigas até caber em `orcamento_historico` caracteres; a pergunta atual nunca é cortada.
    3. Laço: cada `PedidoFerramenta` → `EventoFerramenta`, `executar_ferramenta`, devolve `RespostaFerramenta` e chama o modelo de novo; texto vai saindo como `EventoTexto`. Após `max_rodadas` chamadas com ferramenta, chama o modelo uma última vez **sem** ferramentas e emite `EventoAviso("A pesquisa foi interrompida após 8 consultas ao acervo; a resposta pode estar incompleta.")`.
    4. Ao fim: `EventoCitacoes` com os itens de `ctx.lidos` cujo `(norma_id, artigo)` o texto final menciona (via `extrair_referencias` + `resolver`); se o texto não mencionar nenhum, os 5 primeiros lidos, na ordem em que foram lidos; avisos de vigência: para cada citação com `situacao != "vigente"`, `EventoAviso(f"{rotulo} da {norma_titulo}: {situacao} — {nota_vigencia}")`.
    5. **Verificação de citações:** para cada referência com artigo em `extrair_referencias(texto_final)` que resolve para uma norma do acervo, se `(norma_id, artigo)` não estiver em `ctx.lidos` → `EventoAviso(f"Citação não verificada no acervo: art. {artigo} da {norma_titulo}. Confira antes de usar.")`. Referência a norma que não está no acervo (não resolve) → `EventoAviso(f"A resposta menciona norma que não está no acervo: {trecho}. Confira a fonte.")`.
    6. Modos `parecer` e `nota_tecnica`: se o texto final não terminar com o aviso de minuta (Global Constraints), o agente o acrescenta (emitindo-o como `EventoTexto`).
    7. `ErroModelo` em qualquer ponto → `EventoErro(e.mensagem_usuario, e.temporario)` e `EventoFim(..., completa=False)`.

- [ ] **Step 1: Testes que falham** (com `db_mini`, `FakeEmbedder`, `ModeloFalso`)

```python
def test_responde_com_ferramenta_e_cita_o_que_leu(db_mini):
    modelo = ModeloFalso([[PedidoFerramenta(ChamadaFerramenta("ler_dispositivo", {"norma_id": "lei-14133-2021", "artigo": "125"})), FimModelo()],
                          [TextoParcial("O limite é de 25%, conforme o art. 125 da Lei 14.133."), FimModelo()]])
    ev = list(agente(modelo).responder("qual o limite do aditivo?", []))
    fim = ev[-1]
    assert fim.completa and [c["artigo"] for c in fim.citacoes] == ["125"] and fim.avisos == []
    assert [e.tipo for e in ev].count("ferramenta") == 1

def test_artigo_citado_sem_ter_sido_lido_gera_aviso(db_mini):  # Review Focus 1
    modelo = ModeloFalso([[TextoParcial("Veja o art. 6 da Lei 14.133."), FimModelo()]])
    fim = list(agente(modelo).responder("o que é empreitada?", []))[-1]
    assert any("Citação não verificada no acervo: art. 6" in a for a in fim.avisos)

def test_laco_de_ferramentas_para_em_8_rodadas(db_mini):  # Review Focus 2
    pedido = [PedidoFerramenta(ChamadaFerramenta("listar_normas", {})), FimModelo()]
    modelo = ModeloFalso([pedido] * 8 + [[TextoParcial("Resumo."), FimModelo()]])
    ev = list(agente(modelo).responder("x", []))
    assert [e.tipo for e in ev].count("ferramenta") == 8 and "interrompida após 8 consultas" in " ".join(ev[-1].avisos)
    assert modelo.chamadas[-1]["ferramentas"] == []

def test_erro_do_modelo_no_meio_vira_evento_de_erro(db_mini):  # Review Focus 3
    modelo = ModeloFalso([[TextoParcial("Começo"), ErroModelo("O limite de uso do Gemini foi atingido. Tente de novo em alguns minutos.", True)]])
    ev = list(agente(modelo).responder("x", []))
    assert ev[-2].tipo == "erro" and ev[-1].completa is False

def test_historico_longo_e_cortado_mas_pergunta_atual_fica(db_mini):  # Review Focus 4
    historico = [("usuario", "p" * 30_000), ("assistente", "r" * 30_000), ("usuario", "ultima anterior")]
    modelo = ModeloFalso([[TextoParcial("ok"), FimModelo()]])
    list(agente(modelo, orcamento_historico=40_000).responder("PERGUNTA ATUAL", historico))
    turnos = modelo.chamadas[0]["turnos"]
    assert turnos[-1].texto == "PERGUNTA ATUAL" and sum(len(t.texto or "") for t in turnos[:-1]) <= 40_000

def test_norma_revogada_citada_gera_aviso_de_vigencia(db_mini): ...  # ler 8.666 art. 65 → aviso com "revogada"
def test_parecer_usa_modelo_pro_e_termina_com_aviso_de_minuta(db_mini): ...
def test_documento_pedido_vai_para_o_fim(db_mini): ...  # gerar_documento → fim.documentos[0]["tipo"] == "parecer"
```
- [ ] **Step 2–4:** Rodar → FAIL; implementar; rodar → PASS.
- [ ] **Step 5: Commit** `feat(agente): laço do agente com verificação de citações`

---

### Task 6: Minutas em DOCX

**Files:**
- Create: `backend/seinfra/agente/documento.py`
- Test: `backend/tests/test_documento.py`

**Interfaces:**
- Produces: `gerar_docx(tipo: Literal["parecer","checklist","nota_tecnica"], titulo: str, conteudo_markdown: str, data: date) -> bytes`.
  - Cabeçalho (3 linhas, centralizado): `PREFEITURA MUNICIPAL DE BELÉM`, `SECRETARIA MUNICIPAL DE OBRAS E INFRAESTRUTURA – SEINFRA`, `CONTROLE INTERNO`.
  - Título: `{PARECER|CHECKLIST|NOTA TÉCNICA} Nº ____/{ano} – {titulo}`.
  - Corpo: Markdown simples → DOCX: `#`/`##`/`###` → títulos; `- `/`1. ` → listas; `**negrito**`; tabelas Markdown (`| a | b |`) → tabela Word com borda (para checklist).
  - Fecho: `Belém/PA, {data por extenso}.`, linha de assinatura `______________________________`, `Servidor(a) responsável – Controle Interno/SEINFRA`.
  - Rodapé: o aviso de minuta (Global Constraints).

- [ ] **Step 1: Testes que falham** (relendo com `python-docx`)

```python
def test_docx_tem_cabecalho_titulo_assinatura_e_aviso():
    doc = Document(io.BytesIO(gerar_docx("parecer", "Aditivo de prazo – Contrato 12/2025", "# Relatório\nTexto **forte**.", date(2026, 11, 30))))
    textos = [p.text for p in doc.paragraphs]
    assert textos[:3] == ["PREFEITURA MUNICIPAL DE BELÉM", "SECRETARIA MUNICIPAL DE OBRAS E INFRAESTRUTURA – SEINFRA", "CONTROLE INTERNO"]
    assert "PARECER Nº ____/2026 – Aditivo de prazo – Contrato 12/2025" in textos
    assert "Belém/PA, 30 de novembro de 2026." in textos
    assert AVISO_MINUTA in doc.sections[0].footer.paragraphs[0].text

def test_checklist_markdown_vira_tabela():
    md = "| Item | Base | Situação |\n|---|---|---|\n| ART | Lei 6.496, art. 1º | Atende |"
    doc = Document(io.BytesIO(gerar_docx("checklist", "Medição 3", md, date(2026, 11, 30))))
    assert doc.tables[0].cell(1, 0).text == "ART" and doc.tables[0].cell(1, 2).text == "Atende"
```
- [ ] **Step 2–4:** Rodar → FAIL; implementar; rodar → PASS.
- [ ] **Step 5: Commit** `feat(agente): minutas em DOCX`

---

### Task 7: Usuários, sessões e limite de tentativas

**Files:**
- Create: `backend/seinfra/web/__init__.py`, `backend/seinfra/web/auth.py`, `backend/seinfra/admin_cli.py`
- Test: `backend/tests/test_auth.py`

**Interfaces:**
- Produces:
  - `criar_usuario(conn, email: str, nome: str, senha: str) -> int` — senha ≥ 10 caracteres (`ValueError` em português); e-mail normalizado em minúsculas; argon2 (`argon2.PasswordHasher`).
  - `autenticar(conn, email: str, senha: str) -> int | None` — registra em `tentativas_login`; levanta `MuitasTentativas` se houver ≥ 5 falhas nos últimos 15 min para o e-mail (antes de conferir a senha).
  - `abrir_sessao(conn, usuario_id: int, horas: int) -> str` — token `secrets.token_urlsafe(32)`; grava só o `sha256` do token.
  - `usuario_da_sessao(conn, token: str | None) -> dict | None` — `{id, email, nome, admin}` ou `None` se ausente/expirado/forjado.
  - `fechar_sessao(conn, token: str) -> None`.
  - CLI `seinfra-admin criar-usuario --email X --nome Y` (senha lida com `typer.prompt(hide_input=True, confirmation_prompt=True)`).

- [ ] **Step 1: Testes que falham**

```python
def test_cria_usuario_e_autentica(db): ...  # autenticar certo → id; errado → None
def test_senha_curta_recusada(db): ...  # ValueError "pelo menos 10 caracteres"
def test_cinco_falhas_bloqueiam_por_15_minutos(db):  # Review Focus 5
    for _ in range(5): assert autenticar(db, "a@x.br", "errada-errada") is None
    with pytest.raises(MuitasTentativas): autenticar(db, "a@x.br", "senha-correta-1")
def test_sessao_expira_e_token_forjado_falha(db): ...  # horas=0 → None; token aleatório → None; banco guarda só hash
def test_cli_criar_usuario(db, monkeypatch): ...  # CliRunner com input="senha-correta-1\nsenha-correta-1\n"
```
- [ ] **Step 2–4:** Rodar → FAIL; implementar; rodar → PASS.
- [ ] **Step 5: Commit** `feat(web): usuários, sessões e limite de tentativas`

---

### Task 8: API FastAPI com SSE, conversas e auditoria

**Files:**
- Create: `backend/seinfra/web/repositorio.py`, `backend/seinfra/web/app.py`
- Test: `backend/tests/test_api.py`

**Interfaces:**
- Consumes: Tasks 5–7; `listar_normas`, `ler_dispositivo` (Plano 1).
- Produces: `criar_app(settings: Settings | None = None, fabrica_agente: Callable[[conn], Agente] | None = None) -> FastAPI` (a fábrica permite injetar `ModeloFalso` nos testes; em produção monta `GeminiLLM` + `CacheEmbedder`/`GeminiEmbedder` + harness padrão). App exportado como `seinfra.web.app:app` (`uvicorn seinfra.web.app:app`).
- Rotas (JSON; erros `{"detail": "<português>"}`):
  - `GET /api/saude` → `{"ok": true}` (sem login).
  - `POST /api/login {email, senha}` → 200 + cookie `seinfra_sessao`; 401 `"E-mail ou senha incorretos."`; 429 `"Muitas tentativas. Aguarde 15 minutos."`. `POST /api/logout` → 204. `GET /api/me` → usuário.
  - `GET /api/conversas` → lista `{id, titulo, atualizada_em}` do usuário (mais recente primeiro). `POST /api/conversas {titulo?}` → criada (título padrão `"Nova conversa"`). `GET /api/conversas/{id}` → `{id, titulo, mensagens:[{papel, conteudo, citacoes, avisos, modo, criada_em}]}`. `DELETE /api/conversas/{id}` → 204. Conversa de outro usuário → **404**.
  - `POST /api/conversas/{id}/mensagens {texto, modo?}` → `text/event-stream`; cada evento do agente como `event: <tipo>\ndata: <json>\n\n`. Grava a mensagem do usuário antes de chamar o agente; grava a do assistente só se `EventoFim.completa` (com citações e avisos); se incompleta, nada do assistente é gravado. Se a conversa ainda tem o título padrão, o título vira os primeiros 60 caracteres da primeira pergunta. Para cada `documentos` do fim: gera DOCX (Task 6), grava em `documentos_gerados` e emite `event: documento` `{id, tipo, titulo, url: "/api/documentos/{id}"}`.
  - `GET /api/documentos/{id}` → DOCX (`application/vnd.openxmlformats-officedocument.wordprocessingml.document`, `Content-Disposition: attachment; filename="<tipo>-<id>.docx"`); de outro usuário → 404.
  - `GET /api/normas?orgao=` → `listar_normas`; `GET /api/normas/{norma_id}/dispositivos/{artigo}` → partes do artigo (404 se não houver).
  - Sem cookie válido em rota protegida → 401 `"Faça login."`.
- Auditoria (`registrar_auditoria(conn, usuario_id, acao, normas_citadas=(), detalhe=None)`), sem texto de pergunta: `login_ok`, `login_falhou` (detalhe `{email}`), `pergunta` (detalhe `{conversa_id, modo, completa, n_citacoes, n_avisos}`, `normas_citadas` = norma_ids das citações), `documento_gerado` (detalhe `{documento_id, tipo}`), `conversa_apagada`.

- [ ] **Step 1: Testes que falham** (`TestClient(criar_app(settings_teste, fabrica_agente=lambda conn: Agente(ModeloFalso(...), ...)))`, `settings_teste.cookie_seguro = False`, usuário criado com `criar_usuario`)

```python
def test_rotas_protegidas_exigem_login(cliente): assert cliente.get("/api/conversas").status_code == 401
def test_login_e_fluxo_de_pergunta_com_sse(cliente_logado):
    cid = cliente_logado.post("/api/conversas", json={}).json()["id"]
    with cliente_logado.stream("POST", f"/api/conversas/{cid}/mensagens", json={"texto": "qual o limite do aditivo?"}) as r:
        corpo = "".join(r.iter_text())
    assert "event: ferramenta" in corpo and "event: fim" in corpo
    msgs = cliente_logado.get(f"/api/conversas/{cid}").json()["mensagens"]
    assert [m["papel"] for m in msgs] == ["usuario", "assistente"] and msgs[1]["citacoes"][0]["artigo"] == "125"
def test_resposta_incompleta_nao_e_gravada(cliente_logado_com_erro): ...  # Review Focus 3: só a mensagem do usuário fica
def test_conversa_de_outro_usuario_da_404(cliente_logado, db): ...      # Review Focus 5
def test_login_bloqueia_apos_5_falhas(cliente): ...                     # 6ª tentativa → 429
def test_documento_gerado_e_baixado(cliente_logado_parecer): ...        # event: documento → GET url → DOCX válido
def test_auditoria_sem_texto_da_pergunta(cliente_logado, db):
    ...  # após uma pergunta: linha 'pergunta' com normas_citadas == ['lei-14133-2021'] e o texto da pergunta ausente de todas as colunas
def test_titulo_da_conversa_vira_a_primeira_pergunta(cliente_logado): ...
```
- [ ] **Step 2–4:** Rodar → FAIL; implementar; rodar → PASS.
- [ ] **Step 5: Verificar no ar:** `uv run uvicorn seinfra.web.app:app --port 8000` com um usuário criado; `curl -c c.txt -X POST localhost:8000/api/login …`; `curl -b c.txt -N -X POST …/mensagens -d '{"texto":"o que diz o art. 125 da Lei 14.133?"}'` com o Gemini real (uma pergunta; cota do plano gratuito). Esperado: eventos `ferramenta`, `texto`, `citacoes`, `fim` com `completa: true`.
- [ ] **Step 6: Commit** `feat(web): API com SSE, conversas, documentos e auditoria`

---

### Task 9: Avaliação do agente com as perguntas-gabarito

**Files:**
- Create: `backend/seinfra/agente/avaliacao.py`; Modify: `backend/seinfra/admin_cli.py`
- Test: `backend/tests/test_avaliacao_agente.py`

**Interfaces:**
- Consumes: `Agente` (Task 5), `corpus/perguntas-gabarito.yaml` (Plano 1).
- Produces: `avaliar_agente(agente: Agente, perguntas: list[dict]) -> RelatorioAgente` com `acertos_citacao: float` (fração em que algum `esperado` aparece nas citações finais), `com_aviso_nao_verificada: int`, `incompletas: int`, `detalhes: list[dict]` (pergunta, citações, avisos, completa). CLI `seinfra-admin avaliar-agente [--limite N] [--espera-s 7]` (espera entre perguntas para respeitar a cota de requisições por minuto do plano gratuito) imprime o resumo e salva `corpus/_relatorios/avaliacao-agente.md`.

- [ ] **Step 1: Testes que falham** — `test_avaliar_agente_conta_acertos_e_avisos(db_mini)` com `ModeloFalso` (uma pergunta lê o artigo esperado → acerto; outra cita sem ler → `com_aviso_nao_verificada == 1`).
- [ ] **Step 2–4:** Rodar → FAIL; implementar; rodar → PASS.
- [ ] **Step 5: Rodar com o Gemini real** quando os embeddings do Plano 1 estiverem completos (`seinfra-corpus pendentes` = 0): `GEMINI_API_KEY=via-proxy uv run seinfra-admin avaliar-agente`. Meta: `acertos_citacao ≥ 0,8` e `com_aviso_nao_verificada == 0`. Se os embeddings ainda não estiverem completos, registrar no ledger e no PR que a medição fica pendente (não bloqueia o merge do código).
- [ ] **Step 6: Commit** `feat(agente): avaliação do agente com perguntas-gabarito`

---

## Fora deste plano (próximos)

- **Plano 3 — Processos enviados:** upload, OCR, índice por página, ferramentas `buscar_no_processo`/`ler_documento_enviado`, retenção de 90 dias; a skill `analise-documento` passa a usá-las.
- **Plano 4 — Interface:** Next.js com a skill designer-senior sobre esta API.
- **Plano 5 — Implantação.**
