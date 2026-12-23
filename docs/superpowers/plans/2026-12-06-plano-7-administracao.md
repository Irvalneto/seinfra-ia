# Administração pela web — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** O administrador inclui normas (PDF → relatório → aprovação → acervo) e gere usuários pela web, sem terminal.

**Architecture:** As normas enviadas pela web ficam numa tabela nova, `normas_enviadas`, e o PDF fica no volume de uploads. Uma fila em segundo plano converte e indexa cada norma reaproveitando o pipeline do acervo (`converter`, `dividir`, `gerar_relatorio`, `indexar_norma`). Ao ser aprovada, a norma vai para as mesmas tabelas `normas`/`dispositivos` do acervo do git. A gestão de usuários acrescenta as colunas `ativo` e `admin` (que passa a ter padrão false), rotas `/api/admin/*` protegidas por `admin_atual` e três telas Next.js novas.

**Tech Stack:** FastAPI, psycopg 3, PostgreSQL+pgvector, Next.js 15 (App Router), Vitest, Playwright.

**Spec:** `docs/superpowers/specs/2026-12-06-administracao-design.md` (spec-mãe: `docs/superpowers/specs/2026-11-28-ia-controle-interno-seinfra-design.md`)

## Global Constraints

- Português do Brasil em toda mensagem e tela; mensagens de erro fixas, sem rastro interno.
- Senhas nunca voltam na API, nunca vão para log nem para `auditoria.detalhe`. A regra mínima é `MIN_SENHA` (`seinfra/web/auth.py`).
- Toda rota `/api/admin/*` usa `admin_atual`: 401 sem sessão, 403 para quem não é administrador.
- Nenhuma ação deixa o sistema com zero administradores ativos. Ninguém desativa nem rebaixa a si mesmo.
- Uma norma só entra em `normas`/`dispositivos` por "aprovar", e nunca com o relatório marcando "Nenhum artigo detectado".
- O id de uma norma enviada segue `SLUG` (`^[a-z0-9-]+$`) e não pode existir em `normas` nem em `normas_enviadas`.
- Limite do PDF: `settings.max_upload_mb`. O PDF fica em `settings.uploads_dir / "normas" / f"{id}.pdf"`.
- Sem tokens de design novos: usar o `frontend/DESIGN.md` e os componentes e CSS modules existentes.
- Migrações idempotentes em `backend/seinfra/db/schema.sql`. Bancos existentes mantêm o `admin` atual dos usuários.

## Review Focus

1. Um usuário comum chamando `/api/admin/*` direto (sem a tela) recebe 403, e nenhuma escrita acontece.
2. Um usuário desativado com sessão aberta: a próxima requisição dele dá 401, e o login dele falha com a mensagem genérica.
3. O último administrador ativo tentando se rebaixar ou se desativar, ou outro administrador tentando desativá-lo, recebe 409, e o estado não muda.
4. Se o backend reinicia no meio da conversão ou da indexação, a norma é retomada. Se a cota acaba no meio da indexação, nada fica pela metade em `dispositivos` e o status vira `erro_cota`.
5. Um PDF escaneado com o OCR desligado gera "Nenhum artigo detectado", e "aprovar" é recusado (409). Um id que já existe no acervo do git é recusado no envio (409).

---

### Task 1: Usuários — esquema, permissões e API de administração

**Files:**
- Modify: `backend/seinfra/db/schema.sql`, `backend/seinfra/web/auth.py`, `backend/seinfra/web/app.py`, `backend/seinfra/admin_cli.py`, `backend/tests/conftest.py` (TRUNCATE)
- Create: `backend/seinfra/web/usuarios.py` (consultas e regras de gestão de usuários)
- Test: `backend/tests/test_admin_usuarios.py`

