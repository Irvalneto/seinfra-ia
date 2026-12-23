# Plano 4 — Interface web (Implementation Plan)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A interface web (Next.js) da IA do Controle Interno: login, consulta com histórico e citações abertas ao lado, análise de processos anexados, minutas DOCX e navegador do acervo — sobre a API FastAPI dos Planos 1–3.

**Architecture:** App Next.js (App Router, TypeScript) em `frontend/`, renderizado no cliente, na mesma origem da API: em desenvolvimento `next.config` reescreve `/api/*` para o FastAPI (`http://localhost:8000`); em produção o Caddy faz o mesmo (Plano 5). O cookie de sessão `seinfra_sessao` (httpOnly) é a única credencial. As respostas chegam por SSE (`fetch` + leitura do corpo, não `EventSource`, porque é POST). Dois endpoints de leitura novos no backend alimentam o painel lateral e o acervo.

**Tech Stack:** Next.js 15 (App Router) + React 19 + TypeScript; CSS Modules + tokens CSS (sem framework de UI); `react-markdown` + `remark-gfm`; `@fontsource-variable/source-serif-4`; Vitest + Testing Library (jsdom); Playwright (Chromium pré-instalado em `/opt/pw-browsers/chromium`); backend Python/FastAPI/pytest já existente.

**Spec:** `docs/superpowers/specs/2026-11-28-ia-controle-interno-seinfra-design.md` (§6.6 telas, §6.7 acesso) · contexto de produto `PRODUCT.md` · direção visual `.impeccable/surfaces/frontend-app-page-tsx.md` (contrato "Texto compilado") · skills `designer-senior` → `impeccable` (Operate) e `ui-ux-pro-max`.

## Global Constraints

- Português do Brasil em toda a interface (textos, erros, `lang="pt-BR"`, datas `dd/mm/aaaa`).
- Direção "Texto compilado" é contrato: resposta como texto normativo (sem balões, avatares, bolhas alternadas, chips soltos); citação como remissão no fluxo do texto; avisos como notas à margem (faixa âmbar com fio à esquerda); fios de 1px, sem sombras nem cartões flutuantes; um único acento (azul de remissão).
- Tokens (claro, padrão): `--papel #FBFAF7`, `--tinta #1B2430`, `--tinta-2 #4F5966`, `--fio #DDD8CE`, `--remissao #1F4E99`, `--nota-fundo #FBF1D6`, `--nota-fio #B7791F`, `--erro #B42318`, `--ok #2F6B3B`. Escuro (só via `prefers-color-scheme: dark`): `--papel #14181E`, `--tinta #E6E3DC`, `--tinta-2 #A7AFB9`, `--fio #2C333C`, `--remissao #8DB4F2`, `--nota-fundo #3A2F14`, `--nota-fio #D9A441`, `--erro #F0857A`, `--ok #8CC79A`. Todo par texto/fundo ≥ 4,5:1.
- Tipografia: corpo das respostas e textos de norma em Source Serif 4 (variável, auto-hospedada via `@fontsource-variable`); interface em `system-ui` stack. Nenhuma fonte carregada de CDN em tempo de execução.
- Coluna de leitura ≤ 68ch; layout desktop-first (uso no computador do trabalho), sem rolagem horizontal até 390px de largura (gutter 16px).
- Acessibilidade WCAG 2.2 AA: foco visível, tudo operável por teclado, `prefers-reduced-motion` respeitado; movimento só para estado (150–250 ms), nunca para revelar conteúdo.
- Nunca inventar identidade oficial: só o nome "Controle Interno · SEINFRA"; sem brasão, sem cores da Prefeitura.
- A interface nunca esconde avisos do backend (`aviso` SSE, `avisos` da mensagem, avisos de documento gerado).
- Sem segredos no frontend; nada de `localStorage` para dados de processo — só preferências (ex.: modo escolhido).
- Commits com autor `Claude <noreply@anthropic.com>` e o rodapé de atribuição da sessão; `uv run pytest -q` (backend) e `npm test` (frontend) verdes ao fim de cada tarefa.

**Fora deste plano:** telas de administração (envio/aprovação de normas e gestão de usuários) — exigem um pipeline novo no backend e ficam para um plano próprio; deploy (Docker Compose + Caddy) é o Plano 5.

## Review Focus

