# Plano 5 — Gemini e Claude configuráveis: Plano de Implementação

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Quem responde às perguntas (Gemini ou Claude) e quem faz o OCR passam a ser escolhidos só por configuração. Quando o provedor principal está sobrecarregado, o outro responde, com aviso visível.

**Architecture:** Um novo adaptador `ClaudeLLM` implementa o mesmo protocolo `ModeloLLM` do `GeminiLLM` e usa a Messages API com streaming e laço de ferramentas manual. `criar_provedores(settings)` monta o provedor principal e o reserva (`Provedor`). `Agente.responder` recomeça a pergunta no reserva quando o principal falha por sobrecarga antes de qualquer texto da resposta. O OCR ganha `ClaudeOcr`, usado só quando escolhido de propósito. Os embeddings continuam no Gemini.

**Tech Stack:** Python 3.12, FastAPI, SDK oficial `anthropic` (2.17.x), `google-genai`, psycopg 3 + Postgres 16, pytest; Next.js/Vitest só para o rótulo da origem `ocr_claude`.

**Spec:** `docs/superpowers/specs/2026-12-06-provedores-llm-design.md`

## Global Constraints

- O padrão continua Gemini. Sem configurar nada, o comportamento observável não muda.
- Usar só o SDK oficial `anthropic` (`uv add anthropic`), nunca shims compatíveis com outros provedores.
- Variáveis novas, com os padrões exatos:
  - `SEINFRA_PROVEDOR` = `gemini` (padrão) | `claude`.
  - `SEINFRA_PROVEDOR_RESERVA` = `gemini` | `claude` | `nenhum`. Ausente = automático: o outro provedor se a chave dele existir.
  - `ANTHROPIC_API_KEY`.
  - `SEINFRA_CLAUDE_CHAT_MODEL` e `SEINFRA_CLAUDE_PARECER_MODEL`: padrão `claude-opus-5-5`.
  - `SEINFRA_CLAUDE_ESFORCO_CONSULTA` (padrão `low`), `SEINFRA_CLAUDE_ESFORCO_ANALISE` (padrão `medium`), `SEINFRA_CLAUDE_ESFORCO_PARECER` (padrão `high`).
  - `SEINFRA_OCR` aceita `gemini` | `tesseract` | `claude`. `SEINFRA_CLAUDE_OCR_MODEL`: padrão `claude-opus-5-5`.
  - `SEINFRA_LLM_TIMEOUT_S` (padrão 120), com `SEINFRA_GEMINI_TIMEOUT_S` aceito como nome alternativo.
- Mapeamento de esforço:
  - modo `consulta`, ou sem modo → `"consulta"`;
  - modo `analise` e o sumário das peças → `"analise"`;
  - modos `parecer`, `checklist` e `nota_tecnica` → `"parecer"`.
  - `MODOS_PARECER` (que escolhe o modelo e o AVISO_MINUTA) não muda.
- Chave "presente" = qualquer valor não vazio, inclusive `via-proxy`.
- Chave de API nunca aparece em código, git, log ou mensagem de erro mostrada ao usuário.
- No Claude: nada de `temperature`/`top_p`/prefill/`tool_choice` forçado (o Opus 5.5 responde 400). Usar `max_tokens=64000` com streaming e `thinking={"type": "adaptive"}`. O texto do raciocínio nunca é mostrado.
- Uma camada só de reserva e um aviso só por resposta. Com outro provedor disponível, o `GeminiLLM` é criado sem o modelo reserva do mesmo provedor.
- O OCR pelo Claude só roda com `SEINFRA_OCR=claude`. A reserva do OCR continua sendo o Tesseract.
- Testes sem rede usam clientes falsos. O teste com modelo real só roda com `SEINFRA_TESTE_VIVO=1`.
- Gasto real de API (avaliação com o Claude) só com aprovação do usuário e estimativa de custo antes.
- Commits: autor `Claude <noreply@anthropic.com>`, trailers da sessão. O commit roda num comando e o push em outro.

## Review Focus

1. **Recusa servida pelo modelo de fallback do servidor** (`fallbacks: "default"`), inclusive no meio do stream. Esperado: a resposta sai, e um aviso diz qual modelo a terminou. Outro modelo respondendo nunca fica escondido. Teste na Task 2.
2. **`max_tokens` com um `tool_use` pela metade.** Esperado: nenhuma ferramenta roda com argumentos cortados, o texto já recebido fica, e o aviso de resposta truncada aparece. Teste na Task 2.
3. **Entrada de ferramenta malformada** (não é objeto, falta chave obrigatória, JSON ilegível no stream). Esperado: erro temporário em português e nenhuma ferramenta executada. Teste na Task 2.
4. **Chave ausente:**
   - no provedor escolhido;
   - numa reserva pedida explicitamente;
   - com `SEINFRA_OCR=claude`.

   Esperado: a aplicação não sobe, e a mensagem nomeia a variável que falta sem ecoar nenhum valor. Teste na Task 3.
