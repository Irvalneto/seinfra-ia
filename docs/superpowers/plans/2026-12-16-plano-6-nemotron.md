# Plano 6 — Nemotron 3 Ultra como motor da conversa (avaliação): Plano de Implementação

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Com `SEINFRA_PROVEDOR=nemotron`, o NVIDIA Nemotron 3 Ultra responde às perguntas pela API gratuita da NVIDIA, com as mesmas ferramentas e o mesmo agente, e o resultado é medido com `avaliar-agente`.

**Architecture:** Um adaptador genérico `OpenAICompativelLLM` implementa o protocolo `ModeloLLM` (`backend/seinfra/agente/llm.py`) sobre a API Chat Completions com streaming e laço de ferramentas manual, no mesmo molde do `ClaudeLLM`. `criar_provedores` ganha o provedor `nemotron`, cuja reserva automática é o Gemini. Embeddings e OCR não mudam.

**Tech Stack:** Python 3.12, SDK oficial `openai` (novo; `uv add openai`), pydantic-settings, pytest com cliente falso.

**Spec:** `docs/superpowers/specs/2026-12-16-nemotron-design.md`

## Global Constraints

- O padrão continua Gemini. Sem configurar nada, o comportamento observável não muda.
- Variáveis novas, com os padrões exatos:
  - `SEINFRA_PROVEDOR` aceita `gemini` | `claude` | `nemotron`; `SEINFRA_PROVEDOR_RESERVA` aceita `gemini` | `claude` | `nemotron` | `nenhum`.
  - `NVIDIA_API_KEY` (no desenvolvimento, `via-proxy`: a chave real é segredo de rede do ambiente para `integrate.api.nvidia.com`).
  - `SEINFRA_NEMOTRON_BASE_URL`: padrão `https://integrate.api.nvidia.com/v1`.
  - `SEINFRA_NEMOTRON_CHAT_MODEL` e `SEINFRA_NEMOTRON_PARECER_MODEL`: padrão `nvidia/nemotron-3-ultra-550b-a55b`, salvo se a Task 1 Step 2 achar outro identificador no catálogo (aí vale o do catálogo, registrado em Resultados).
- Raciocínio: desligado em `consulta`; ligado em `analise` e `parecer`. O texto do raciocínio nunca é mostrado nem reenviado.
- Reserva automática: principal `nemotron` → `gemini`; principal `claude` → `gemini`; principal `gemini` → `claude` se `ANTHROPIC_API_KEY`/`SEINFRA_ANTHROPIC_API_KEY` existir, senão nenhuma. O Nemotron só é reserva se pedido em `SEINFRA_PROVEDOR_RESERVA`.
- Rótulo visível do provedor: `Nemotron`.
- Erros ao usuário: mensagens fixas em português, sem corpo da resposta, id de requisição ou cabeçalhos. 429, 5xx e tempo esgotado são sobrecarga (`ErroModelo(..., temporario=True, sobrecarga=True)`); 429 não é repetido.
- Ferramenta com argumentos ilegíveis, que não sejam objeto, sem chave obrigatória ou cortados por tamanho nunca roda.
- Chave nunca em código, git, log ou mensagem de erro.
- Testes sem rede usam cliente falso. O teste com modelo real só roda com `SEINFRA_TESTE_VIVO=1`.
- Commits: autor `Claude <noreply@anthropic.com>`, trailers da sessão. Commit e push em comandos separados.

## Review Focus

1. **Stream que termina sem `finish_reason`** (conexão cortada no meio). Esperado: nada mostrado → erro temporário de sobrecarga, repetido; texto já mostrado → erro sem repetição, texto recebido fica. Teste na Task 1.
2. **Argumentos de ferramenta em vários pedaços e duas chamadas paralelas intercaladas por `index`.** Esperado: cada chamada montada inteira, na ordem dos índices. Teste na Task 1.
3. **Raciocínio dentro de `content` como `<think>…</think>`** (em vez de `reasoning_content`), inclusive com a tag partida entre pedaços. Esperado: nada disso aparece como texto. Teste na Task 1.
4. **429 da camada gratuita durante a avaliação.** Esperado: nenhuma repetição, erro de sobrecarga, e o agente passa a pergunta ao Gemini com o aviso de reserva. Teste na Task 1 (mapeamento) e Task 2 (reserva automática).
5. **Histórico vindo de outro provedor** (chamadas do Gemini sem id; `bruto` do Claude em blocos). Esperado: histórico reconstruído com ids gerados e casados com as respostas, sem erro. Teste na Task 1.