**Interfaces:**
- Produces:
  - `criar_usuario(conn, email, nome, senha, admin: bool = False) -> int`. O `admin_cli criar-usuario` passa `admin=True`.
  - `usuario_da_sessao` passa a devolver `{id, email, nome, admin}`, só de usuário ativo. `autenticar` recusa usuário inativo.
  - Dependência `admin_atual(request, conn) -> dict` dentro de `criar_app`.
  - Em `seinfra/web/usuarios.py`:
    - `listar(conn) -> list[dict]`, com `id, email, nome, admin, ativo, criado_em` e nunca o hash;
    - `alterar(conn, ator_id: int, alvo_id: int, *, admin: bool | None = None, ativo: bool | None = None) -> dict`, que levanta `UltimoAdmin` ou `ProprioUsuario`;
    - `trocar_senha(conn, alvo_id: int, nova: str) -> None`, que encerra as sessões do alvo e levanta `ValueError` quando a senha é curta;
    - `trocar_propria_senha(conn, usuario_id: int, atual: str, nova: str, token_atual: str) -> None`, que mantém só a sessão atual e levanta `SenhaAtualErrada`.
  - Rotas:
    - `GET /api/admin/usuarios`;
    - `POST /api/admin/usuarios` `{email, nome, senha, admin}` → 201;
    - `PATCH /api/admin/usuarios/{id}` `{admin?, ativo?}`;
    - `POST /api/admin/usuarios/{id}/senha` `{senha}` → 204;
    - `POST /api/me/senha` `{atual, nova}` → 204.
  - Erros: 409 com mensagens fixas para `UltimoAdmin` e `ProprioUsuario`, 422 para senha curta ou e-mail repetido, 404 para id inexistente.
  - Auditoria: as ações `usuario_criado`, `usuario_alterado`, `senha_trocada` e `senha_propria_trocada`, com `detalhe` `{alvo_id, campos}` e sem senha.

- [ ] **Step 1: Write the failing tests** em `test_admin_usuarios.py`. Usam a fixture `db_mini` e o `TestClient`, no padrão de `test_api.py`:
  - `test_usuario_comum_recebe_403_em_toda_rota_admin`: cria um usuário com `admin=False` e confere 403 em GET/POST/PATCH `/api/admin/usuarios` e em `POST /api/admin/usuarios/1/senha`. Depois, `SELECT count(*) FROM usuarios` continua igual.
  - `test_admin_cria_usuario_comum_por_padrao_e_sem_hash_na_resposta`: o POST sem `admin` devolve `admin == False`. Nem o POST nem o GET trazem a chave `senha_hash` ou a senha.
  - `test_desativar_encerra_sessao_e_bloqueia_login`: o usuário B loga, o admin faz PATCH `{ativo: false}`, a próxima requisição de B em `/api/me` dá 401, e o login de B dá 401 com a mesma mensagem da senha errada.
  - `test_ultimo_admin_nao_se_rebaixa_nem_se_desativa`: com um único admin, PATCH em si mesmo dá 409 nos dois campos, e o estado não muda.
  - `test_admin_nao_altera_a_si_mesmo_mesmo_havendo_outro_admin`: dá 409.
  - `test_rebaixar_outro_admin_e_permitido_quando_sobra_admin`: com A e B admins ativos, A rebaixa B → 200, e B passa a receber 403 em `/api/admin/usuarios`.
  - `test_trocar_senha_encerra_sessoes_do_alvo`: B loga, o admin troca a senha de B, a sessão antiga de B dá 401, e B loga com a senha nova.
  - `test_trocar_propria_senha_pede_a_atual_e_mantem_a_sessao_atual`: a senha atual errada dá 422 "A senha atual não confere."; a certa dá 204, a sessão atual continua, e uma segunda sessão do mesmo usuário cai.
  - `test_auditoria_sem_senha`: depois de criar o usuário e trocar a senha, nenhuma linha de `auditoria.detalhe::text` contém a senha usada.
  - `test_migracao_mantem_admin_dos_usuarios_existentes`: insere um usuário com `admin` true, reaplica `aplicar_schema` e confere que continua true e que `ativo` é true.