5. **Erro da API com detalhes internos** (corpo, id da requisição, cabeçalhos). Esperado: a mensagem ao usuário é fixa, em português, sem `str(e)` do SDK. Teste na Task 2.

---

### Task 1: Esforço e conteúdo bruto na camada `ModeloLLM`

**Files:**
- Modify: `backend/seinfra/agente/llm.py`
- Modify: `backend/seinfra/agente/agente.py`
- Modify: `backend/seinfra/processos/sumario.py`
- Test: `backend/tests/test_llm.py`, `backend/tests/test_agente.py`, `backend/tests/test_sumario.py`

**Interfaces:**
- Produces:
  - `ModeloLLM.gerar(sistema: str, turnos: list[Turno], ferramentas: list[dict], modelo: str, esforco: str | None = None) -> Iterator[EventoModelo]`.
  - `Esforco = Literal["consulta", "analise", "parecer"]`.
  - Novo evento `RodadaBruta(conteudo: object)`. `EventoModelo` passa a incluir `RodadaBruta`.
  - `Turno.bruto: object | None = None`: conteúdo original do provedor para a rodada do modelo.
  - `esforco_do_modo(modo: str | None) -> Esforco` em `agente.py`, com `MODOS_ESFORCO_PARECER = {"parecer", "checklist", "nota_tecnica"}`.
  - `ModeloFalso.chamadas[i]["esforco"]`.

- [ ] **Step 1: Write the failing tests**

```python
# test_agente.py
def test_esforco_por_modo():
    assert esforco_do_modo(None) == "consulta"
    assert esforco_do_modo("consulta") == "consulta"
    assert esforco_do_modo("analise") == "analise"
    for m in ("parecer", "checklist", "nota_tecnica"):
        assert esforco_do_modo(m) == "parecer"

def test_agente_passa_esforco_e_guarda_rodada_bruta(...):
    # ModeloFalso: rodada 1 = [PedidoFerramenta(listar_normas), RodadaBruta(["bloco"]), FimModelo()], rodada 2 = texto
    # responder(..., modo="checklist")
    assert modelo.chamadas[0]["esforco"] == "parecer"
    turno_modelo = modelo.chamadas[1]["turnos"][-2]
    assert turno_modelo.papel == "modelo" and turno_modelo.bruto == ["bloco"]

# test_sumario.py
def test_sumario_usa_esforco_analise():
    ...; assert llm.chamadas[0]["esforco"] == "analise"

# test_llm.py
def test_gemini_aceita_esforco_e_ignora_bruto_do_turno():
    # GeminiLLM.gerar(..., esforco="parecer") com um Turno("modelo", texto="x", bruto=["claude"]):
    # os conteúdos enviados ao cliente falso são os mesmos que sem bruto
```

- [ ] **Step 2: Run** `cd backend && uv run pytest tests/test_agente.py tests/test_sumario.py tests/test_llm.py -q`. Expected: FAIL (`esforco_do_modo`/`RodadaBruta` não existem; `gerar` não aceita `esforco`).

- [ ] **Step 3: Implement**
  - `llm.py`:
    - `RodadaBruta` e `Turno.bruto`.
    - Parâmetro `esforco` no protocolo, no `GeminiLLM.gerar` (ignorado) e no `ModeloFalso` (registra o valor em `chamadas`).
  - `agente.py`:
    - `esforco_do_modo`.
    - Em `responder`, `gerar(..., esforco=esforco_do_modo(modo))`.
    - Guarda o último `RodadaBruta.conteudo` da rodada em `Turno("modelo", ..., bruto=...)`.
  - `sumario.py`: `llm.gerar(..., modelo, esforco="analise")`.

- [ ] **Step 4: Run** `cd backend && uv run pytest -q > /tmp/t1.log; tail -3 /tmp/t1.log`. Expected: tudo passa (320 + novos).

- [ ] **Step 5: Commit** `feat(agente): esforço por modo e conteúdo bruto da rodada no ModeloLLM`

---

### Task 2: Adaptador `ClaudeLLM`

**Files:**
- Modify: `backend/pyproject.toml`, `backend/uv.lock` (`uv add anthropic`)
- Create: `backend/seinfra/agente/claude.py`
- Test: `backend/tests/test_claude.py`