---

### Task 1: Adaptador `OpenAICompativelLLM`

**Files:**
- Create: `backend/seinfra/agente/openai_compat.py`
- Modify: `backend/pyproject.toml`, `backend/uv.lock` (via `uv add openai`)
- Test: `backend/tests/test_openai_compat.py`

**Interfaces:**
- Consumes: de `seinfra.agente.llm`: `ModeloLLM`, `Turno`, `ChamadaFerramenta`, `RespostaFerramenta`, `TextoParcial`, `PedidoFerramenta`, `AvisoModelo`, `RodadaBruta`, `FimModelo`, `ErroModelo`, `Esforco`, `ESPERAS_REPETICAO`.
- Produces:
  - `criar_cliente_openai(base_url: str, api_key: str | None, timeout_s: int) -> openai.OpenAI` (com `max_retries=0`; chave ausente vira `"via-proxy"`).
  - `class OpenAICompativelLLM(client, rotulo: str, raciocinio: dict[str, bool], dormir=None)`, guardando `self._raciocinio` (lido nos testes da Task 2); `gerar(sistema, turnos, ferramentas, modelo, esforco=None) -> Iterator[EventoModelo]`.
  - Constantes com `{rotulo}`: `ERRO_COTA = "O limite de uso do {rotulo} foi atingido. Tente de novo em alguns minutos."`, `ERRO_SEM_RESPOSTA = "O {rotulo} não respondeu. Tente de novo."`, `ERRO_STATUS = "Erro ao consultar o {rotulo} (código {status}). Tente de novo mais tarde."`, `ERRO_INESPERADO = "Erro inesperado ao consultar o {rotulo}. Tente de novo."`, `ERRO_FERRAMENTA_INVALIDA = "O {rotulo} gerou uma chamada de ferramenta inválida. Tente de novo."`, `ERRO_FILTRO = "O {rotulo} recusou esta pergunta. Reformule e tente de novo."`, `AVISO_TRUNCADA = "A resposta do {rotulo} foi truncada por tamanho; peça a continuação se precisar."`; `MAX_TOKENS = 16384`.
  - `RodadaBruta.conteudo` é o dict da mensagem do assistente no formato Chat Completions (`{"role": "assistant", "content": str | None, "tool_calls": [...]}`), sem raciocínio.

- [ ] **Step 1: Pedir a credencial** com `request_credential`: host `integrate.api.nvidia.com`, sem `header_name` (Authorization: Bearer), motivo "avaliar o Nemotron 3 Ultra como motor da conversa". Nunca no chat.
- [ ] **Step 2: Conferir o serviço ao vivo** (sem custo na camada gratuita) e registrar em **Resultados** no fim deste plano:
  - `curl -s https://integrate.api.nvidia.com/v1/models -H "Authorization: Bearer via-proxy"` → o identificador exato do Nemotron 3 Ultra.
  - Uma chamada com `stream=True`, uma ferramenta trivial e `extra_body={"chat_template_kwargs": {"enable_thinking": True}}` e outra com `False` → onde chega o raciocínio (`delta.reasoning_content` ou `<think>` no `content`), se a chave liga/desliga o raciocínio e se `max_tokens=16384` é aceito. Se o controle de raciocínio for outro, use o que funcionar e registre.