- [ ] **Step 2: Run** `cd backend && uv run pytest tests/test_admin_usuarios.py -q`. Expected: FAIL (as rotas não existem, 404/405).

- [ ] **Step 3: Implement**
  - Migração: `ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS ativo bool NOT NULL DEFAULT true; ALTER TABLE usuarios ALTER COLUMN admin SET DEFAULT false;`.
  - `usuario_da_sessao` e `autenticar` filtram por `ativo`.
  - Desativar um usuário e trocar a senha dele apagam as linhas dele em `sessoes`.
  - A contagem de administradores ativos roda na mesma transação, com `SELECT ... FOR UPDATE` nas linhas de admin, para dois pedidos simultâneos não deixarem zero administradores.

- [ ] **Step 4: Run** `uv run pytest tests/test_admin_usuarios.py tests/test_auth.py tests/test_api.py -q`. Expected: PASS. Depois, `uv run pytest -q`. Expected: tudo verde (390+ passed).

- [ ] **Step 5: Commit** `feat(admin): gestão de usuários com papéis e contas desativáveis`.

### Task 2: Normas enviadas — tabela, conversão, indexação e fila

**Files:**
- Modify: `backend/seinfra/db/schema.sql`, `backend/tests/conftest.py` (TRUNCATE `normas_enviadas`)
- Create: `backend/seinfra/admin/__init__.py`, `backend/seinfra/admin/normas.py`
- Test: `backend/tests/test_normas_enviadas.py`

**Interfaces:**
- Consumes:
  - `converter(Obtido, Fonte, Ocr|None) -> Convertido` e `Obtido(conteudo, extensao, fonte_url, sha256)`;
  - `dividir(...)`, `gerar_relatorio(...)`, `relatorio_md(...)` e `escrever_norma_md`;
  - `indexar_norma(conn, embedder, md_path) -> int`, `NormaVaziaError` e `CotaDiariaEsgotada`.
- Produces:
  - Tabela `normas_enviadas`:
    - colunas `id text PK`, `ficha jsonb` (os campos de `_BaseNorma` mais `ocr bool` e `colunas`), `nome_original`, `sha256`, `markdown text`, `relatorio jsonb`, `dispositivos jsonb` (lista `{rotulo, inicio}`, com `inicio` nos primeiros 160 caracteres), `status`, `erro`, `enviado_por bigint`, `criado_em`, `atualizado_em`;
    - CHECK de `status` em (`convertendo`, `aguardando_aprovacao`, `erro`, `indexando`, `erro_cota`, `aprovada`).
  - `id_sugerido(tipo: str, numero: str, ano: int) -> str`. Faz slug sem acento, minúsculo e com hífens: ("Instrução Normativa", "22/2021", 2021) → `instrucao-normativa-22-2021-2021`. Se o número já termina com o ano, não repete: `instrucao-normativa-22-2021`.
  - `registrar(conn, ficha: FichaNorma, pdf: bytes, nome: str, usuario_id: int, uploads_dir: Path) -> dict`. Levanta `IdEmUso`; grava o PDF e a linha com status `convertendo`.
  - `FichaNorma`: modelo pydantic com os campos de `_BaseNorma` (sem `notas_dispositivos`, `nomes_blocos` e `alteradora`), mais `ocr: bool = False` e `colunas: Literal[1, "auto"] = 1`.
  - `converter_enviada(conn, norma_id, uploads_dir, ocr: Ocr | None) -> None`. Leva de `convertendo` para `aguardando_aprovacao` ou `erro`; a mensagem de erro é fixa: "Não foi possível ler o PDF." ou "Falha na conversão. Confira o arquivo e envie de novo.".
  - `aprovar(conn, norma_id) -> None`. Leva `aguardando_aprovacao` ou `erro_cota` para `indexando`. Levanta `SemArtigos` quando `"Nenhum artigo detectado"` está nos alertas, e `EstadoInvalido` nos outros casos.
  - `indexar_enviada(conn, norma_id, embedder) -> None`. Leva de `indexando` para `aprovada`, ou para `erro_cota` em `CotaDiariaEsgotada` (sem nada indexado: `indexar_norma` já é transacional). A norma indexada tem `fonte_url = f"/api/normas/{id}/original"`.
  - `descartar(conn, norma_id, uploads_dir) -> None`. Levanta `EstadoInvalido` se a norma está `aprovada` ou `indexando`.
  - `markdown_completo(row) -> str`: o `.md` com o cabeçalho de dados, para baixar.
  - `class FilaNormas(fabrica_conexao, uploads_dir, ocr_factory, embedder)`:
    - `iniciar()`, `enfileirar(norma_id)` e `parar()`;
    - uma thread que, conforme o status, roda `converter_enviada` ou `indexar_enviada`;
    - `iniciar()` reenfileira as normas em `convertendo` e em `indexando`.