1. **Fluxo SSE interrompido** (queda de rede, proxy cortando aos ~2 min, servidor reiniciado) → a resposta parcial fica visível, aparece o erro "A resposta foi interrompida" com "Tentar de novo"; a tela nunca fica presa em "pensando". Teste na Task 3 e na Task 6.
2. **Sessão expirada no meio do uso** (401 em qualquer chamada) → vai para `/login?voltar=<rota>` e, após login, volta à conversa com o rascunho da pergunta preservado. Teste na Task 4.
3. **Conteúdo extremo** (resposta muito longa, tabela larga em Markdown, título de norma enorme, 40 citações) → sem rolagem horizontal da página a 390px; tabela rola dentro do próprio bloco; painel lateral vira gaveta abaixo de 1100px. Teste na Task 11.
4. **Upload recusado** (arquivo > 200 MB, renomeado, criptografado) → a mensagem 4xx da API aparece junto ao controle de anexar; nenhum item fantasma na lista. Teste na Task 9.
5. **Remissão ambígua** ("art. 1" quando duas normas citadas têm art. 1) → o link nunca abre a norma errada: abre a lista de citações daquela resposta. Teste na Task 6.

---

### Task 1: Backend — leitura de norma e de página de processo

**Files:**
- Modify: `backend/seinfra/web/app.py` (rotas novas junto às de normas e de documentos enviados)
- Modify: `backend/seinfra/busca/hibrida.py` (função nova)
- Test: `backend/tests/test_api_leitura.py`

**Interfaces:**
- Produces: `GET /api/normas/{norma_id}` → `{id, titulo, tipo, numero, ano, orgao, ementa, situacao, nota_vigencia, fonte_url, dispositivos: [{rotulo, artigo, hierarquia}]}` (um item por artigo, ordem do texto; 404 "Norma não encontrada.").
- Produces: `GET /api/documentos-enviados/{documento_id}/paginas/{numero}` → `{documento_id, numero, texto, origem}` (só do dono; 404 "Página não encontrada."; documento expirado → 410 "O documento expirou e foi apagado.").
- Produces: `listar_dispositivos(conn, norma_id: str) -> list[dict]` em `hibrida.py`.

- [ ] **Step 1: Write the failing tests** — `test_norma_com_lista_de_dispositivos` (db_mini: norma conhecida devolve `titulo` e `dispositivos[0]["rotulo"] == "Art. 1º"`, artigos sem repetição de partes), `test_norma_inexistente_404`, `test_pagina_do_processo_do_dono` (texto e origem da página 2), `test_pagina_de_outro_usuario_404`, `test_pagina_de_documento_expirado_410`, `test_rotas_exigem_login` (401 sem cookie).
- [ ] **Step 2: Run** `cd backend && uv run pytest tests/test_api_leitura.py -q` — Expected: FAIL (404 nas rotas novas).
- [ ] **Step 3: Implement** `listar_dispositivos` (um registro por `(artigo, rotulo)` com `parte = 0`, ordenado pela ordem do texto) e as duas rotas, reusando `usuario_atual` e `documento_do_usuario`.
- [ ] **Step 4: Run** `uv run pytest -q` — Expected: PASS, suíte inteira verde.
- [ ] **Step 5: Commit** `feat(web): leitura de norma completa e de página de processo`.

### Task 2: Esqueleto do frontend, tokens e proxy da API

**Files:**
- Create: `frontend/package.json`, `frontend/next.config.ts`, `frontend/tsconfig.json`, `frontend/vitest.config.ts`, `frontend/vitest.setup.ts`
- Create: `frontend/app/layout.tsx`, `frontend/app/globals.css` (tokens + reset + base tipográfica), `frontend/app/page.tsx` (redireciona para a conversa mais recente ou cria uma)
- Test: `frontend/tests/tokens.test.ts`
- Modify: `.gitignore` (`frontend/node_modules`, `frontend/.next`)

**Interfaces:**
- Produces: `next.config.ts` com `rewrites()` de `/api/:path*` para `${process.env.SEINFRA_API ?? "http://localhost:8000"}/api/:path*`.
- Produces: variáveis CSS dos tokens das Global Constraints em `:root` e no bloco escuro; classes utilitárias `.texto` (serif, 1.0625rem/1.6) e `.ui` (system-ui).
- Produces: scripts `npm run dev`, `npm run build`, `npm test` (vitest run), `npm run e2e` (playwright).