- [ ] **Step 3: `uv add openai`** em `backend`.
- [ ] **Step 4: Escrever os testes que falham** em `tests/test_openai_compat.py`, com um `ClienteOpenAIFalso` que imita `client.chat.completions.create(**kw)` (guarda `kw`; cada item do roteiro é uma lista de chunks `NS(choices=[NS(delta=NS(content, reasoning_content, tool_calls), finish_reason)])` ou uma exceção). Testes:
  - `test_texto_em_partes_e_fim`: deltas "Olá, " e "mundo" com `finish_reason="stop"` → `[TextoParcial("Olá, "), TextoParcial("mundo"), RodadaBruta(...), FimModelo()]` e `RodadaBruta.conteudo == {"role": "assistant", "content": "Olá, mundo"}`.
  - `test_pedido_tem_sistema_ferramentas_e_raciocinio`: `kw["messages"][0] == {"role": "system", "content": "S"}`; `kw["stream"] is True`; `kw["max_tokens"] == 16384`; `kw["tools"][0] == {"type": "function", "function": {"name": ..., "description": ..., "parameters": ...}}` a partir de `DECLARACOES`; esforço `"consulta"` → `enable_thinking` falso; `"parecer"` → verdadeiro (com o campo do Step 2).
  - `test_raciocinio_nunca_vira_texto`: deltas com `reasoning_content="pensando"` → nenhum `TextoParcial` com "pensando", e a `RodadaBruta` não o contém.
  - `test_think_no_content_e_filtrado`: content em pedaços `"<thi"`, `"nk>segredo</th"`, `"ink>Resposta"` → só `TextoParcial`s cujo texto junto é `"Resposta"`. (Review Focus 3)
  - `test_ferramentas_em_pedacos_e_paralelas`: duas chamadas (`index` 0 e 1) com `arguments` partidos e intercalados, `finish_reason="tool_calls"` → dois `PedidoFerramenta` na ordem 0, 1, com `args` dict completos e os ids recebidos; `RodadaBruta.conteudo["tool_calls"]` com os dois. (Review Focus 2)
  - `test_argumentos_ilegiveis_ou_incompletos_nao_rodam`: (a) JSON ilegível, (b) JSON que é lista, (c) falta chave `required` → `ErroModelo` com `ERRO_FERRAMENTA_INVALIDA.format(rotulo="Nemotron")`, `temporario=True`, nenhum `PedidoFerramenta` emitido.
  - `test_length_avisa_e_nao_roda_ferramenta`: texto + chamada pela metade + `finish_reason="length"` → o texto sai, `AvisoModelo(AVISO_TRUNCADA...)`, nenhum `PedidoFerramenta`.
  - `test_content_filter_vira_erro_fixo`: `finish_reason="content_filter"` → `ErroModelo(ERRO_FILTRO...)`, `temporario=False`.
  - `test_stream_cortado_sem_finish_reason`: (a) nenhum texto antes → repete (o `dormir` falso é chamado) e, na segunda tentativa bem-sucedida, a resposta sai; (b) texto antes → `ErroModelo(ERRO_SEM_RESPOSTA...)`, `sobrecarga=True`, sem nova chamada. (Review Focus 1)
  - `test_erros_da_api_viram_mensagens_fixas`: `openai.RateLimitError` (429) → `ERRO_COTA`, `sobrecarga=True`, **uma** chamada só (Review Focus 4); `InternalServerError` (503) → repete até `len(ESPERAS_REPETICAO)+1` chamadas e então `ERRO_SEM_RESPOSTA`, `sobrecarga=True`; `APITimeoutError` → `ERRO_SEM_RESPOSTA`; `BadRequestError` (400) → `ERRO_STATUS` com `status=400`, `sobrecarga=False`; em todos, a mensagem não contém o corpo nem o id da requisição da exceção.
  - `test_historico_de_outro_provedor`: turnos com chamada do Gemini sem id e resposta sem id, depois um turno do Claude com `bruto` em lista de blocos → mensagens `assistant` com `tool_calls` de ids gerados (`chamada_1`…) e mensagens `{"role": "tool", "tool_call_id": <mesmo id>, "content": <json>}`; o `bruto` do Claude é ignorado e o turno reconstruído de `texto`/`chamadas`. (Review Focus 5)
  - `test_bruto_proprio_volta_intacto`: turno `modelo` com `bruto` dict desta classe → reenviado igual.
  - `test_sem_ferramentas_com_historico_de_ferramentas`: `ferramentas=[]` e histórico com chamadas → `kw["tools"]` declara só as usadas e `kw["tool_choice"] == "none"`.
  - `test_resposta_vazia_e_sobrecarga`: só raciocínio e `finish_reason="stop"`, sem texto nem ferramenta → `ErroModelo(ERRO_SEM_RESPOSTA...)`, `sobrecarga=True` (vai à reserva).
  - `test_criar_cliente_sem_repeticoes`: `criar_cliente_openai("https://x/v1", None, 30)` → `max_retries == 0`, `base_url` começa com `https://x/v1`, `api_key == "via-proxy"`.
