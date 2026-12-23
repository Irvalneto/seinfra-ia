#!/usr/bin/env bash
# Instala a IA do Controle Interno na VM (Ubuntu 24.04). Rode com sudo, dentro da VM:
#   sudo /opt/seinfra-ia/deploy/instalar.sh
# Pode rodar de novo: o que já existe é mantido.
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "Rode com sudo." >&2; exit 1; }
DEPLOY=$(cd "$(dirname "$0")" && pwd)
# shellcheck source=lib.sh
. "$DEPLOY/lib.sh"

echo "1/6 Memória extra (swap)"
criar_swap

echo "2/6 Docker"
instalar_docker

cd "$DEPLOY"
echo "3/6 Configuração"
if [ ! -e .env ]; then
  ip=$(curl -fsS -H 'Metadata-Flavor: Google' \
    http://metadata.google.internal/computeMetadata/v1/instance/network-interfaces/0/access-configs/0/external-ip || true)
  sugestao=""
  [ -n "$ip" ] && sugestao=$(dominio_sslip "$ip")
  read -rp "Domínio do site [${sugestao:-digite o domínio}]: " dominio </dev/tty
  dominio=${dominio:-$sugestao}
  [ -n "$dominio" ] || { echo "Informe um domínio." >&2; exit 1; }
  gemini=$(ler_segredo "Chave da API do Gemini")
  anthropic=$(ler_segredo "Chave da API da Anthropic (Enter para pular)")
  escrever_env .env "$dominio" "$gemini" "$anthropic"
  unset gemini anthropic
fi

echo "4/6 Construindo e subindo (a primeira vez leva alguns minutos)"
docker compose up -d --build --wait

echo "5/6 Indexando o acervo (usa o cache de embeddings do repositório; o que faltar sai na rodada diária)"
docker compose run --rm -T backend seinfra-corpus indexar || echo "Aviso: a indexação parou (cota do Gemini?); a rodada diária continua."
instalar_cron "$DEPLOY"

echo "6/6 Usuário de acesso"
if [ "$(docker compose exec -T db psql -U postgres -d seinfra -tAc 'select count(*) from usuarios')" = "0" ]; then
  read -rp "E-mail: " email </dev/tty
  read -rp "Nome: " nome </dev/tty
  docker compose run --rm backend seinfra-admin criar-usuario --email "$email" --nome "$nome"
fi

dominio=$(grep '^SEINFRA_DOMINIO=' .env | cut -d= -f2)
echo
echo "Pronto: https://$dominio"