- [ ] **Step 1: Write the failing tests** em `test_normas_enviadas.py`, com `db` e `tmp_path`. Os PDFs vêm de `tests/pdfs.py` (`pdf_com_textos`, `pdf_sem_texto`), e o embedder é o `FakeEmbedder`.
  - `test_id_sugerido`: os dois casos acima, mais "Lei Complementar" ("131", 2009) → `lei-complementar-131-2009`.
  - `test_registrar_recusa_id_do_acervo_e_id_enviado`: um id presente em `normas` (via `db_mini`) e um já registrado levantam `IdEmUso`.
  - `test_converter_pdf_com_artigos_fica_aguardando_aprovacao`: um PDF com "Art. 1º ...", "Art. 2º ..." vai para o status `aguardando_aprovacao`, com `relatorio["n_artigos"] == 2` e `dispositivos[0]["rotulo"]` começando por "Art. 1".
  - `test_pdf_sem_texto_sem_ocr_bloqueia_aprovacao`: o relatório traz o alerta "Nenhum artigo detectado", e `aprovar` levanta `SemArtigos`.
  - `test_pdf_corrompido_vira_erro_com_mensagem_fixa`: com bytes `b"%PDF-lixo"`, o status vira `erro`, e a mensagem não tem "Traceback" nem nome de classe.
  - `test_aprovar_e_indexar_entra_no_acervo`: depois, `normas` tem o id com `fonte_url == "/api/normas/<id>/original"`, `dispositivos` tem 2 linhas, e o status é `aprovada`.
  - `test_cota_no_meio_da_indexacao_nao_deixa_nada_pela_metade`: com um embedder que levanta `CotaDiariaEsgotada`, o status vira `erro_cota`, nada entra em `dispositivos` nem em `normas` para o id, e um novo `aprovar` seguido de `indexar_enviada` com o `FakeEmbedder` termina `aprovada`.
  - `test_descartar_apaga_pdf_e_linha_e_recusa_aprovada`.
  - `test_fila_retoma_convertendo_e_indexando_ao_iniciar`: deixa duas linhas nesses status, faz `iniciar()` e espera até 5 s; elas terminam `aguardando_aprovacao` e `aprovada`.
  - `test_indexar_do_git_nao_apaga_norma_enviada`: depois de aprovada, `indexar_norma` de outra norma (`md_exemplo`) mantém a enviada em `normas`.
  - `test_markdown_completo_tem_frontmatter_e_corpo`.

- [ ] **Step 2: Run** `uv run pytest tests/test_normas_enviadas.py -q`. Expected: FAIL (`ModuleNotFoundError: seinfra.admin`).

- [ ] **Step 3: Implement** `seinfra/admin/normas.py` e a tabela.
  - O `indexar_enviada` escreve o `.md` num arquivo temporário e chama `indexar_norma`.
  - O `alertas` do relatório vem de `gerar_relatorio`.
  - As transições de status usam `UPDATE ... WHERE status = <esperado>`, para não processar duas vezes.

- [ ] **Step 4: Run** `uv run pytest tests/test_normas_enviadas.py -q`, depois `uv run pytest -q`. Expected: PASS e tudo verde.

