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
dc exec -T backup sh -c 'f=$(ls -t /backups/seinfra-*.sql.gz | head -1); test -s "$f" && gzip -t "$f"' || falha "backup vazio ou corrompido"
# 8. reinício preserva os dados
dc down >/dev/null 2>&1
dc up -d --wait >/dev/null 2>&1 || falha "não subiu de novo"
rm -f "$tmp/cj"
[ "$(entrar)" = "200" ] || falha "login depois do reinício"
echo "pilha: ok"