- [ ] **Step 5: Run** `cd backend && uv run pytest tests/test_openai_compat.py -q`. Expected: FAIL (módulo inexistente).
- [ ] **Step 6: Implementar** `backend/seinfra/agente/openai_compat.py` com as Interfaces acima. Repetição igual à do `ClaudeLLM.gerar` (só repete erro temporário, sem texto emitido e que não seja cota). Montagem das chamadas por `index` do delta; JSON dos argumentos lido só no fim. O filtro de `<think>` guarda o início do `content` até decidir se começa com `<think>` e descarta até `</think>`.
- [ ] **Step 7: Run** `uv run pytest tests/test_openai_compat.py -q && uv run pytest -q`. Expected: tudo PASS (com o Postgres no ar).
- [ ] **Step 8: Commit** `feat(agente): adaptador OpenAICompativelLLM (Chat Completions, streaming, ferramentas)`.

### Task 2: Provedor `nemotron` na configuração

**Files:**
- Modify: `backend/seinfra/config.py`, `backend/seinfra/agente/provedores.py`, `backend/.env.example`
- Test: `backend/tests/test_provedores.py`

**Interfaces:**
- Consumes: `criar_cliente_openai`, `OpenAICompativelLLM` (Task 1).
- Produces:
  - `Settings`: `nvidia_api_key: str | None` (alias `NVIDIA_API_KEY`), `nemotron_base_url: str`, `nemotron_chat_model: str`, `nemotron_parecer_model: str`; `provedor` e `provedor_reserva` com `"nemotron"`.
  - `Provedor.nome` aceita `"nemotron"`; `rotulo == "Nemotron"`.
  - `criar_provedores(settings, cliente_gemini=None, cliente_claude=None, cliente_nemotron=None)`.

- [ ] **Step 1: Escrever os testes que falham** em `tests/test_provedores.py` (acrescentar `NVIDIA_API_KEY` e `SEINFRA_NEMOTRON_*` a `VARIAVEIS`; `CLIENTES` ganha `"cliente_nemotron": object()`):
  - `test_nemotron_principal_com_gemini_de_reserva`: `GEMINI_API_KEY="g"`, `NVIDIA_API_KEY="n"`, `SEINFRA_PROVEDOR="nemotron"` → principal `nome == "nemotron"`, `isinstance(llm, OpenAICompativelLLM)`, `modelo_consulta == "nvidia/nemotron-3-ultra-550b-a55b"` (ou o do Step 2 da Task 1), `rotulo == "Nemotron"`; reserva `nome == "gemini"` e `reserva.llm._reserva is None`.
  - `test_nemotron_raciocinio_por_modo`: `principal.llm._raciocinio == {"consulta": False, "analise": True, "parecer": True}`.
  - `test_nemotron_sem_chave_recusa`: sem `NVIDIA_API_KEY` → `ConfiguracaoInvalida` com `"NVIDIA_API_KEY"` na mensagem.
  - `test_nemotron_so_e_reserva_se_pedido`: Gemini principal com `NVIDIA_API_KEY` e sem chave do Claude → reserva `None`; com `SEINFRA_PROVEDOR_RESERVA="nemotron"` → reserva `nome == "nemotron"`. (Review Focus 4)
  - `test_reserva_nemotron_explicita_sem_chave_recusa`: `SEINFRA_PROVEDOR_RESERVA="nemotron"` sem `NVIDIA_API_KEY` → `ConfiguracaoInvalida` com `"NVIDIA_API_KEY"`.
  - `test_endereco_do_nemotron_configuravel`: `SEINFRA_NEMOTRON_BASE_URL="https://openrouter.ai/api/v1"` → `settings.nemotron_base_url` igual.
- [ ] **Step 2: Run** `uv run pytest tests/test_provedores.py -q`. Expected: FAIL.
- [ ] **Step 3: Implementar.** Em `provedores.py`: `_ROTULOS`, `_VARIAVEL_CHAVE` (`"nemotron": "NVIDIA_API_KEY"`), `_chave` lê a chave pelo nome, `_outro` → `{"gemini": "claude", "claude": "gemini", "nemotron": "gemini"}`, `montar` cria `OpenAICompativelLLM(cliente, "Nemotron", {"consulta": False, "analise": True, "parecer": True})`. Em `.env.example`: bloco comentado com `SEINFRA_PROVEDOR=nemotron`, `NVIDIA_API_KEY=via-proxy` e as três variáveis com os padrões.
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: tudo PASS.
- [ ] **Step 5: Commit** `feat(config): provedor nemotron (NVIDIA, formato OpenAI) com reserva no Gemini`.