- [ ] **Step 5: Commit** `feat(admin): normas enviadas — conversão, aprovação e indexação em segundo plano`.

### Task 3: Normas enviadas — API

**Files:**
- Modify: `backend/seinfra/web/app.py`
- Test: `backend/tests/test_api_admin_normas.py`

**Interfaces:**
- Consumes: Task 1 (`admin_atual`) e Task 2 (todas as funções e a `FilaNormas`).
- Produces:
  - `criar_app(..., fila_normas=None)`. A fila é criada sob demanda, como o processador (`obter_fila_normas()`), e é iniciada no ciclo de vida.
  - Rotas:
    - `GET /api/admin/normas/sugerir-id?tipo=&numero=&ano=` → `{id}`;
    - `POST /api/admin/normas` (multipart: `arquivo` e `ficha`, esta como texto JSON de `FichaNorma` com `id`) → 201 com a linha sem `markdown`;
    - `GET /api/admin/normas` → lista `{id, titulo, orgao, status, erro, criado_em, atualizado_em}`;
    - `GET /api/admin/normas/{id}` → a linha com `relatorio` e `dispositivos`, sem `markdown`;
    - `POST /api/admin/normas/{id}/aprovar` → 202;
    - `DELETE /api/admin/normas/{id}` → 204;
    - `GET /api/admin/normas/{id}/markdown` → `text/markdown` com `attachment; filename="<id>.md"`;
    - `GET /api/normas/{id}/original` → o PDF (`application/pdf`, inline) para qualquer usuário logado, 404 se não houver arquivo.
  - Erros:
    - 409 "Já existe uma norma com este identificador.";
    - 409 "A conversão não encontrou artigos; descarte e envie de novo (talvez com OCR).";
    - 409 "Esta norma não pode ser aprovada agora.";
    - 409 "Uma norma aprovada não pode ser descartada.";
    - 413 acima do limite;
    - 422 para PDF inválido (via `validar_arquivo`, aceitando só pdf) ou ficha inválida (mensagem "Confira os campos da ficha.").
  - Auditoria: as ações `norma_enviada`, `norma_aprovada` e `norma_descartada`.

- [ ] **Step 1: Write the failing tests**, com o `TestClient` e uma fila síncrona falsa (o `enfileirar` roda o passo na hora, com `FakeEmbedder` e OCR `None`):
  - `test_usuario_comum_403_e_nada_gravado` em todas as rotas `/api/admin/normas*`, contando as linhas de `normas_enviadas`.
  - `test_fluxo_enviar_conferir_aprovar`:
    - o POST devolve 201;
    - o GET de detalhe traz `status == "aguardando_aprovacao"`, `relatorio.n_artigos == 2` e não traz a chave `markdown`;
    - aprovar devolve 202;
    - `GET /api/normas/<id>` (rota do acervo) devolve 200 com 2 dispositivos;
    - `GET /api/normas/<id>/original` devolve 200 `application/pdf` com os mesmos bytes enviados.
  - `test_id_do_acervo_409` e `test_ficha_invalida_422` (id fora do `SLUG`, órgão desconhecido).
  - `test_pdf_acima_do_limite_413` (com `max_upload_mb=1` e 1,1 MB) e `test_docx_422`.
  - `test_aprovar_sem_artigos_409` (`pdf_sem_texto`) e `test_descartar_aprovada_409`.
  - `test_markdown_download` (o cabeçalho `content-disposition` traz o id).
  - `test_sugerir_id`.

- [ ] **Step 2: Run** `uv run pytest tests/test_api_admin_normas.py -q`. Expected: FAIL (404).

- [ ] **Step 3: Implement** as rotas. A leitura do upload segue o mesmo padrão de limite de `enviar_documento`.

- [ ] **Step 4: Run** `uv run pytest -q`. Expected: tudo verde.

- [ ] **Step 5: Commit** `feat(admin): API de envio, conferência e aprovação de normas`.

