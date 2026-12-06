#!/usr/bin/env bash
# Constrói e confere as imagens de produção. Uso: deploy/testes/imagens.sh backend|frontend
set -euo pipefail
cd "$(dirname "$0")/../.."

falha() { echo "FALHOU: $*" >&2; exit 1; }

testar_backend() {
  docker build -q -f backend/Dockerfile -t seinfra-backend . >/dev/null
  run() { docker run --rm --entrypoint sh seinfra-backend -c "$1"; }
  docker run --rm seinfra-backend seinfra-admin --help >/dev/null || falha "seinfra-admin não roda"
  run "tesseract --list-langs 2>&1" | grep -qx por || falha "tesseract sem português"
  run "test -f /app/harness/harness.yaml" || falha "harness ausente"
  run "test -f /app/corpus/manifesto.yaml" || falha "corpus ausente"
  run "! ls /app/corpus/_originais/*.pdf 2>/dev/null | grep -q ." || falha "PDFs originais dentro da imagem"
  run "test ! -e /app/.env && test ! -e /app/backend/.env" || falha ".env dentro da imagem"
  run "test ! -e /app/backend/.venv/bin/pytest" || falha "dependências de desenvolvimento na imagem"
  [ "$(run 'id -u')" != "0" ] || falha "backend roda como root"
  echo "backend: ok"
}

testar_frontend() {
  docker build -q -f frontend/Dockerfile -t seinfra-frontend frontend >/dev/null
  [ "$(docker run --rm --entrypoint sh seinfra-frontend -c 'id -u')" != "0" ] || falha "frontend roda como root"
  docker run --rm --entrypoint sh seinfra-frontend -c "test ! -e node_modules/vitest" || falha "vitest dentro da imagem"
  local id
  id=$(docker run -d --rm -p 127.0.0.1:3999:3000 seinfra-frontend)
  trap 'docker stop "$id" >/dev/null 2>&1 || true' RETURN
  for _ in $(seq 30); do
    [ "$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:3999/login || true)" = "200" ] && { echo "frontend: ok"; return; }
    sleep 1
  done
  falha "/login não respondeu 200"
}

case "${1:-}" in
  backend) testar_backend ;;
  frontend) testar_frontend ;;
  *) echo "uso: $0 backend|frontend" >&2; exit 2 ;;
esac