**Interfaces:**
- Consumes: Task 1 (`esforco`, `RodadaBruta`, `Turno.bruto`). `ESPERAS_REPETICAO`, `ErroModelo`, os eventos e `ChamadaFerramenta` de `llm.py`.
- Produces:
  - `criar_cliente_claude(settings) -> anthropic.Anthropic`: `api_key=settings.anthropic_api_key or "via-proxy"`, `timeout=settings.llm_timeout_s`, `max_retries=0`. A Task 3 cria `llm_timeout_s` e `anthropic_api_key` no `Settings`; até lá o teste usa um objeto simples.
  - `ClaudeLLM(client, esforcos: dict[str, str], dormir=None)` com o mesmo `gerar(...)` da Task 1. `esforcos` mapeia `"consulta"|"analise"|"parecer"` para `low|medium|high|xhigh|max` e fica em `self._esforcos` (a Task 3 testa esse atributo).
  - Constantes:
    - `AVISO_TRUNCADA_CLAUDE = "A resposta do Claude foi truncada por tamanho; peça a continuação se precisar."`
    - `ERRO_RECUSA = "O modelo recusou esta pergunta. Reformule e tente de novo."`
    - `ERRO_FERRAMENTA_INVALIDA = "O Claude gerou uma chamada de ferramenta inválida. Tente de novo."`
    - `ERRO_COTA_CLAUDE = "O limite de uso do Claude foi atingido. Tente de novo em alguns minutos."`
    - `ERRO_SEM_RESPOSTA_CLAUDE = "O Claude não respondeu. Tente de novo."`
    - `ERRO_CLAUDE = "Erro ao consultar o Claude (código {status}). Tente de novo mais tarde."`
    - `AVISO_FALLBACK = "O modelo {pedido} recusou parte da pergunta; esta resposta foi concluída pelo modelo {servido}."`

**Pedido à API** (verificar a assinatura no SDK instalado antes de escrever; o que faltar vira `extra_body` e uma linha de Ruling no ledger):

```python
client.beta.messages.stream(
    model=modelo, max_tokens=64000, system=sistema, messages=mensagens,
    tools=ferramentas_claude or omitido, thinking={"type": "adaptive"},
    output_config={"effort": esforcos[esforco or "consulta"]},
    cache_control={"type": "ephemeral"},
    betas=["server-side-fallback-2026-07-01"], fallbacks="default",
)
```

**Conversão de turnos:**
- `usuario`: só se tiver texto não vazio.
- `modelo`:
  - quando `bruto` é uma lista, vai `{"role": "assistant", "content": bruto}` intacto (preserva os blocos de raciocínio);
  - quando não, o turno é reconstruído: bloco de texto (se houver) e um bloco `tool_use` por chamada, com `id = c.id or f"chamada_{n}"`;
  - `ChamadaFerramenta.bruto` (parte do Gemini) é sempre ignorado.
- `ferramenta`: `{"role": "user", "content": [{"type": "tool_result", "tool_use_id": r.id or <id gerado na mesma ordem>, "content": json.dumps(r.resposta, ensure_ascii=False)}]}`.
- Ferramentas: `{"name": d["name"], "description": d["description"], "input_schema": d.get("parameters") or {"type": "object", "properties": {}}, "eager_input_streaming": True}`.

**Stream e final:**
- Eventos `type == "text"` viram `TextoParcial(event.text)`. Ao final, `msg = stream.get_final_message()`.
- Por `stop_reason`:
  - `refusal` → `ErroModelo(ERRO_RECUSA, False)`;
  - `max_tokens` → `AvisoModelo(AVISO_TRUNCADA_CLAUDE)`, sem emitir nenhum pedido de ferramenta;
  - `end_turn`/`tool_use`/`stop_sequence` → normal;
  - outro valor → `ErroModelo(f"O Claude interrompeu a resposta ({motivo}). Reformule a pergunta e tente de novo.", False)`.
- Cada bloco `tool_use` só vira `PedidoFerramenta(ChamadaFerramenta(b.name, b.input, b.id))` se `b.input` for dict com todas as chaves `required` do schema. Senão: `ErroModelo(ERRO_FERRAMENTA_INVALIDA, True)`. Um `ValueError` do iterador do stream (JSON ilegível) dá o mesmo erro.
- Fallback do servidor: se algum `msg.usage.iterations` tiver `type == "fallback_message"` e o motivo não for `refusal`, emite `AvisoModelo(AVISO_FALLBACK.format(pedido=modelo, servido=msg.model))`.
- Antes de `FimModelo()`: `RodadaBruta(msg.content)`.