- [ ] **Step 1: Write the failing test** `tokens.test.ts` — lê `globals.css`, extrai pares (tinta/papel, tinta-2/papel, remissao/papel, remissao/nota-fundo, erro/papel) nos dois temas e afirma contraste ≥ 4.5 com uma função `contraste(hexA, hexB)` em `frontend/lib/contraste.ts`.
- [ ] **Step 2: Run** `cd frontend && npm test` — Expected: FAIL (arquivos não existem).
- [ ] **Step 3: Implement** o esqueleto (`create-next-app` não interativo ou manual), `lib/contraste.ts` (luminância relativa WCAG), `globals.css` com os tokens e `@import "@fontsource-variable/source-serif-4"`; `<html lang="pt-BR">`.
- [ ] **Step 4: Run** `npm test && npm run build` — Expected: PASS e build sem erros.
- [ ] **Step 5: Commit** `feat(frontend): esqueleto Next.js, tokens e proxy da API`.

### Task 3: Cliente da API e leitor de SSE

**Files:**
- Create: `frontend/lib/api.ts`, `frontend/lib/sse.ts`, `frontend/lib/tipos.ts`
- Test: `frontend/tests/sse.test.ts`, `frontend/tests/api.test.ts`

**Interfaces:**
- Produces (`tipos.ts`): `Citacao = CitacaoNorma | CitacaoPagina` (`CitacaoNorma {norma_id, norma_titulo, rotulo, artigo, situacao, nota_vigencia, fonte_url}`, `CitacaoPagina {documento_id, nome, pagina}`), `Mensagem {papel: "usuario"|"assistente", conteudo, citacoes, avisos, modo, criada_em}`, `Conversa`, `DocumentoEnviado`, `Norma`, `Dispositivo`, `Modo = "consulta"|"analise"|"parecer"|"checklist"|"nota_tecnica"`, `EventoSSE` (união discriminada por `tipo`: `texto | ferramenta | citacoes | aviso | erro | documento | fim`).
- Produces (`sse.ts`): `async function* lerEventos(corpo: ReadableStream<Uint8Array>): AsyncGenerator<EventoSSE>` — junta pedaços, separa por linha em branco, lê `event:`/`data:` (várias linhas `data:` concatenadas com `\n`), ignora comentários; se o fluxo acaba sem `fim`, lança `FluxoInterrompido`.
- Produces (`api.ts`): `class ErroApi extends Error {status: number}` com a mensagem `detail` da API; `api.get<T>(caminho)`, `api.post<T>(caminho, corpo?)`, `api.delete(caminho)`, `api.upload(caminho, arquivo: File, aoProgredir?: (fracao: number) => void)` (XHR para progresso), `perguntar(conversaId, texto, modo, sinal: AbortSignal): AsyncGenerator<EventoSSE>`; todo 401 dispara `aoExpirarSessao()` (registrável) antes de lançar.

- [ ] **Step 1: Write the failing tests** — `lerEventos`: evento partido em 3 pedaços no meio de um caractere UTF-8 ("ã") sai íntegro; dois eventos num pedaço saem os dois; `data:` multilinha; fluxo sem `fim` lança `FluxoInterrompido` depois de entregar os eventos recebidos (Review Focus 1). `api`: 404 com `{"detail":"Conversa não encontrada."}` vira `ErroApi(404, "Conversa não encontrada.")`; 401 chama o callback de sessão expirada; 422 com `detail` em lista usa a primeira `msg`.
- [ ] **Step 2: Run** `npm test` — Expected: FAIL.
- [ ] **Step 3: Implement** com `TextDecoder` em modo `stream: true`.
- [ ] **Step 4: Run** `npm test` — Expected: PASS.
- [ ] **Step 5: Commit** `feat(frontend): cliente da API e leitor de SSE`.

### Task 4: Login e sessão

**Files:**
- Create: `frontend/app/login/page.tsx`, `frontend/app/login/login.module.css`, `frontend/lib/sessao.tsx` (provedor + hook)
- Test: `frontend/tests/login.test.tsx`, `frontend/tests/sessao.test.tsx`

