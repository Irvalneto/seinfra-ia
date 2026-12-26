#!/usr/bin/env bash
# Atualiza para a versão mais nova do repositório, sem apagar dados. Rode com sudo, dentro da VM.
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "Rode com sudo." >&2; exit 1; }
DEPLOY=$(cd "$(dirname "$0")" && pwd)
git -C "$DEPLOY/.." pull --ff-only
cd "$DEPLOY"
docker compose up -d --build --wait
docker image prune -f >/dev/null
docker compose ps