**Erros e repetições** (laço próprio, como no Gemini; o SDK fica com `max_retries=0`):
- Mapeamento:
  - `anthropic.RateLimitError` → `ErroModelo(ERRO_COTA_CLAUDE, True, sobrecarga=True)`, sem repetir;
  - `OverloadedError`, `InternalServerError`, `APITimeoutError`, `APIConnectionError` e `APIStatusError` com `status_code >= 500` → `ErroModelo(ERRO_SEM_RESPOSTA_CLAUDE, True, sobrecarga=True)`;
  - demais `APIStatusError` → `ErroModelo(ERRO_CLAUDE.format(status=e.status_code), False)`.
- Capturar `OverloadedError` antes de `InternalServerError`. Nunca incluir `str(e)` na mensagem.
- Repete com `dormir(ESPERAS_REPETICAO[i])` só se o erro for temporário, nada tiver sido emitido e não for 429.

- [ ] **Step 1: Write the failing tests** em `tests/test_claude.py`. O cliente falso `ClienteClaudeFalso(roteiro)` tem:
  - `.beta.messages.stream(**kw)`: um gerenciador de contexto que itera eventos `NS(type="text", text=...)` (ou levanta a exceção do roteiro) e tem `get_final_message()`;
  - `.pedidos`: guarda os `kw`.

  Os erros vêm de `erro_api(cls, status)`, que monta `httpx.Response(status, request=httpx.Request("POST", "https://api.anthropic.com/v1/messages"))`.

```python
def test_texto_em_streaming_e_rodada_bruta(): eventos == [TextoParcial("Olá"), TextoParcial(" mundo"), RodadaBruta(conteudo), FimModelo()]
def test_pedido_leva_esforco_modelo_e_sem_temperatura(): kw["output_config"] == {"effort": "high"} para esforco="parecer"; kw["model"] == "claude-opus-5-5"; "temperature" not in kw; kw["max_tokens"] == 64000
def test_ferramentas_convertidas_para_input_schema(): kw["tools"][0] == {"name": "buscar_normas", "description": ..., "input_schema": {...}, "eager_input_streaming": True}
def test_sem_ferramentas_nao_envia_tools(): "tools" not in kw
def test_tool_use_vira_pedido_com_id(): PedidoFerramenta(ChamadaFerramenta("ler_dispositivo", {"norma_id": "x", "artigo": "1"}, "toolu_1"))
def test_turno_modelo_com_bruto_e_reenviado_intacto(): kw["messages"][1] == {"role": "assistant", "content": bruto}
def test_turno_sem_bruto_reconstroi_tool_use_e_tool_result_com_mesmo_id(): ids iguais entre tool_use e tool_result; json.loads(content) == resposta
def test_bruto_do_gemini_na_chamada_e_ignorado(): ChamadaFerramenta(..., bruto=object()) → bloco tool_use montado de nome/args
def test_max_tokens_avisa_e_nao_emite_ferramenta(): tool_use parcial + texto → [TextoParcial, AvisoModelo(AVISO_TRUNCADA_CLAUDE), RodadaBruta, FimModelo], nenhum PedidoFerramenta
def test_recusa_vira_erro_definitivo(): ErroModelo com mensagem_usuario == ERRO_RECUSA, temporario False
def test_fallback_do_servidor_avisa_modelo_que_respondeu(): usage.iterations com fallback_message, msg.model="claude-opus-4-8" → AvisoModelo(AVISO_FALLBACK.format(pedido="claude-opus-5-5", servido="claude-opus-4-8"))
def test_entrada_de_ferramenta_sem_chave_obrigatoria_e_invalida(): input {"norma_id": "x"} → ErroModelo(ERRO_FERRAMENTA_INVALIDA, temporario=True)
def test_entrada_de_ferramenta_que_nao_e_objeto_e_invalida(): input "abc" → mesmo erro
def test_json_ilegivel_no_stream_e_invalido(): iterador levanta ValueError → mesmo erro
def test_sobrecarga_repete_duas_vezes_e_sinaliza_sobrecarga(): 3× OverloadedError 529 → dormir chamado com 2 e 5; ErroModelo.sobrecarga is True
def test_cota_nao_repete(): RateLimitError 429 → 1 pedido só; sobrecarga True; mensagem == ERRO_COTA_CLAUDE
def test_erro_nao_repete_depois_de_texto_emitido(): texto e depois APIStatusError 529 no meio → 1 pedido só; ErroModelo levantado após o TextoParcial
def test_erro_definitivo_nao_vaza_detalhes(): AuthenticationError 401 com corpo "sk-ant-segredo req_123" → mensagem == ERRO_CLAUDE.format(status=401); "sk-ant" not in mensagem e "req_" not in mensagem
```