**Interfaces:**
- Consumes: `api`, `ErroApi`, `aoExpirarSessao` (Task 3).
- Produces: `<SessaoProvider>` (carrega `/api/me`; sem sessão → `router.replace("/login?voltar=" + rota)`), `useSessao(): {usuario, sair()}`; `guardarRascunho(conversaId, texto)` / `lerRascunho(conversaId)` em `sessionStorage` (só o texto da pergunta em edição).

- [ ] **Step 1: Write the failing tests** — login com credenciais erradas mostra "E-mail ou senha incorretos." junto ao formulário (via `role="alert"`); 429 mostra "Muitas tentativas. Aguarde 15 minutos."; sucesso vai para `voltar` (ou `/`); botão desabilitado e com rótulo "Entrando…" durante a chamada; 401 em qualquer chamada guarda o rascunho e redireciona com `voltar` (Review Focus 2); após login o rascunho volta ao compositor.
- [ ] **Step 2: Run** `npm test` — Expected: FAIL.
- [ ] **Step 3: Implement** página de login em coluna única centrada: nome "Controle Interno · SEINFRA", campos com rótulo visível, `autocomplete="username"`/`"current-password"`, mostrar/ocultar senha.
- [ ] **Step 4: Run** `npm test` — Expected: PASS.
- [ ] **Step 5: Commit** `feat(frontend): login e sessão`.

### Task 5: Estrutura da área de trabalho e lista de conversas

**Files:**
- Create: `frontend/app/(app)/layout.tsx`, `frontend/app/(app)/c/[id]/page.tsx`, `frontend/components/Conversas.tsx`, `frontend/components/BarraSuperior.tsx`, `frontend/components/area.module.css`
- Test: `frontend/tests/conversas.test.tsx`

**Interfaces:**
- Consumes: `api` (Task 3), `SessaoProvider` (Task 4).
- Produces: grade de três zonas — conversas (esquerda, 260px), leitura (centro, ≤ 68ch), painel (direita, 380px; Task 7) — que abaixo de 1100px recolhe o painel em gaveta e abaixo de 760px recolhe as conversas em gaveta com botão "Conversas"; `<Conversas atual={id}>` com "Nova consulta", lista por data ("Hoje", "Ontem", "dd/mm/aaaa"), apagar com confirmação inline (não modal) que avisa "Os processos anexados também serão apagados.".

- [ ] **Step 1: Write the failing tests** — lista ordenada como a API devolve e agrupada por dia; "Nova consulta" faz `POST /api/conversas` e navega para `/c/{id}`; apagar pede confirmação inline com o aviso sobre anexos e, confirmado, chama `DELETE` e sai da conversa apagada; título longo é truncado com reticências e `title` completo.
- [ ] **Step 2: Run** `npm test` — Expected: FAIL.
- [ ] **Step 3: Implement** a estrutura e a lista (barra superior fina com o nome e "Sair"; navegação "Consulta" / "Acervo").
- [ ] **Step 4: Run** `npm test` — Expected: PASS.
- [ ] **Step 5: Commit** `feat(frontend): área de trabalho e conversas`.

### Task 6: A resposta como texto compilado

**Files:**
- Create: `frontend/components/Resposta.tsx`, `frontend/components/Remissoes.ts`, `frontend/components/Nota.tsx`, `frontend/components/resposta.module.css`, `frontend/lib/conversa.ts` (estado da conversa e do fluxo)
- Test: `frontend/tests/remissoes.test.ts`, `frontend/tests/resposta.test.tsx`, `frontend/tests/conversa.test.ts`

