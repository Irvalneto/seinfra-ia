#!/usr/bin/env bash
# Funções compartilhadas pelos scripts de implantação.

# 34.95.1.2 -> 34-95-1-2.sslip.io (nome público que aponta para o IP, para o HTTPS sem domínio próprio)
dominio_sslip() {
  printf '%s.sslip.io\n' "${1//./-}"
}

# Lê um segredo do terminal sem mostrar o que é digitado; devolve pela saída padrão.
ler_segredo() {
  local valor
  read -rs -p "$1: " valor </dev/tty
  printf '\n' >&2
  printf '%s' "$valor"
}

# Cria o .env da VM a partir de env.exemplo, com modo 600. Não mostra as chaves e nunca sobrescreve.
# Uso: escrever_env <arquivo> <dominio> <chave-gemini> [chave-anthropic]
escrever_env() {
  local arquivo=$1 dominio=$2 gemini=$3 anthropic=${4:-}
  local modelo senha linha
  modelo="$(dirname "${BASH_SOURCE[0]}")/env.exemplo"
  if [ -e "$arquivo" ]; then
    echo "$arquivo já existe; mantido como está." >&2
    return 0
  fi
  if [ -z "${gemini//[[:space:]]/}" ]; then
    echo "A chave da API do Gemini é obrigatória." >&2
    return 1
  fi
  senha=$(openssl rand -hex 16)
  (
    umask 077
    while IFS= read -r linha || [ -n "$linha" ]; do
      case "$linha" in
        SEINFRA_DOMINIO=) printf 'SEINFRA_DOMINIO=%s\n' "$dominio" ;;
        POSTGRES_PASSWORD=) printf 'POSTGRES_PASSWORD=%s\n' "$senha" ;;
        GEMINI_API_KEY=) printf 'GEMINI_API_KEY=%s\n' "$gemini" ;;
        '# ANTHROPIC_API_KEY=')
          if [ -n "$anthropic" ]; then printf 'ANTHROPIC_API_KEY=%s\n' "$anthropic"; else printf '%s\n' "$linha"; fi ;;
        *) printf '%s\n' "$linha" ;;
      esac
    done <"$modelo" >"$arquivo"
  )
  chmod 600 "$arquivo"
  echo "Configuração gravada em $arquivo (só o root lê)."
}

# Swap de 2 GB: o build do frontend não cabe nos 2 GB de memória da e2-small sem ele.
criar_swap() {
  if swapon --show | grep -q .; then return 0; fi
  fallocate -l 2G /swapfile
  chmod 600 /swapfile
  mkswap /swapfile >/dev/null
  swapon /swapfile
  grep -q '^/swapfile ' /etc/fstab || echo '/swapfile none swap sw 0 0' >>/etc/fstab
}

# Docker Engine + Compose pelo repositório oficial da Docker para Ubuntu.
instalar_docker() {
  if command -v docker >/dev/null && docker compose version >/dev/null 2>&1; then return 0; fi
  apt-get update
  apt-get install -y ca-certificates curl git
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc
  local codinome
  codinome=$(. /etc/os-release && echo "$VERSION_CODENAME")
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $codinome stable" \
    >/etc/apt/sources.list.d/docker.list
  apt-get update
  apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
}

# Rodada diária de indexação: completa os embeddings que a cota grátis do Gemini deixou para trás.
instalar_cron() {
  local deploy=$1
  cat >/etc/cron.d/seinfra-indexar <<CRON
17 3 * * * root cd $deploy && docker compose run --rm -T backend seinfra-corpus indexar >>/var/log/seinfra-indexar.log 2>&1
CRON
  chmod 644 /etc/cron.d/seinfra-indexar
}

# Endereço público do painel e do /v1 do OmniRoute: omniroute.<domínio do site>, pelo Caddy do site.
# Uso: escrever_site_omniroute <arquivo .caddy>
escrever_site_omniroute() {
  cat >"$1" <<'CADDY'
# Criado por deploy/omniroute/instalar.sh --publico. Para fechar: instalar.sh --fechar
omniroute.{$SEINFRA_DOMINIO} {
	header {
		Strict-Transport-Security "max-age=31536000"
		-Server
	}
	reverse_proxy omniroute:20128 {
		flush_interval -1
	}
}
CADDY
  chmod 644 "$1"
}

# Memória total em kB, lida de um arquivo no formato de /proc/meminfo (o OmniRoute não cabe numa VM de 2 GB).
memoria_total_kb() {
  awk '/^MemTotal:/ { print $2 }' "$1"
}