- [ ] **Step 2: Run** `cd backend && uv run pytest tests/test_claude.py -q`. Expected: FAIL (`seinfra.agente.claude` não existe).
- [ ] **Step 3: Implement** `uv add anthropic` e `seinfra/agente/claude.py` conforme acima. Se o `fallbacks`, o `cache_control` de topo ou o `output_config` não estiverem na assinatura de `client.beta.messages.stream` do SDK instalado, passe por `extra_body` e registre uma linha de Ruling no ledger.
- [ ] **Step 4: Run** `cd backend && uv run pytest -q > /tmp/t2.log; tail -3 /tmp/t2.log`. Expected: tudo passa.
- [ ] **Step 5: Commit** `feat(agente): adaptador ClaudeLLM (Messages API, streaming, ferramentas, esforço)`

---

### Task 3: Configuração, provedores e montagem

**Files:**
- Modify: `backend/seinfra/config.py`
- Create: `backend/seinfra/agente/provedores.py`
- Modify:
  - `backend/seinfra/agente/llm.py` (`criar_cliente_gemini` usa `llm_timeout_s`);
  - `backend/seinfra/agente/agente.py` (`Agente` aceita `Provedor`);
  - `backend/seinfra/web/app.py` (`_fabrica_padrao`, `_processador_padrao`);
  - `backend/seinfra/admin_cli.py` (`_criar_agente`);
  - `README.md` (seção de configuração: variáveis novas; em desenvolvimento, `GEMINI_API_KEY=via-proxy` e `ANTHROPIC_API_KEY=via-proxy`).
- Test: `backend/tests/test_provedores.py`, `backend/tests/test_api.py`

**Interfaces:**
- Consumes: `ClaudeLLM`, `criar_cliente_claude` (Task 2); `GeminiLLM`, `criar_cliente_gemini`.
- Produces:
  - `Settings`, campos novos com os aliases das Global Constraints:
    - `provedor: Literal["gemini", "claude"]`;
    - `provedor_reserva: Literal["gemini", "claude", "nenhum"] | None` (None = automático);
    - `anthropic_api_key: str | None`;
    - `claude_chat_model`, `claude_parecer_model`, `claude_ocr_model: str`;
    - `claude_esforco_consulta`, `claude_esforco_analise`, `claude_esforco_parecer: Literal["low", "medium", "high", "xhigh", "max"]`;
    - `llm_timeout_s: int`, com `validation_alias=AliasChoices("SEINFRA_LLM_TIMEOUT_S", "SEINFRA_GEMINI_TIMEOUT_S")`;
    - `ocr: Literal["gemini", "tesseract", "claude"]`.

    `gemini_timeout_s` deixa de existir; atualizar as referências.
  - `@dataclass Provedor(nome: Literal["gemini", "claude"], llm: ModeloLLM, modelo_consulta: str, modelo_parecer: str)`, com `rotulo` (property): `"Gemini"` ou `"Claude"`.
  - `class ConfiguracaoInvalida(RuntimeError)`.
  - `validar_chaves(settings) -> None`. A mensagem nomeia a variável e nunca o valor, por exemplo: `"SEINFRA_PROVEDOR=claude exige ANTHROPIC_API_KEY."`. Regras:
    - o provedor escolhido precisa da sua chave;
    - `GEMINI_API_KEY` é sempre exigida, porque os embeddings ficam no Gemini;
    - uma `SEINFRA_PROVEDOR_RESERVA` explícita, diferente de `nenhum` e do principal, precisa da sua chave;
    - `SEINFRA_OCR=claude` exige `ANTHROPIC_API_KEY`.
  - `criar_provedores(settings, cliente_gemini=None, cliente_claude=None) -> tuple[Provedor, Provedor | None]`:
    - chama `validar_chaves`;
    - a reserva é o outro provedor quando ele foi pedido explicitamente, ou no modo automático quando a chave dele está presente;
    - não há reserva quando `nenhum`, quando é igual ao principal, ou no modo automático sem a outra chave;
    - um `GeminiLLM` leva `reserva=settings.modelo_reserva or None` só quando não há reserva de outro provedor;
    - os clientes são criados sob demanda, só para os provedores usados.
  - `Agente(modelo: ModeloLLM | Provedor, harness, conn, embedder, settings, max_rodadas=8, orcamento_historico=300_000, reserva: Provedor | None = None)`. Um `ModeloLLM` solto é embrulhado como `Provedor("gemini", modelo, settings.chat_model, settings.parecer_model)`, e assim os testes atuais seguem válidos. O modelo da rodada é `provedor.modelo_parecer if modo in MODOS_PARECER else provedor.modelo_consulta`.

- [ ] **Step 1: Write the failing tests** (`tests/test_provedores.py`, com `Settings(_env_file=None, ...)`; clientes falsos passados por parâmetro):