### Task 3: Verificação ao vivo e avaliação

**Files:**
- Create: `backend/tests/test_nemotron_vivo.py` (pulado sem `SEINFRA_TESTE_VIVO=1`)
- Modify: este plano (seção Resultados)

**Interfaces:**
- Consumes: tudo acima.

- [ ] **Step 1: Escrever o teste vivo** `test_nemotron_responde_e_chama_ferramenta`, no molde de `tests/test_claude_vivo.py`: `OpenAICompativelLLM(criar_cliente_openai(s.nemotron_base_url, s.nvidia_api_key or "via-proxy", s.llm_timeout_s), "Nemotron", {...})`, ferramenta `listar_normas`, pedido "Use a ferramenta listar_normas e depois diga, em uma frase, quantas normas vieram." Esperado: um `PedidoFerramenta` `listar_normas`, uma `RodadaBruta`, `FimModelo`; na segunda chamada com o `tool_result`, `TextoParcial` não vazio e `FimModelo`.
- [ ] **Step 2: Run** `cd backend && SEINFRA_TESTE_VIVO=1 uv run pytest tests/test_nemotron_vivo.py -q`. Expected: PASS.
- [ ] **Step 3: Pré-condição do acervo.** A pergunta de ponta a ponta e a avaliação precisam do acervo indexado, que precisa do Gemini (`GEMINI_API_KEY` como variável de ambiente; não serve segredo de rede). Se `uv run seinfra-corpus pendentes` não for 0 e não houver chave do Gemini, registre o bloqueio em Resultados e pare aqui (Steps 4–5 ficam pendentes). Com a chave: `uv run seinfra-corpus indexar` (cota diária: se esgotar, registre e continue no dia seguinte).
- [ ] **Step 4: Ponta a ponta.** Subir `SEINFRA_PROVEDOR=nemotron SEINFRA_PROVEDOR_RESERVA=nenhum NVIDIA_API_KEY=via-proxy uv run uvicorn seinfra.web.app:app --port 8000`, criar usuário temporário, login, `POST /mensagens` com "o que diz o art. 125 da Lei 14.133?". Expected: eventos `ferramenta`, `texto`, `citacoes` (não vazio, com o art. 125), `fim` com `completa: true`. Registrar e apagar o usuário.
- [ ] **Step 5: Avaliação.** `SEINFRA_PROVEDOR=nemotron SEINFRA_PROVEDOR_RESERVA=nenhum NVIDIA_API_KEY=via-proxy uv run seinfra-admin avaliar-agente` (sem reserva: com o Gemini de reserva, toda falha do Nemotron seria respondida pelo Gemini e contada como acerto do Nemotron) (sem custo na camada gratuita; se vier 429, espaçar e repetir só as perguntas que falharam). Comparar com a marca do Gemini (90% de acerto de citação; `com_aviso_nao_verificada == 0`) e registrar em Resultados. Ajustes, se precisar, vão no harness (arquivos), nunca em código por provedor.
- [ ] **Step 6: Commit** `test(nemotron): verificação ao vivo opcional e resultado da avaliação`.

---

## Resultados

Execução de 2026-12-16:

- **Identificador do modelo:** `nvidia/nemotron-3-ultra-550b-a55b`, confirmado em `GET https://integrate.api.nvidia.com/v1/models` (lista pública).
- **Campos de raciocínio:** não conferidos ao vivo. O chat respondeu 401 (`Invalid JWT serialization`) com a credencial salva como segredo de rede, mesmo depois de ~2 minutos. Adotado `extra_body={"chat_template_kwargs": {"enable_thinking": bool}}`, conforme a ficha do modelo na NVIDIA.
- **Teste ao vivo (Task 3 Step 2):** bloqueado pelo mesmo 401. O adaptador devolveu a mensagem fixa "Erro ao consultar o Nemotron (código 401). Tente de novo mais tarde.", sem detalhes da API.
- **Ponta a ponta e avaliação (Steps 3–5):** pendentes. Dependem da chave da NVIDIA funcionar e do acervo indexado, que precisa de `GEMINI_API_KEY` no ambiente (hoje ausente: o Gemini responde "API key not valid").
