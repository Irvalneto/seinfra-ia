#!/usr/bin/env bash
# Instala o OmniRoute na VM do site, ligado à rede do app. Rode com sudo, dentro da VM, com o site já no ar:
#   sudo /opt/seinfra-ia/deploy/omniroute/instalar.sh             # painel só pela VM (túnel SSH)
#   sudo /opt/seinfra-ia/deploy/omniroute/instalar.sh --publico   # também em https://omniroute.<domínio do site>
#   sudo /opt/seinfra-ia/deploy/omniroute/instalar.sh --fechar    # tira o endereço público
# Pode rodar de novo: a configuração e os dados são mantidos.
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "Rode com sudo." >&2; exit 1; }
AQUI=$(cd "$(dirname "$0")" && pwd)
DEPLOY=$(dirname "$AQUI")
# shellcheck source=lib.sh
. "$DEPLOY/lib.sh"

modo=${1:-}
case "$modo" in
  ""|--publico|--fechar) ;;
  *) echo "Uso: $0 [--publico|--fechar]" >&2; exit 1 ;;
esac
SITE="$DEPLOY/caddy-sites/omniroute.caddy"
recarregar_caddy() {
  # sobe o Caddy de novo se a configuração dele mudou (pasta caddy-sites) e relê os sites
  (cd "$DEPLOY" && docker compose up -d --wait caddy >/dev/null && docker compose exec -T caddy caddy reload --config /etc/caddy/Caddyfile)
}

if [ "$modo" = --fechar ]; then
  rm -f "$SITE"
  recarregar_caddy
  echo "Endereço público do OmniRoute fechado. O OmniRoute continua no ar para o site."
  exit 0
fi

if [ "$(memoria_total_kb /proc/meminfo)" -lt 3500000 ] && [ "${OMNIROUTE_IGNORAR_MEMORIA:-}" != 1 ]; then
  echo "Esta máquina tem menos de 4 GB de memória: o OmniRoute não cabe ao lado do site." >&2
  echo "Passe a VM para e2-medium (veja deploy/LEIAME.md, \"OmniRoute\") e rode de novo." >&2
  exit 1
fi
docker network inspect "${SEINFRA_REDE:-seinfra_default}" >/dev/null 2>&1 \
  || { echo "O site não está no ar. Rode antes: sudo $DEPLOY/instalar.sh" >&2; exit 1; }

cd "$AQUI"
echo "1/3 Configuração"
if [ ! -e .env ]; then
  (umask 077; cp env.exemplo .env)
  chmod 600 .env
  echo "Configuração gravada em $AQUI/.env (só o root lê)."
fi

echo "2/3 Subindo o OmniRoute (a primeira vez baixa uns 600 MB e leva alguns minutos)"
docker compose up -d --wait

echo "3/3 Endereço"
dominio=$(grep '^SEINFRA_DOMINIO=' "$DEPLOY/.env" | cut -d= -f2)
if [ "$modo" = --publico ]; then
  escrever_site_omniroute "$SITE"
  recarregar_caddy
  echo "Painel e API: https://omniroute.$dominio (o certificado sai no primeiro acesso)"
else
  echo "Painel só pela VM. No Cloud Shell, abra o túnel e use Visualização na Web, porta 8080:"
  echo "  gcloud compute ssh seinfra-ia --zone=southamerica-east1-a -- -N -L 8080:127.0.0.1:20128"
fi
echo
echo "No primeiro acesso, crie a senha do painel. O código de uso único que ele pede aparece com:"
echo "  sudo docker compose -f $AQUI/compose.yml logs omniroute | grep BOOTSTRAP"
echo "Depois siga deploy/LEIAME.md, seção OmniRoute: provedores, combos, modelos e a chave do SEINFRA."
