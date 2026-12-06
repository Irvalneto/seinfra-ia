# Plano 6 — Implantação numa VM com Docker Compose: Plano de Implementação

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Uma pasta `deploy/` que põe a IA do Controle Interno no ar numa VM pequena do Google Cloud, com HTTPS, a partir de um roteiro em português, testada localmente antes.

**Architecture:** Imagens do backend (Python 3.12 + Tesseract) e do frontend (Next.js standalone) construídas na VM; Compose com `db`, `backend`, `frontend`, `caddy` e `backup`; o Caddy manda `/api/*` direto ao backend (SSE sem buffer) e o resto ao frontend. Scripts: criação da VM (Cloud Shell), instalação e atualização (na VM).

**Tech Stack:** Docker Compose v2, pgvector/pgvector:pg16, python:3.12-slim + uv, node:22-slim, caddy:2, bash + shellcheck, gcloud.

**Spec:** `docs/superpowers/specs/2026-12-06-implantacao-design.md`

## Global Constraints

- Só o Caddy publica portas (80 e 443). `db`, `backend` e `frontend` ficam na rede interna.
- Segredos só no `deploy/.env` da VM (modo 600, no `.gitignore`), digitados sem eco; nada de chave em imagem, git, log ou argumento de comando.
- Imagens rodam como usuário não-root; a imagem do backend não leva `corpus/_originais/`, `.env`, `dados/` nem `.venv`.
- Backend: um único processo uvicorn (`--workers 1`), porque o processador de documentos roda dentro dele.
- Caddy: `/api/*` → `backend:8000` com `flush_interval -1`; o resto → `frontend:3000`. Site = `{$SEINFRA_DOMINIO}`.
- Sem domínio: `SEINFRA_DOMINIO=<ip com hífens>.sslip.io` (ex.: `34.95.1.2` → `34-95-1-2.sslip.io`).
- VM padrão: `e2-small`, `southamerica-east1-a`, Ubuntu 24.04 LTS, disco 30 GB, IP estático, 2 GB de swap; tudo parametrizável por variável.
- Volumes nomeados: `pgdata`, `uploads`, `caddy_data`, `caddy_config`, `backups`. Atualizar nunca apaga volume.
- Backup: `pg_dump` diário em `backups`, 7 dias guardados.
- Provedor padrão Gemini (`GEMINI_API_KEY` obrigatória); `ANTHROPIC_API_KEY`/`SEINFRA_PROVEDOR` opcionais.
- Textos para o usuário em português.

## Review Focus

1. **Reinício e atualização preservam dados:** `down` + `up` (e `atualizar.sh`) mantêm usuários, conversas e uploads. Teste no smoke da Task 3.
2. **Chave em branco ou digitada errada na instalação:** a instalação recusa Gemini vazia e nunca mostra a chave na tela nem no histórico do shell. Teste na Task 4.
3. **Pouca memória no build do Next.js na e2-small:** o swap existe antes do build. Teste na Task 4 (ordem no script, conferida por teste).
4. **Porta do banco exposta por engano:** o smoke falha se `db`, `backend` ou `frontend` publicarem porta. Teste na Task 3.
5. **SSE passando pelo Caddy:** o fluxo de uma pergunta chega como `text/event-stream` com eventos antes do fim, mesmo quando o modelo falha. Teste na Task 3.

---

### Task 1: Imagem do backend

**Files:**
- Create: `backend/Dockerfile`, `.dockerignore` (raiz; contexto de build = raiz do repo)
- Create: `deploy/testes/imagens.sh`

**Interfaces:**
- Produces: imagem `seinfra-backend` com `WORKDIR /app/backend`, layout `/app/backend`, `/app/harness`, `/app/corpus` (para `RAIZ_REPO`, `HARNESS_PADRAO` e `CORPUS_PADRAO` resolverem como no repo); comandos `seinfra-admin`, `seinfra-corpus` no PATH; `CMD uvicorn seinfra.web.app:app --host 0.0.0.0 --port 8000 --workers 1 --proxy-headers --forwarded-allow-ips '*'`; `SEINFRA_UPLOADS_DIR=/dados/uploads`; usuário `seinfra` (uid 1000) dono de `/dados`.

- [ ] **Step 1: Write the failing test** `deploy/testes/imagens.sh backend` (bash, `set -euo pipefail`, falha com mensagem). Constrói `docker build -f backend/Dockerfile -t seinfra-backend .` e confere:
  - `docker run --rm seinfra-backend seinfra-admin --help` sai 0;
  - `tesseract --list-langs` contém `por`;
  - existem `/app/harness/harness.yaml` e `/app/corpus/manifesto.yaml`;
  - não existem `/app/corpus/_originais/*.pdf`, `/app/.env`, `/app/backend/.env`, `/app/backend/.venv/bin/pytest`;
  - `id -u` dentro do contêiner ≠ 0.