```python
def test_padrao_e_gemini_com_reserva_do_mesmo_provedor(): só GEMINI_API_KEY → principal.nome == "gemini", reserva is None, principal.llm._reserva == "gemini-3.5-flash-lite"
def test_com_as_duas_chaves_o_outro_provedor_e_reserva_e_sem_reserva_interna(): reserva.nome == "claude"; principal.llm._reserva is None
def test_claude_principal_usa_modelos_e_esforcos_claude(): principal.modelo_consulta == "claude-opus-5-5"; principal.llm._esforcos == {"consulta": "low", "analise": "medium", "parecer": "high"}
def test_reserva_nenhum_desliga_outro_provedor()
def test_provedor_sem_chave_recusa_com_nome_da_variavel(): SEINFRA_PROVEDOR=claude sem ANTHROPIC_API_KEY → ConfiguracaoInvalida com "ANTHROPIC_API_KEY" na mensagem
def test_reserva_explicita_sem_chave_recusa()
def test_ocr_claude_sem_chave_recusa()
def test_mensagem_de_erro_nao_ecoa_valor_de_chave(): GEMINI_API_KEY="segredo-xyz", PROVEDOR=claude sem a outra → "segredo-xyz" not in str(e)
def test_via_proxy_conta_como_chave_presente()
def test_timeout_aceita_nome_antigo(monkeypatch): SEINFRA_GEMINI_TIMEOUT_S=30 → Settings().llm_timeout_s == 30
# test_api.py
def test_app_nao_sobe_sem_a_chave_do_provedor(): criar_app(settings claude sem chave); with TestClient(app): → pytest.raises(ConfiguracaoInvalida)
# test_agente.py
def test_agente_com_provedor_usa_modelos_do_provedor(): Provedor("claude", ModeloFalso, "c-consulta", "c-parecer"); modo="parecer" → chamadas[0]["modelo"] == "c-parecer"
```

- [ ] **Step 2: Run** `cd backend && uv run pytest tests/test_provedores.py tests/test_api.py tests/test_agente.py -q`. Expected: FAIL (`seinfra.agente.provedores` não existe).
- [ ] **Step 3: Implement** o que está listado em Interfaces. A montagem fica assim:
  - `_fabrica_padrao`: `principal, reserva = criar_provedores(settings, cliente_gemini)` e `Agente(principal, ..., GeminiEmbedder(cliente_gemini, ...), settings, reserva=reserva)`;
  - `_processador_padrao`: usa `principal.llm` e `principal.modelo_consulta` para o sumário;
  - `admin_cli._criar_agente`: igual ao `_fabrica_padrao`.
- [ ] **Step 4: Run** `cd backend && uv run pytest -q > /tmp/t3.log; tail -3 /tmp/t3.log`. Expected: tudo passa.
- [ ] **Step 5: Commit** `feat(config): provedor da conversa e reserva configuráveis (Gemini/Claude)`

---

### Task 4: Reserva entre provedores em `Agente.responder`

**Files:**
- Modify: `backend/seinfra/agente/agente.py`
- Test: `backend/tests/test_agente.py`

**Interfaces:**
- Consumes: `Provedor`, `Agente(..., reserva=)` (Task 3); `ErroModelo.sobrecarga`.
- Produces:
  - `AVISO_RESERVA_PROVEDOR = "O provedor principal ({principal}, {modelo_principal}) está sobrecarregado ou sem cota; esta resposta foi feita pelo {reserva} ({modelo_reserva})."`
  - Comportamento: `responder` tenta `[principal, reserva]`, nessa ordem. Uma tentativa recomeça do zero:
    - `ContextoFerramentas` novo;
    - `turnos` = histórico + pergunta;
    - `resposta = ""`;
    - os avisos voltam aos de base (histórico cortado), e os avisos de modelo da tentativa anterior são descartados.

    A troca acontece só quando `ErroModelo.sobrecarga` é verdadeiro, nenhum `EventoTexto` foi emitido em nenhuma rodada da tentativa e existe reserva. Em qualquer outro caso vale o comportamento atual: `EventoErro` e depois `EventoFim(completa=False)`. Quando a reserva responde, o aviso de reserva é acrescentado aos avisos. Com os dois provedores falhando, o erro mostrado é o da reserva.

Para isso, extraia o laço de rodadas atual para um gerador privado `_tentativa(provedor, sistema, turnos, modo, ctx, avisos)`, que levanta `ErroModelo` e marca num dict de estado se emitiu texto. O pós-processamento (resposta vazia, AVISO_MINUTA, citações) roda uma vez só, com o `ctx` da tentativa que respondeu.

- [ ] **Step 1: Write the failing tests** (principal e reserva como `Provedor` sobre dois `ModeloFalso`):