**Interfaces:**
- Consumes: `perguntar`, `lerEventos`, tipos (Task 3).
- Produces: `useConversa(id) → {mensagens, enviar(texto, modo), emAndamento, etapa, erro, tentarDeNovo()}`; `etapa` traduz `ferramenta` para rótulos ("Consultando o acervo…" para `buscar_normas`/`ler_dispositivo`/`listar_normas`, "Lendo o processo…" para `buscar_no_processo`/`ler_paginas`/`sumario_do_processo`, "Redigindo a minuta…" para `gerar_documento`).
- Produces: `marcarRemissoes(texto: string, citacoes: Citacao[]): Trecho[]` — encontra "art. N"/"arts. N e M"/"Art. Nº" e "fls. N" (mesmas formas aceitas pelo backend) e devolve trechos `{tipo:"texto"}` ou `{tipo:"remissao", alvo: CitacaoNorma | CitacaoPagina | "lista"}`; menção que bate com mais de uma citação de norma, ou com nenhuma, vira `"lista"` / texto simples respectivamente.
- Produces: `<Resposta mensagem citacoes avisos documentos emAndamento>` renderiza Markdown (`react-markdown` + `remark-gfm`) em `.texto`, com remissões como links azuis que chamam `abrirNoPainel(alvo)` (Task 7); avisos como `<Nota>` ANTES do corpo (faixa âmbar, fio esquerdo, ícone e texto — nunca só cor); norma `revogada` em citação recebe "revogada" escrito e o rótulo riscado; documentos gerados como linha "Minuta: <título> — baixar DOCX" com o aviso de minuta; pergunta do usuário como linha de título em sans, sem balão.

- [ ] **Step 1: Write the failing tests** — `marcarRemissoes`: "conforme o art. 125" com uma citação art. 125 → remissão para ela; "art. 1" com duas citações de art. 1 de normas diferentes → alvo `"lista"` (Review Focus 5); "fls. 3/6" → remissões para páginas 3 e 6 quando citadas; artigo não citado → texto simples. `Resposta`: aviso "Citação não verificada no acervo…" aparece antes do corpo com `role="note"`; aviso de modelo reserva aparece; tabela larga fica dentro de um contêiner com `overflow-x: auto`. `useConversa`: eventos `texto` acumulam; `fim` com `completa:false` mantém o parcial e define `erro`; `FluxoInterrompido` define `erro = "A resposta foi interrompida."` e `tentarDeNovo` reenvia a mesma pergunta (Review Focus 1); evento `erro` temporário mostra a mensagem do backend.
- [ ] **Step 2: Run** `npm test` — Expected: FAIL.
- [ ] **Step 3: Implement**; durante o fluxo, mostrar a etapa atual numa linha discreta acima do texto em composição (sem animação de "digitando"; `aria-live="polite"`).
- [ ] **Step 4: Run** `npm test` — Expected: PASS.
- [ ] **Step 5: Commit** `feat(frontend): resposta como texto compilado, remissões e notas`.

### Task 7: Painel do dispositivo citado

**Files:**
- Create: `frontend/components/Painel.tsx`, `frontend/components/painel.module.css`, `frontend/lib/painel.tsx` (contexto `abrirNoPainel`)
- Test: `frontend/tests/painel.test.tsx`

**Interfaces:**
- Consumes: `GET /api/normas/{id}/dispositivos/{artigo}` (existente), `GET /api/documentos-enviados/{id}/paginas/{n}` (Task 1), tipos (Task 3).
- Produces: `<PainelProvider>` + `abrirNoPainel(alvo: CitacaoNorma | CitacaoPagina | "lista", citacoesDaResposta?: Citacao[])`; o painel mostra: para norma — rótulo, título da norma, situação ("vigente" / "revogada" escrito), nota de vigência em corpo menor, texto do dispositivo (todas as partes, com `hierarquia` como trilha), link "Ver na fonte" (`fonte_url`, nova aba); para página — "fls. N · <nome do arquivo>", origem ("texto digital" / "OCR"), texto da página; para `"lista"` — todas as citações da resposta, cada uma clicável. Sem resposta aberta, o painel lista as citações da última resposta.

- [ ] **Step 1: Write the failing tests** — clicar numa remissão de norma busca o dispositivo e mostra texto e situação; revogada aparece escrita, não só por cor; página expirada (410) mostra "O documento expirou e foi apagado."; `Esc` fecha a gaveta em telas estreitas e o foco volta ao link de origem.
- [ ] **Step 2: Run** `npm test` — Expected: FAIL.
- [ ] **Step 3: Implement**; o painel é coluna fixa ≥ 1100px e gaveta (`<dialog>` não modal com foco gerenciado) abaixo disso.
- [ ] **Step 4: Run** `npm test` — Expected: PASS.
- [ ] **Step 5: Commit** `feat(frontend): painel do dispositivo e da folha citada`.

### Task 8: Compositor da pergunta

**Files:**
- Create: `frontend/components/Compositor.tsx`, `frontend/components/compositor.module.css`
- Test: `frontend/tests/compositor.test.tsx`