- [ ] **Step 2: Run** `bash deploy/testes/imagens.sh backend`. Expected: FAIL (Dockerfile não existe).
- [ ] **Step 3: Implement** `backend/Dockerfile` (multi-stage: `uv sync --frozen --no-dev` num estágio com `ghcr.io/astral-sh/uv` ou `pip install uv`; final `python:3.12-slim` + `apt-get install tesseract-ocr tesseract-ocr-por`) e `.dockerignore` (`.git`, `**/node_modules`, `**/.venv`, `**/.next`, `corpus/_originais`, `dados`, `**/.env`, `.superpowers`, `frontend/test-results`, `**/__pycache__`).
- [ ] **Step 4: Run** `bash deploy/testes/imagens.sh backend`. Expected: `backend: ok`.
- [ ] **Step 5: Commit** `feat(deploy): imagem do backend`

---

### Task 2: Imagem do frontend

**Files:**
- Modify: `frontend/next.config.ts` (`output: "standalone"`)
- Create: `frontend/Dockerfile`
- Modify: `deploy/testes/imagens.sh` (alvo `frontend`)

**Interfaces:**
- Produces: imagem `seinfra-frontend` servindo na porta 3000 (`node server.js`), usuário não-root, `SEINFRA_API=http://backend:8000` no build (rewrites) e no runtime.

- [ ] **Step 1: Write the failing test** `imagens.sh frontend`: constrói `docker build -f frontend/Dockerfile -t seinfra-frontend frontend`; sobe o contêiner, espera `/login` responder 200 por até 30 s (`curl` de dentro de um contêiner na mesma rede, ou `-p 127.0.0.1:3999:3000` só no teste); `id -u` ≠ 0; a imagem não contém `node_modules/vitest`.
- [ ] **Step 2: Run** `bash deploy/testes/imagens.sh frontend`. Expected: FAIL.
- [ ] **Step 3: Implement** `output: "standalone"` e o Dockerfile multi-stage (`npm ci` → `npm run build` → copia `.next/standalone`, `.next/static`, `public` se existir).
- [ ] **Step 4: Run** `bash deploy/testes/imagens.sh frontend`, `cd frontend && npx vitest run && npx tsc --noEmit`. Expected: `frontend: ok`; 119 testes; tsc limpo.
- [ ] **Step 5: Commit** `feat(deploy): imagem do frontend (Next.js standalone)`

---

### Task 3: Compose de produção, Caddy, backup e teste da pilha

**Files:**
- Create: `deploy/compose.yml`, `deploy/Caddyfile`, `deploy/env.exemplo`, `deploy/backup.sh`
- Modify: `.gitignore` (`deploy/.env`)
- Create: `deploy/testes/pilha.sh`

**Interfaces:**
- Consumes: imagens das Tasks 1 e 2 (o compose constrói com `build:`).
- Produces:
  - `deploy/compose.yml` lendo `deploy/.env` (`env_file` no backend; `POSTGRES_PASSWORD` e `SEINFRA_DOMINIO` por interpolação); backend com `SEINFRA_DATABASE_URL=postgresql://postgres:${POSTGRES_PASSWORD}@db:5432/seinfra`, `SEINFRA_COOKIE_SEGURO=true`; `restart: unless-stopped`; healthchecks (`db`: `pg_isready`; `backend`: `/api/saude`); `depends_on` com `condition: service_healthy`.
  - `backup`: imagem do `db`, laço que roda `backup.sh` a cada 24 h; `backup.sh` grava `seinfra-AAAAMMDD-HHMM.sql.gz` em `/backups` e apaga os com mais de 7 dias.
  - `env.exemplo`: todas as variáveis, sem valores secretos.

- [ ] **Step 1: Write the failing test** `deploy/testes/pilha.sh` (usa um `.env` de teste temporário com `SEINFRA_DOMINIO=localhost`, `GEMINI_API_KEY=teste`, senha aleatória; projeto `-p seinfra-teste`; `trap` derruba tudo com `-v` no fim). Confere:
  1. `up -d --build --wait` sobe;
  2. `curl -ks https://localhost/api/saude` → `{"ok":true}`;
  3. nenhuma porta publicada por `db`, `backend`, `frontend` (`docker compose port` falha);
  4. cria usuário com `run --rm -T backend seinfra-admin criar-usuario` (senha pela entrada padrão), faz login por `https://localhost/api/login` e `/api/me` → 200;
  5. `https://localhost/login` → 200 HTML;
  6. cria conversa e manda uma pergunta: resposta `content-type: text/event-stream` e contém `event: fim` (o Gemini falha com a chave de teste → `erro` + `fim`, o que prova o caminho do SSE);
  7. `exec backup /backup.sh` cria um `.sql.gz` não vazio em `/backups`;
  8. `down` (sem `-v`) + `up --wait`: login do mesmo usuário ainda funciona.
