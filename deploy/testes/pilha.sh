#!/usr/bin/env bash
# Sobe a pilha de produção localmente (projeto seinfra-teste, portas 8080/8443) e confere o essencial.
# Atrás de um proxy que reescreve TLS, rode antes deploy/testes/bases-com-ca.sh.
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
senha_db=$(openssl rand -hex 16)
cat > "$tmp/.env" <<ENV
SEINFRA_DOMINIO=localhost
POSTGRES_PASSWORD=$senha_db
GEMINI_API_KEY=teste-sem-valor
SEINFRA_PORTA_HTTP=8080
SEINFRA_PORTA_HTTPS=8443
ENV
export SEINFRA_ENV_FILE="$tmp/.env"
dc() { docker compose -p seinfra-teste -f compose.yml --env-file "$tmp/.env" "$@"; }
limpar() { dc down -v --remove-orphans >/dev/null 2>&1 || true; rm -rf "$tmp"; }
trap limpar EXIT
falha() { echo "FALHOU: $*" >&2; dc logs --tail 40 >&2 || true; exit 1; }
URL=https://localhost:8443
c() { curl -ks -b "$tmp/cj" -c "$tmp/cj" "$@"; }

# 1. sobe
dc up -d --build --wait >/dev/null 2>&1 || falha "a pilha não subiu"
# 2. saúde pela frente do Caddy
[ "$(c "$URL/api/saude")" = '{"ok":true}' ] || falha "/api/saude"
# 3. só o Caddy publica portas
for s in db backend frontend backup; do
  [ -z "$(docker ps --filter "label=com.docker.compose.project=seinfra-teste" --filter "label=com.docker.compose.service=$s" --format '{{.Ports}}' | grep -- '->' || true)" ] \
    || falha "o serviço $s publica porta"
done
# 4. usuário, login e /api/me
printf 'senha-de-teste-1\nsenha-de-teste-1\n' | dc run --rm -T backend seinfra-admin criar-usuario --email t@seinfra.br --nome Teste >/dev/null 2>&1 \
  || falha "criar-usuario"
entrar() { c -o /dev/null -w '%{http_code}' -H 'Content-Type: application/json' -d '{"email":"t@seinfra.br","senha":"senha-de-teste-1"}' "$URL/api/login"; }
[ "$(entrar)" = "200" ] || falha "login"
[ "$(c -o /dev/null -w '%{http_code}' "$URL/api/me")" = "200" ] || falha "/api/me"
# 5. frontend pela frente do Caddy
[ "$(c -o /dev/null -w '%{http_code}' "$URL/login")" = "200" ] || falha "/login"
# 6. SSE: o Gemini falha com a chave de teste, e o fluxo ainda chega como text/event-stream com o evento fim
cid=$(c -H 'Content-Type: application/json' -d '{}' "$URL/api/conversas" | python3 -c 'import json,sys;print(json.load(sys.stdin)["id"])')
c -D "$tmp/cab" -o "$tmp/sse" -H 'Content-Type: application/json' -d '{"texto":"o que diz o art. 125?"}' "$URL/api/conversas/$cid/mensagens" --max-time 120
grep -qi '^content-type: text/event-stream' "$tmp/cab" || falha "SSE sem text/event-stream"
grep -q '^event: fim' "$tmp/sse" || falha "SSE sem evento fim"
# 7. backup
dc exec -T backup /backup.sh >/dev/null || falha "backup.sh"
# shellcheck disable=SC2016  # expandido dentro do contêiner
dc exec -T backup sh -c 'f=$(ls -t /backups/seinfra-*.sql.gz | head -1); gzip -t "$f" && zcat "$f" | tail -8 | grep -q "dump complete"' \
  || falha "backup incompleto ou corrompido"
# 7b. dump que falha (senha errada) não vira cópia "válida" nem conta como sucesso
antes=$(dc exec -T backup sh -c 'ls /backups | wc -l')
! dc exec -T -e PGPASSWORD=errada backup /backup.sh >/dev/null 2>&1 || falha "backup com dump falho saiu com sucesso"
[ "$(dc exec -T backup sh -c 'ls /backups | wc -l')" = "$antes" ] || falha "backup com dump falho deixou arquivo"
# 7c. indexação: o cache de embeddings é gravável e sobrevive entre contêineres (rodada diária)
dc run --rm -T -e SEINFRA_FAKE_EMBEDDER=1 backend seinfra-corpus indexar --ids lcp-131-2009 >"$tmp/idx" 2>&1 \
  || { cat "$tmp/idx" >&2; falha "indexar"; }
[ -n "$(dc run --rm -T backend sh -c 'ls /app/corpus/_embeddings/fake 2>/dev/null | head -1')" ] \
  || falha "cache de embeddings perdido entre contêineres"
[ -n "$(dc run --rm -T backend sh -c 'ls /app/corpus/_embeddings/gemini-embedding-001 | head -1')" ] \
  || falha "volume de embeddings sem o cache do repositório"
# 8. reinício preserva os dados
dc down >/dev/null 2>&1
dc up -d --wait >/dev/null 2>&1 || falha "não subiu de novo"
rm -f "$tmp/cj"
[ "$(entrar)" = "200" ] || falha "login depois do reinício"
# 9. restauração, com os comandos do LEIAME: um usuário criado depois da cópia some
# shellcheck disable=SC2016  # expandido dentro do contêiner
dc exec -T backup sh -c 'cat "$(ls -t /backups/seinfra-*.sql.gz | head -1)"' >"$tmp/copia.sql.gz"
printf 'senha-de-teste-2\nsenha-de-teste-2\n' | dc run --rm -T backend seinfra-admin criar-usuario --email u2@seinfra.br --nome U2 >/dev/null 2>&1
usuarios() { dc exec -T db psql -U postgres -d seinfra -tAc 'select count(*) from usuarios'; }
[ "$(usuarios)" = "2" ] || falha "segundo usuário"
dc stop backend frontend backup >/dev/null 2>&1
dc exec -T db psql -q -U postgres -c 'DROP DATABASE seinfra' -c 'CREATE DATABASE seinfra' >/dev/null || falha "recriar banco"
gunzip -c "$tmp/copia.sql.gz" | dc exec -T db psql -q -v ON_ERROR_STOP=1 -U postgres -d seinfra >/dev/null || falha "restaurar"
dc up -d --wait >/dev/null 2>&1 || falha "não subiu depois de restaurar"
[ "$(usuarios)" = "1" ] || falha "restauração não voltou ao estado da cópia"
rm -f "$tmp/cj"
[ "$(entrar)" = "200" ] || falha "login depois de restaurar"
echo "pilha: ok"