```python
def test_sobrecarga_na_segunda_rodada_recomeca_na_reserva():
    # principal: rodada 1 = PedidoFerramenta(ler_dispositivo) ; rodada 2 = ErroModelo(sobrecarga=True)
    # reserva: rodada 1 = texto citando o art.
    # → EventoFim.completa True; o aviso AVISO_RESERVA_PROVEDOR (com "Gemini", "Claude" e os modelos) está nos avisos
    # → reserva.chamadas[0]["turnos"] == histórico + pergunta (sem as rodadas do principal)
def test_leituras_da_tentativa_descartada_nao_contam_para_citacoes():
    # o principal leu o art. X e caiu; a reserva cita X sem ler → aviso de citação não verificada para X
def test_minuta_da_tentativa_descartada_nao_sai_duplicada():
    # principal: gerar_documento e depois sobrecarga; reserva: gerar_documento → EventoFim.documentos tem 1 item
def test_sem_troca_depois_de_texto_mostrado():
    # principal: TextoParcial e depois ErroModelo(sobrecarga=True) → EventoErro, completa False, reserva.chamadas == []
def test_sem_troca_em_erro_que_nao_e_sobrecarga():
    # ErroModelo("x", False) → reserva não chamada
def test_os_dois_falham_mostra_erro_da_reserva():
    # os dois com sobrecarga → EventoErro com a mensagem da reserva; completa False
def test_sem_reserva_comportamento_atual(): o erro do principal é mostrado
```

- [ ] **Step 2: Run** `cd backend && uv run pytest tests/test_agente.py -q`. Expected: FAIL (a reserva nunca é chamada; falta o aviso).
- [ ] **Step 3: Implement** a extração `_tentativa` e o laço de provedores em `responder`.
- [ ] **Step 4: Run** `cd backend && uv run pytest -q > /tmp/t4.log; tail -3 /tmp/t4.log`. Expected: tudo passa.
- [ ] **Step 5: Commit** `feat(agente): pergunta recomeça no provedor reserva em caso de sobrecarga`

---

### Task 5: OCR pelo Claude

**Files:**
- Modify: `backend/seinfra/ocr.py`
- Modify: `backend/seinfra/db/schema.sql`
- Modify: `backend/seinfra/web/app.py` (`criar_ocr` recebe o cliente Claude quando `SEINFRA_OCR=claude`)
- Modify: `frontend/components/Painel.tsx` (`ORIGEM.ocr_claude = "OCR"`)
- Test: `backend/tests/test_ocr.py`, `backend/tests/test_db.py`, `frontend/tests/painel.test.tsx`

**Interfaces:**
- Consumes: `criar_cliente_claude` (Task 2); `settings.ocr`, `settings.claude_ocr_model` (Task 3); `PROMPT_OCR`, `CotaOcrEsgotada`, `OcrComReserva`, `TesseractOcr`.
- Produces:
  - `ClaudeOcr(client, modelo: str)`, com `ultimo_motor = "claude"` e `texto_da_pagina(png: bytes) -> str`.
    - O pedido é `client.messages.create(model=modelo, max_tokens=8000, output_config={"effort": "low"}, messages=[{"role": "user", "content": [{"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": b64}}, {"type": "text", "text": PROMPT_OCR}]}])`.
    - Devolve os blocos de texto juntos e com `.strip()`.
    - `stop_reason == "refusal"` → `RuntimeError("recusa do OCR")`, e só essa página vai ao Tesseract.
    - `anthropic.RateLimitError` → `CotaOcrEsgotada`, e o resto do documento vai ao Tesseract.
    - As demais exceções sobem, e só aquela página vai à reserva.
  - `criar_ocr(settings, cliente_gemini, cliente_claude=None)`: com `settings.ocr == "claude"`, devolve `OcrComReserva(ClaudeOcr(cliente_claude or criar_cliente_claude(settings), settings.claude_ocr_model), tesseract)`. Os ramos atuais não mudam.
  - Schema:
    - no `CREATE TABLE`, o `CHECK` de `paginas_documento.origem` inclui `'ocr_claude'`;
    - logo depois, um bloco `DO $$` idempotente. Se `paginas_documento_origem_check` existir sem `ocr_claude` no `pg_get_constraintdef`, ele faz `DROP CONSTRAINT` e `ADD CONSTRAINT paginas_documento_origem_check CHECK (origem IN ('texto','ocr_gemini','ocr_tesseract','ocr_claude','pendente_ocr','vazia'))`.

- [ ] **Step 1: Write the failing tests**

