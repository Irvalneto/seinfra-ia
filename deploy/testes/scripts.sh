#!/usr/bin/env bash
# Testes dos scripts de implantação (sem Docker e sem Google Cloud).
set -euo pipefail
cd "$(dirname "$0")/.."
falha() { echo "FALHOU: $*" >&2; exit 1; }
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT

shellcheck -x ./*.sh omniroute/*.sh testes/*.sh || falha "shellcheck"

# shellcheck source=lib.sh
. ./lib.sh
[ "$(dominio_sslip 34.95.1.2)" = "34-95-1-2.sslip.io" ] || falha "dominio_sslip"

saida_env=$(escrever_env "$tmp/.env" x.sslip.io g-teste 2>&1) || falha "escrever_env"
! grep -q g-teste <<<"$saida_env" || falha "escrever_env mostrou a chave"
[ "$(stat -c %a "$tmp/.env")" = "600" ] || falha "modo do .env"
grep -qx 'GEMINI_API_KEY=g-teste' "$tmp/.env" || falha "chave do Gemini"
grep -qx 'SEINFRA_DOMINIO=x.sslip.io' "$tmp/.env" || falha "domínio"
grep -Eqx 'POSTGRES_PASSWORD=[0-9a-f]{32}' "$tmp/.env" || falha "senha do banco"
! grep -q '^ANTHROPIC_API_KEY=' "$tmp/.env" || falha "chave da Anthropic sem pedido"
antes=$(sha256sum "$tmp/.env")
escrever_env "$tmp/.env" y.sslip.io outra >/dev/null || true
[ "$(sha256sum "$tmp/.env")" = "$antes" ] || falha "escrever_env sobrescreveu um .env existente"
escrever_env "$tmp/b.env" x.sslip.io g a-teste >/dev/null
grep -qx 'ANTHROPIC_API_KEY=a-teste' "$tmp/b.env" || falha "chave da Anthropic"
if escrever_env "$tmp/c.env" x.sslip.io "" >/dev/null 2>&1; then falha "aceitou Gemini vazia"; fi
[ ! -e "$tmp/c.env" ] || falha "criou .env com Gemini vazia"

saida=$(DRY_RUN=1 PROJETO=p ./provisionar-gce.sh 2>&1) || falha "provisionar-gce.sh em DRY_RUN"
for trecho in e2-small southamerica-east1-a ubuntu-2404-lts --tags=seinfra-web tcp:80,tcp:443 --boot-disk-size=30GB; do
  grep -q -- "$trecho" <<<"$saida" || falha "provisionar sem $trecho"
done
grep -q '^+ gcloud' <<<"$saida" || falha "DRY_RUN não mostrou os comandos"

linha_swap=$(grep -n 'criar_swap' instalar.sh | grep -v '()' | head -1 | cut -d: -f1)
linha_up=$(grep -n 'up -d --build' instalar.sh | head -1 | cut -d: -f1)
if [ -z "$linha_swap" ] || [ -z "$linha_up" ] || [ "$linha_swap" -ge "$linha_up" ]; then falha "swap depois do build"; fi
! grep -Eq '(echo|printf).*\$\{?(gemini|anthropic)' instalar.sh || falha "instalar.sh mostra chave"
grep -q 'read -rs' lib.sh || falha "leitura de segredo com eco"
# OmniRoute: site público pelo Caddy, memória mínima e opções do instalador
escrever_site_omniroute "$tmp/omniroute.caddy"
# shellcheck disable=SC2016  # placeholder do Caddy, literal
grep -qF 'omniroute.{$SEINFRA_DOMINIO} {' "$tmp/omniroute.caddy" || falha "site do OmniRoute sem o domínio"
grep -qF 'reverse_proxy omniroute:20128' "$tmp/omniroute.caddy" || falha "site do OmniRoute sem o proxy"
printf 'MemTotal:        4010284 kB\nMemFree: 1 kB\n' >"$tmp/meminfo"
[ "$(memoria_total_kb "$tmp/meminfo")" = "4010284" ] || falha "memoria_total_kb"
if ./omniroute/instalar.sh --outra >/dev/null 2>&1; then falha "instalar.sh do OmniRoute aceitou opção desconhecida"; fi
grep -qx 'REQUIRE_API_KEY=true' omniroute/env.exemplo || falha "OmniRoute sem exigir chave"
grep -q '"127.0.0.1:' omniroute/compose.yml || falha "OmniRoute publica porta fora da VM"
grep -q 'caddy-sites:/etc/caddy/sites:ro' compose.yml || falha "Caddy sem a pasta de sites extras"
grep -qx 'import /etc/caddy/sites/\*.caddy' Caddyfile || falha "Caddyfile sem importar os sites extras"
echo "scripts: ok"