### Task 4: Frontend — sessão de administrador, menu, guarda e "Trocar minha senha"

**Files:**
- Modify: `frontend/lib/tipos.ts` (`Usuario.admin: boolean`), `frontend/lib/api.ts` (`patch` e `upload` com campos extras opcionais), `frontend/components/BarraSuperior.tsx`
- Create: `frontend/app/(app)/admin/layout.tsx` (guarda), `frontend/components/TrocarSenha.tsx`, `frontend/components/admin.module.css`
- Test: `frontend/tests/admin-acesso.test.tsx`, `frontend/tests/trocar-senha.test.tsx`

**Interfaces:**
- Produces:
  - `api.patch<T>(caminho, corpo)`;
  - `api.upload<T>(caminho, arquivo, aoProgredir?, campos?: Record<string,string>)`;
  - o link "Administração" (`/admin/normas`) na barra só quando `usuario.admin`, com `aria-current` quando o caminho começa com `/admin`;
  - `AdminLayout`, que faz `router.replace("/")` quando `usuario` carregou e `!usuario.admin` e não renderiza os filhos;
  - a navegação interna "Normas | Usuários";
  - `TrocarSenha`: diálogo aberto pelo nome do usuário na barra, com os campos atual, nova e repetir a nova. Recusa no cliente se as duas novas diferem ("As senhas novas não conferem."). Mostra o erro da API e fecha com "Senha trocada." no `Nota`.

- [ ] **Step 1: Write the failing tests** (Vitest e Testing Library, no padrão de `tests/login.test.tsx`):
  - a barra sem admin não tem o link "Administração", e com admin tem;
  - o layout admin com usuário comum chama `replace("/")` e não mostra o filho;
  - `TrocarSenha`: senhas novas diferentes não chamam a API; um 422 mostra a mensagem do servidor; um 204 mostra "Senha trocada.".
  - `api.upload` com `campos` coloca `ficha` no `FormData`.

- [ ] **Step 2: Run** `cd frontend && npx vitest run tests/admin-acesso.test.tsx tests/trocar-senha.test.tsx`. Expected: FAIL.

- [ ] **Step 3: Implement**.

- [ ] **Step 4: Run** `npx vitest run && npx tsc --noEmit`. Expected: tudo verde.

- [ ] **Step 5: Commit** `feat(web): menu de administração, guarda de acesso e troca de senha`.

### Task 5: Frontend — tela de usuários

**Files:**
- Create: `frontend/app/(app)/admin/usuarios/page.tsx`, `frontend/components/AdminUsuarios.tsx`
- Test: `frontend/tests/admin-usuarios.test.tsx`

**Interfaces:**
- Consumes: as rotas de usuários da Task 1, e `api.patch` e `api.post` da Task 4.
- Produces:
  - uma tabela com Nome, E-mail, Papel ("Administrador"/"Usuário"), Situação ("Ativo"/"Desativado") e Criado em (`lib/datas`);
  - as ações por linha: "Trocar senha", "Tornar administrador"/"Tirar de administrador" e "Desativar"/"Reativar";
  - as ações da própria linha ficam desabilitadas, com o título "Você não pode alterar a sua própria conta aqui.";
  - o formulário "Novo usuário" (nome, e-mail, senha, repetir, administrador);
  - os erros 409 e 422 da API aparecem junto da ação.
  - "Desativar" pede confirmação: "Desativar <nome>? A pessoa sai na hora e não consegue mais entrar."

- [ ] **Step 1: Write the failing tests**:
  - a lista é renderizada com o papel e a situação;
  - a própria linha tem as ações desabilitadas;
  - "Desativar" pede confirmação e envia `PATCH {ativo:false}`;
  - um 409 mostra a mensagem;
  - "Novo usuário" com as senhas diferentes não envia, e com tudo certo faz POST e a pessoa aparece na lista.

- [ ] **Step 2: Run** `npx vitest run tests/admin-usuarios.test.tsx`. Expected: FAIL.