```python
# test_ocr.py (cliente falso com .messages.create)
def test_claude_ocr_envia_png_base64_e_prompt(): content[0]["source"]["data"] == base64(png); content[1]["text"] == PROMPT_OCR; devolve "texto"
def test_claude_ocr_cota_vira_cota_esgotada(): RateLimitError 429 → pytest.raises(CotaOcrEsgotada)
def test_claude_ocr_recusa_levanta(): stop_reason "refusal" → levanta (OcrComReserva manda a página ao Tesseract)
def test_criar_ocr_claude_tem_tesseract_de_reserva(): settings.ocr="claude" → OcrComReserva com principal ClaudeOcr
def test_extracao_com_claude_grava_origem_ocr_claude(): ultimo_motor "claude" → origem "ocr_claude"
# test_db.py
def test_schema_aceita_ocr_claude_e_e_idempotente(conn): aplicar_schema duas vezes; INSERT com origem 'ocr_claude' passa; 'xyz' falha com CheckViolation
def test_schema_migra_check_antigo(conn): troca o CHECK pela versão antiga (sem ocr_claude); aplicar_schema; INSERT 'ocr_claude' passa
```

```ts
// painel.test.tsx
it("mostra OCR para página lida pelo Claude", ...) // origem "ocr_claude" → "Texto da página: OCR"
```

- [ ] **Step 2: Run** `cd backend && uv run pytest tests/test_ocr.py tests/test_db.py -q` e `cd frontend && npx vitest run tests/painel.test.tsx`. Expected: FAIL (`ClaudeOcr` não existe; o CHECK recusa `ocr_claude`; o rótulo mostra `ocr_claude`).
- [ ] **Step 3: Implement** o que está listado em Interfaces.
- [ ] **Step 4: Run** `cd backend && uv run pytest -q > /tmp/t5.log; tail -3 /tmp/t5.log`, depois `cd frontend && npx vitest run && npx tsc --noEmit`. Expected: tudo passa.
- [ ] **Step 5: Commit** `feat(ocr): OCR pelo Claude por escolha explícita, com Tesseract de reserva`

---

### Task 6: Verificação ao vivo e avaliação de qualidade

**Files:**
- Create: `backend/tests/test_claude_vivo.py` (pulado sem `SEINFRA_TESTE_VIVO=1`)
- Modify: `README.md` (custo e como medir)

**Interfaces:**
- Consumes: tudo acima.

- [ ] **Step 1: Pedir a credencial** com `request_credential`: host `api.anthropic.com`, `header_name` `x-api-key`, sem prefixo, motivo "teste ao vivo do adaptador Claude". Nunca no chat. Se o usuário não tiver a chave, registre no ledger e no PR que a verificação ao vivo ficou pendente. Isso não bloqueia o PR.
- [ ] **Step 2: Escrever o teste vivo.** `test_claude_responde_e_chama_ferramenta`:
  - `ClaudeLLM(criar_cliente_claude(settings))`, com `ANTHROPIC_API_KEY=via-proxy`;
  - a pergunta "Use a ferramenta listar_normas." com a declaração `listar_normas`;
  - esperado: um `PedidoFerramenta` com nome `listar_normas` e uma `RodadaBruta`;
  - na segunda chamada, com o `tool_result`: `TextoParcial` não vazio e `FimModelo`.
- [ ] **Step 3: Run** `cd backend && SEINFRA_TESTE_VIVO=1 uv run pytest tests/test_claude_vivo.py -q`. Expected: PASS. Custo: centavos.
- [ ] **Step 4: Ponta a ponta.** Subir com `SEINFRA_PROVEDOR=claude GEMINI_API_KEY=via-proxy ANTHROPIC_API_KEY=via-proxy uv run uvicorn seinfra.web.app:app --port 8000` e fazer uma pergunta pela API (login + `POST /mensagens`, "o que diz o art. 125 da Lei 14.133?"). Expected: eventos `ferramenta`, `texto`, `citacoes`, `fim` com `completa: true`. Registrar no ledger. Apagar o usuário temporário.
- [ ] **Step 5: Avaliação (`avaliar-agente`).** Só com aprovação. Antes, mostrar ao usuário a estimativa: 10 perguntas × (~30 mil tokens de entrada e ~3 mil de saída por pergunta) no Opus 5.5 ($4/$20 por milhão) ≈ US$ 2 a 5. Com o "sim": `SEINFRA_PROVEDOR=claude GEMINI_API_KEY=via-proxy ANTHROPIC_API_KEY=via-proxy uv run seinfra-admin avaliar-agente`. Comparar com a marca do Gemini (90% de acerto de citação; `com_aviso_nao_verificada == 0`) e registrar no PR. Ajustes, se precisar, vão no harness (arquivos), nunca em código por provedor.
- [ ] **Step 6: Commit** `test(claude): verificação ao vivo opcional e notas de custo`