**Interfaces:**
- Consumes: `useConversa().enviar` (Task 6), `guardarRascunho`/`lerRascunho` (Task 4), `<Anexar>` (Task 9, encaixe por prop `acaoAnexar`).
- Produces: `<Compositor conversaId onEnviar emAndamento>` fixo ao pé da coluna de leitura: área de texto que cresce até 8 linhas; seletor de modo como abas de texto "Consulta · Análise · Parecer" (Parecer abre sub-opção "Parecer / Checklist / Nota técnica"); `Enter` envia, `Shift+Enter` quebra linha; durante o fluxo o botão vira "Parar" (aborta o `fetch`); modo escolhido lembrado em `localStorage`.

- [ ] **Step 1: Write the failing tests** — `Enter` envia texto aparado com o modo atual; `Shift+Enter` não envia; texto vazio não envia; "Parar" aborta e a resposta parcial fica com a nota "Resposta interrompida por você."; rascunho é salvo ao digitar e restaurado ao abrir a conversa; foco vai para o compositor ao abrir uma conversa.
- [ ] **Step 2: Run** `npm test` — Expected: FAIL.
- [ ] **Step 3: Implement**.
- [ ] **Step 4: Run** `npm test` — Expected: PASS.
- [ ] **Step 5: Commit** `feat(frontend): compositor com modos`.

### Task 9: Processos anexados

**Files:**
- Create: `frontend/components/Anexar.tsx`, `frontend/components/Processos.tsx`, `frontend/components/processos.module.css`, `frontend/lib/processos.ts`
- Test: `frontend/tests/processos.test.tsx`

**Interfaces:**
- Consumes: `api.upload` (Task 3), rotas existentes `/api/conversas/{id}/documentos` (POST/GET), `/api/documentos-enviados/{id}` (GET/DELETE), `/reprocessar` (POST), `abrirNoPainel` (Task 7).
- Produces: `useProcessos(conversaId)` com sondagem a cada 3 s enquanto houver documento `recebido`/`processando` (para quando todos estiverem em estado final); `<Anexar>` (botão "Anexar processo" + arrastar e soltar sobre a coluna de leitura; aceita `.pdf,.docx`); `<Processos>` como faixa acima da conversa: nome, páginas, status escrito ("Recebido", "Processando 120 de 480 páginas", "Pronto", "Parcial — 3 páginas sem OCR", "Erro", "Expirado"), barra de progresso com `role="progressbar"`, "Ver peças" (sumário: peça e folhas, cada folha abre no painel), "Reprocessar" (parcial/erro), "Remover" com confirmação inline.

- [ ] **Step 1: Write the failing tests** — upload 413/422 mostra a mensagem da API junto ao botão e não adiciona item (Review Focus 4); upload ok adiciona item "Recebido" e começa a sondar; sondagem para quando todos estão prontos; "Parcial" mostra "Reprocessar"; sumário lista peças com folhas clicáveis; tipo de arquivo não aceito (ex.: .xlsx) recusado no cliente com "Envie PDF ou DOCX.".
- [ ] **Step 2: Run** `npm test` — Expected: FAIL.
- [ ] **Step 3: Implement**.
- [ ] **Step 4: Run** `npm test` — Expected: PASS.
- [ ] **Step 5: Commit** `feat(frontend): processos anexados`.

### Task 10: Navegador do acervo

**Files:**
- Create: `frontend/app/(app)/acervo/page.tsx`, `frontend/app/(app)/acervo/[norma]/page.tsx`, `frontend/components/acervo.module.css`
- Test: `frontend/tests/acervo.test.tsx`

**Interfaces:**
- Consumes: `GET /api/normas` (existente), `GET /api/normas/{id}` (Task 1), `GET /api/normas/{id}/dispositivos/{artigo}` (existente).
- Produces: `/acervo` — normas agrupadas por órgão (União, Pará, Belém, TCM-PA), cada uma com título, ementa e situação escrita; filtro por texto no cliente (título/ementa/número). `/acervo/{norma}` — cabeçalho da norma (título, ementa, situação, nota de vigência, "Ver na fonte"), índice de artigos à esquerda, texto do artigo escolhido no corpo `.texto`; URL `?art=125` abre direto o artigo (usada pelo painel: "Abrir no acervo").