- [ ] **Step 3: Implement**.

- [ ] **Step 4: Run** `npx vitest run && npx tsc --noEmit`. Expected: verde.

- [ ] **Step 5: Commit** `feat(web): tela de usuários`.

### Task 6: Frontend — telas de normas, ponta a ponta e roteiro

**Files:**
- Create:
  - `frontend/app/(app)/admin/normas/page.tsx`, `frontend/app/(app)/admin/normas/[id]/page.tsx`;
  - `frontend/components/AdminNormas.tsx`, `frontend/components/NovaNorma.tsx`, `frontend/components/RelatorioNorma.tsx`;
  - `frontend/e2e/admin.spec.ts`.
- Modify: `frontend/e2e/fixtures.ts` (rotas `/api/admin/*` simuladas), `deploy/LEIAME.md` (seção "Administração")
- Test: `frontend/tests/admin-normas.test.tsx`, `frontend/e2e/admin.spec.ts`

**Interfaces:**
- Consumes: as rotas da Task 3, e `api.upload` com `campos` da Task 4.
- Produces:
  - A lista de normas enviadas mostra o status em palavras:
    - `convertendo` = "Convertendo…";
    - `aguardando_aprovacao` = "Aguardando sua conferência";
    - `erro` = "Erro na conversão";
    - `indexando` = "Entrando no acervo…";
    - `erro_cota` = "Cota do Gemini esgotada";
    - `aprovada` = "No acervo".

    Enquanto houver uma norma em `convertendo` ou `indexando`, a lista se atualiza sozinha a cada 3 s.
  - `NovaNorma`:
    - pede título, tipo, número e ano;
    - o identificador é sugerido via `sugerir-id` e pode ser editado;
    - pede também órgão (select), situação (select), ementa, nota de vigência, apelidos separados por vírgula, "Ler páginas escaneadas (OCR)", "Diário oficial em duas colunas" e o PDF;
    - mostra o progresso do envio.
  - `RelatorioNorma`:
    - mostra Artigos, Lacunas, Páginas sem texto e Alertas;
    - a lista de dispositivos é rolável;
    - os botões são "Aprovar e incluir no acervo" (desabilitado com o motivo quando "Nenhum artigo detectado"), "Baixar .md" e "Descartar" (com confirmação);
    - em `erro_cota`, mostra o botão "Tentar de novo", que chama `aprovar`.

- [ ] **Step 1: Write the failing tests**:
  - **Vitest:**
    - mapeamento dos status;
    - o id é sugerido ao preencher tipo, número e ano;
    - o envio manda `ficha` em JSON com `apelidos` como lista;
    - o relatório com "Nenhum artigo detectado" deixa "Aprovar" desabilitado e mostra o motivo;
    - "Descartar" pede confirmação.
  - **`e2e/admin.spec.ts`**, com a API simulada nas fixtures:
    - o admin entra, abre Administração, envia uma norma e vê "Convertendo…";
    - a lista passa sozinha para "Aguardando sua conferência", o admin abre, aprova e vê "No acervo";
    - um usuário comum que abre `/admin/normas` volta para `/`;
    - em 390 px, `scrollWidth <= innerWidth` nas três telas.

- [ ] **Step 2: Run** `npx vitest run tests/admin-normas.test.tsx && npx playwright test e2e/admin.spec.ts --trace off`. Expected: FAIL.

- [ ] **Step 3: Implement**. Atualize também o `deploy/LEIAME.md`, numa seção "Administração":
  - como incluir uma norma e conferir o relatório;
  - criar usuários pela tela;
  - que o primeiro usuário, criado na instalação, é administrador.

- [ ] **Step 4: Run** `npx vitest run && npx tsc --noEmit && npx playwright test --trace off`. Expected: tudo verde. Depois, `cd ../backend && uv run pytest -q`. Expected: verde.

- [ ] **Step 5: Commit** `feat(web): telas de envio e conferência de normas; roteiro de administração`.
