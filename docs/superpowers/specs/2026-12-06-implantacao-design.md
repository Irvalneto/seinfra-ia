# Implantação numa VM com Docker Compose — Design curto (Plano 6)

Data: 2026-12-06 · Spec-mãe: `2026-11-28-ia-controle-interno-seinfra-design.md` §7 "Hospedagem"

O usuário pediu "uma escolha razoável" em vez de responder às perguntas; todas as
decisões abaixo são **chamadas do construtor**, que o usuário pode corrigir.

## Intenção
Pôr a IA do Controle Interno no ar para um usuário, barato e com HTTPS, numa VM
pequena com Docker Compose, com um roteiro que o próprio usuário consiga seguir
sem conhecer Docker.

## Objetivos
- Uma pasta `deploy/` com tudo: compose de produção, Caddyfile, modelo de `.env`,
  scripts de criação da VM (Google Cloud) e de instalação, e um roteiro em português.
- Imagens do backend e do frontend construídas na própria VM (sem registro de imagens).
- HTTPS automático: com domínio próprio, ou sem domínio pelo nome `<ip>.sslip.io`.
- Segredos só no `.env` da VM (permissão 600), digitados sem eco; nunca no git.
- Acervo indexado na instalação a partir do cache de embeddings que está no git;
  os trechos que faltam (cota grátis do Gemini) são completados por uma rodada diária.
- Cópia de segurança diária do banco, com 7 dias guardados na VM.
- Tudo testado aqui antes: imagens construídas, pilha no ar localmente, login e
  rotas pela frente do Caddy, SSE sem buffer.

## Não-objetivos
- Criar a VM daqui (a sessão não tem credenciais do Google Cloud): o script roda
  no Cloud Shell do usuário.
- Alta disponibilidade, vários usuários simultâneos pesados, CI/CD, registro de imagens.
- Telas de administração (plano posterior).

## Anti-objetivos
- Chave de API em imagem, git, log ou linha de comando visível.
- Banco ou backend expostos à internet (só o Caddy abre 80/443).
- Atualização que apaga dados (volumes nomeados; o script de atualização só
  reconstrói imagens).

## Abordagens
- **A. Compose construído na VM + scripts e roteiro (escolhida):** simples, sem
  serviços extras; o build do Next.js precisa de memória (resolvido com 2 GB de swap).
- B. Imagens no GitHub Container Registry via Actions: VM mais leve, mas exige CI,
  permissões de pacote e imagens públicas de um repo público — complexidade sem ganho
  para um usuário.
- C. Plataforma gerenciada (Cloud Run + Cloud SQL): sem servidor para cuidar, mas
  Cloud SQL sozinho custa mais que a VM e o processador de documentos em segundo
  plano não combina com instâncias que dormem.

## Decisões (chamadas do construtor)
- **VM:** Google Compute Engine `e2-small` (2 vCPU compartilhadas, 2 GB) + 2 GB de swap,
  região `southamerica-east1` (São Paulo, mais perto de Belém), Ubuntu 24.04 LTS,
  disco de 30 GB, IP estático. Custo da ordem de US$ 15/mês. Trocar para `e2-medium`
  é só um parâmetro.
- **Serviços:** `db` (pgvector/pgvector:pg16), `backend` (Python 3.12 slim + Tesseract
  português; um único processo uvicorn, porque o processador de documentos roda dentro
  dele), `frontend` (Next.js em modo standalone), `caddy` (Caddy 2), `backup` (pg_dump diário).
- **Rotas no Caddy:** `/api/*` vai direto ao backend com `flush_interval -1` (SSE sem
  buffer); o resto vai ao frontend. Cabeçalhos de segurança básicos.
- **Provedores:** padrão Gemini; `ANTHROPIC_API_KEY` e `SEINFRA_PROVEDOR=claude`
  opcionais no `.env`, recomendados só depois da verificação ao vivo pendente do Plano 5.
- **Instalação:** `instalar.sh` na VM instala Docker, cria o swap, clona o repositório,
  pede as chaves sem eco, sobe a pilha, indexa o acervo, cria o usuário e agenda a
  rodada diária de indexação. Atualizar = `atualizar.sh` (git pull + rebuild).
- **Backups:** `pg_dump` diário em volume, 7 dias; o roteiro mostra como baixar uma cópia.

## Deixado ao construtor
Estrutura interna dos Dockerfiles, nomes dos scripts, forma dos testes.