- [ ] **Step 1: Write the failing tests** — agrupamento por órgão; filtro "14.133" deixa só a Lei 14.133; norma revogada mostra "revogada"; `?art=125` carrega o art. 125; norma inexistente mostra "Norma não encontrada." com link de volta.
- [ ] **Step 2: Run** `npm test` — Expected: FAIL.
- [ ] **Step 3: Implement**; adicionar no painel (Task 7) o link "Abrir no acervo" para `/acervo/{norma_id}?art={artigo}`.
- [ ] **Step 4: Run** `npm test` — Expected: PASS.
- [ ] **Step 5: Commit** `feat(frontend): navegador do acervo`.

### Task 11: Testes de ponta a ponta e responsividade

**Files:**
- Create: `frontend/playwright.config.ts`, `frontend/e2e/fixtures.ts` (respostas de API simuladas com `page.route`), `frontend/e2e/consulta.spec.ts`, `frontend/e2e/layout.spec.ts`, `frontend/e2e/ao-vivo.spec.ts`

**Interfaces:**
- Consumes: todas as telas; `launchOptions.executablePath = "/opt/pw-browsers/chromium"` se a versão do `@playwright/test` não achar o navegador pré-instalado; sempre `--trace off`.

- [ ] **Step 1: Write the tests** — `consulta.spec`: login → nova consulta → SSE simulado com texto, citação art. 125 e um aviso → nota aparece antes do corpo, clicar "art. 125" abre o painel com o texto; fluxo cortado sem `fim` mostra "A resposta foi interrompida." e "Tentar de novo" funciona. `layout.spec` (Review Focus 3): com resposta de 6.000 caracteres, tabela de 12 colunas, título de norma de 300 caracteres e 40 citações, `document.documentElement.scrollWidth <= innerWidth` em 390, 768, 1280 e 1440 px; abaixo de 1100px o painel é gaveta; teclado: Tab alcança compositor, remissões e painel com foco visível. `ao-vivo.spec` (marcado `@vivo`, fora do `npm run e2e` padrão): contra backend real com Gemini, pergunta "Qual o limite de acréscimo em contrato de obra por aditivo?" e espera citação "Art. 125".
- [ ] **Step 2: Run** `npm run e2e -- --trace off` — Expected: PASS (após as Tasks 2–10).
- [ ] **Step 3: Run** o `@vivo` uma vez com `uvicorn` e `npm run dev` no ar — Expected: resposta com remissão "Art. 125"; registrar no ledger (ou o bloqueio, se o Gemini estiver sem cota).
- [ ] **Step 4: Commit** `test(frontend): ponta a ponta e responsividade`.

### Task 12: Acabamento de design (impeccable) e DESIGN.md

**Files:**
- Create: `.impeccable/review/desktop.png`, `.impeccable/review/mobile.png`, `DESIGN.md`, `.impeccable/design.json`
- Modify: componentes apontados pela revisão

**Interfaces:**
- Consumes: contrato de direção em `.impeccable/surfaces/frontend-app-page-tsx.md`; `~/.claude/skills/impeccable/reference/craft-floor.md` (lido antes de qualquer edição de UI desta tarefa).

- [ ] **Step 1:** Capturar `desktop.png` (1440, página inteira) e `mobile.png` (390) da conversa com resposta real (fixtures da Task 11), mais a tela de login e o acervo; abrir cada imagem e conferir que mostra o que o nome diz.
- [ ] **Step 2:** Rodar `~/.claude/skills/impeccable/scripts/impeccable detect --json frontend/app frontend/components` uma vez; corrigir o que for mecânico.
- [ ] **Step 3:** Revisão final da skill: agente revisor novo (sem o histórico desta sessão) com pedido original, respostas confirmadas, contrato de direção, capturas, achados do detector e `craft-floor.md`; agir pela disposição (`ship` / `fix` / `rebuild` / `recapture`), no máximo duas rodadas.
- [ ] **Step 4:** Documentador: gerar `DESIGN.md` e `.impeccable/design.json` a partir do que foi construído (`reference/document.md`).
- [ ] **Step 5: Run** `npm test && npm run e2e -- --trace off && (cd ../backend && uv run pytest -q)` — Expected: tudo verde.
- [ ] **Step 6: Commit** `docs(design): revisão de acabamento e DESIGN.md`.
