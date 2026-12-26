#!/usr/bin/env bash
# Só para testes atrás de um proxy que reescreve TLS (ex.: sessão na nuvem do Claude Code):
# recria localmente as imagens base com a CA do proxy, sob os mesmos nomes. Na VM isto não roda.
# Uso: SEINFRA_TESTE_CA=/caminho/ca.crt deploy/testes/bases-com-ca.sh
set -euo pipefail
ca="${SEINFRA_TESTE_CA:-}"
[ -n "$ca" ] || exit 0
[ -f "$ca" ] || { echo "SEINFRA_TESTE_CA não encontrado: $ca" >&2; exit 1; }
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
cp "$ca" "$tmp/ca-proxy.crt"
for base in ubuntu:24.04 node:22-slim pgvector/pgvector:pg16 caddy:2; do
  if docker image inspect "$base" --format '{{index .Config.Labels "seinfra.ca"}}' 2>/dev/null | grep -q sim2; then continue; fi
  docker image inspect "$base" >/dev/null 2>&1 || docker pull -q "$base" >/dev/null
  cat > "$tmp/Dockerfile" <<DOCKER
FROM $base
USER root
COPY ca-proxy.crt /usr/local/share/ca-certificates/ca-proxy.crt
RUN if command -v update-ca-certificates >/dev/null; then update-ca-certificates >/dev/null 2>&1 || true; fi; \
    mkdir -p /etc/ssl/certs && cat /usr/local/share/ca-certificates/ca-proxy.crt >> /etc/ssl/certs/ca-certificates.crt; \
    for f in /etc/apt/sources.list.d/debian.sources /etc/apt/sources.list; do \
      [ -f "\$f" ] && sed -i 's|http://deb.debian.org|https://deb.debian.org|g' "\$f"; done; true
ENV SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt REQUESTS_CA_BUNDLE=/etc/ssl/certs/ca-certificates.crt \
    PIP_CERT=/etc/ssl/certs/ca-certificates.crt NODE_EXTRA_CA_CERTS=/usr/local/share/ca-certificates/ca-proxy.crt \
    UV_NATIVE_TLS=1
LABEL seinfra.ca=sim2
DOCKER
  docker build -q -t "$base" "$tmp" >/dev/null
  echo "base com CA: $base"
done