- [ ] **Step 2: Run** `bash deploy/testes/pilha.sh`. Expected: FAIL (compose não existe).
- [ ] **Step 3: Implement** os arquivos. Caddyfile: bloco `{$SEINFRA_DOMINIO}` com `encode zstd gzip` (exceto em `/api/*`), `header` (`Strict-Transport-Security`, `X-Content-Type-Options nosniff`, `Referrer-Policy same-origin`, `-Server`), `handle /api/*` → `reverse_proxy backend:8000 { flush_interval -1 }`, `handle` → `reverse_proxy frontend:3000`. Limite do corpo em `/api/*` = 210 MB (upload de 200 MB).
- [ ] **Step 4: Run** `bash deploy/testes/pilha.sh`. Expected: `pilha: ok` com os 8 itens.
- [ ] **Step 5: Commit** `feat(deploy): compose de produção com Caddy, backup e teste da pilha`

---

### Task 4: Scripts de criação da VM, instalação, atualização e roteiro

**Files:**
- Create: `deploy/provisionar-gce.sh` (roda no Cloud Shell), `deploy/instalar.sh` e `deploy/atualizar.sh` (rodam na VM), `deploy/lib.sh` (funções compartilhadas), `deploy/LEIAME.md`
- Create: `deploy/testes/scripts.sh`

**Interfaces:**
- Consumes: `deploy/compose.yml`, `deploy/env.exemplo` (Task 3).
- Produces (`deploy/lib.sh`):
  - `dominio_sslip <ip>` → `34-95-1-2.sslip.io`;
  - `escrever_env <arquivo> <dominio> <gemini> [anthropic]` → cria o arquivo com modo 600 a partir do `env.exemplo`, `POSTGRES_PASSWORD` aleatória de 32 caracteres (`openssl rand -hex 16`), recusa Gemini vazia (sai ≠ 0 com mensagem), não sobrescreve um `.env` existente;
  - `ler_segredo <pergunta>` → lê com `read -rs` (sem eco).
- `provisionar-gce.sh`: variáveis `PROJETO`, `ZONA` (padrão `southamerica-east1-a`), `TIPO` (`e2-small`), `NOME` (`seinfra-ia`); cria IP estático, regra de firewall 80/443 com tag, VM Ubuntu 24.04 LTS com disco 30 GB; com `DRY_RUN=1` só imprime os comandos.
- `instalar.sh`: na ordem — swap de 2 GB (se não houver) → Docker (repositório oficial) → clone/pull do repo em `/opt/seinfra-ia` → `escrever_env` (pergunta domínio; vazio = sslip do IP público) → `docker compose up -d --build --wait` → `seinfra-corpus indexar` → `seinfra-admin criar-usuario` → cron diário 03:17 de `seinfra-corpus indexar` com log em `/var/log/seinfra-indexar.log`. Idempotente.
- `atualizar.sh`: `git pull --ff-only` → `up -d --build --wait` → mostra `ps`.
- `LEIAME.md`: o roteiro passo a passo (criar projeto e ativar faturamento no Google Cloud, Cloud Shell, provisionar, entrar por SSH, instalar, domínio próprio depois, atualizar, baixar backup com `gcloud compute scp`, custo estimado, ligar o Claude depois da verificação pendente do Plano 5).

- [ ] **Step 1: Write the failing test** `deploy/testes/scripts.sh`:
  - `shellcheck` sem avisos em todos os `deploy/*.sh` e `deploy/testes/*.sh`;
  - `dominio_sslip 34.95.1.2` = `34-95-1-2.sslip.io`;
  - `escrever_env` em pasta temporária: modo `600`; contém `GEMINI_API_KEY=g-teste`, `SEINFRA_DOMINIO=x.sslip.io`, `POSTGRES_PASSWORD=` com 32 caracteres hex; sem Anthropic → sem `ANTHROPIC_API_KEY=` ativo; segunda chamada não altera o arquivo; Gemini vazia → sai ≠ 0 e não cria arquivo;
  - `DRY_RUN=1 PROJETO=p deploy/provisionar-gce.sh` imprime `e2-small`, `southamerica-east1-a`, `ubuntu-2404-lts`, `--tags=seinfra-web`, `tcp:80,tcp:443` e não chama `gcloud` de verdade;
  - em `instalar.sh`, a linha do swap vem antes da linha `up -d --build` (Review Focus 3); nenhum `echo`/`printf` de variável com chave.
- [ ] **Step 2: Run** `bash deploy/testes/scripts.sh`. Expected: FAIL.
- [ ] **Step 3: Implement** os scripts e o roteiro.
- [ ] **Step 4: Run** `bash deploy/testes/scripts.sh` e de novo `bash deploy/testes/pilha.sh` (nada quebrou). Expected: `scripts: ok`, `pilha: ok`.
- [ ] **Step 5: Commit** `feat(deploy): scripts de criação da VM, instalação, atualização e roteiro`
