#!/usr/bin/env bash
# Sobe o OmniRoute localmente (projeto omniroute-teste, porta 20228) numa rede no lugar da do site e confere
# o essencial: saúde, acesso pelo nome omniroute na rede do site, chave obrigatória, porta só local,
# cópia de segurança e o endereço público pelo Caddy (sites extras). Não cadastra provedor nem chama modelo.
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
rede=seinfra-teste-omniroute
cp omniroute/env.exemplo "$tmp/.env"
export OMNIROUTE_ENV_FILE="$tmp/.env" SEINFRA_REDE=$rede OMNIROUTE_PORTA_LOCAL=20228
dc() { docker compose -p omniroute-teste -f omniroute/compose.yml "$@"; }
limpar() {
  docker rm -f omniroute-teste-caddy >/dev/null 2>&1 || true
  dc down -v --remove-orphans >/dev/null 2>&1 || true
  docker network rm "$rede" >/dev/null 2>&1 || true
  rm -rf "$tmp"
}
trap limpar EXIT
falha() { echo "FALHOU: $*" >&2; dc logs --tail 40 >&2 || true; exit 1; }
# shellcheck disable=SC2016  # expandido dentro do contêiner
na_rede() { docker run --rm --network "$rede" --entrypoint sh caddy:2 -c "$1"; }

# 1. sem a rede do site, não sobe (o instalar.sh manda subir o site antes)
if dc up -d >/dev/null 2>&1; then falha "subiu sem a rede do site"; fi
dc down -v --remove-orphans >/dev/null 2>&1 || true
docker network create "$rede" >/dev/null

# 2. sobe e fica saudável
dc up -d --wait >/dev/null 2>&1 || falha "o OmniRoute não subiu"
# /healthz responde "ok" (ou {"status":"ok"}, conforme a versão)
saudavel() { grep -Eq '^ok$|"status": *"ok"'; }
curl --noproxy "*" -fsS http://127.0.0.1:20228/healthz | saudavel || falha "/healthz pela porta local"
# 3. só publica porta em 127.0.0.1, e o Redis não publica nada
portas=$(docker ps --filter label=com.docker.compose.project=omniroute-teste --format '{{.Ports}}' | tr ',' '\n' | grep -- '->' || true)
[ -n "$portas" ] || falha "nenhuma porta publicada"
! grep -v '^ *127\.0\.0\.1:' <<<"$portas" | grep -q . || falha "porta publicada fora de 127.0.0.1: $portas"
# 4. o site chega pelo nome omniroute, na rede dele
na_rede 'wget -qO- http://omniroute:20128/healthz' | saudavel || falha "omniroute:20128 pela rede do site"
# 5. /v1 exige chave
codigo=$(curl --noproxy "*" -s -o /dev/null -w '%{http_code}' http://127.0.0.1:20228/v1/models)
[ "$codigo" = 401 ] || falha "/v1/models sem chave devolveu $codigo (esperado 401)"
# 6. cópia de segurança
dc exec -T backup /backup.sh >/dev/null || falha "backup.sh"
# shellcheck disable=SC2016  # expandido dentro do contêiner
dc exec -T backup sh -c 'f=$(ls -t /backups/omniroute-*.tar.gz | head -1); tar -tzf "$f" >/dev/null && [ "$(tar -tzf "$f" | wc -l)" -gt 1 ]' \
  || falha "cópia vazia ou corrompida"
# 7. Caddy do site: sem sites extras só o site; com o do OmniRoute, omniroute.<domínio> chega ao painel
mkdir -p "$tmp/sites"
caddy_ok() {
  docker run --rm -e SEINFRA_DOMINIO=localhost -v "$PWD/Caddyfile:/etc/caddy/Caddyfile:ro" -v "$tmp/sites:/etc/caddy/sites:ro" \
    caddy:2 caddy validate --config /etc/caddy/Caddyfile >/dev/null 2>&1
}
caddy_ok || falha "Caddyfile sem sites extras"
# shellcheck source=lib.sh
. ./lib.sh
escrever_site_omniroute "$tmp/sites/omniroute.caddy"
caddy_ok || falha "Caddyfile com o site do OmniRoute"
docker run -d --name omniroute-teste-caddy --network "$rede" --add-host omniroute.localhost:127.0.0.1 -e SEINFRA_DOMINIO=localhost \
  -v "$PWD/Caddyfile:/etc/caddy/Caddyfile:ro" -v "$tmp/sites:/etc/caddy/sites:ro" caddy:2 >/dev/null
for _ in $(seq 20); do
  # shellcheck disable=SC2016  # expandido dentro do contêiner
  if docker exec omniroute-teste-caddy sh -c 'wget -qO- --no-check-certificate https://omniroute.localhost/healthz' 2>/dev/null \
    | saudavel; then publico=1; break; fi
  sleep 1
done
[ "${publico:-}" = 1 ] || { docker logs --tail 20 omniroute-teste-caddy >&2; falha "omniroute.<domínio> pelo Caddy"; }
echo "omniroute: ok"
