#!/bin/sh
# Cópia de segurança dos dados do OmniRoute: um arquivo por dia em /backups, guardados 7 dias.
set -eu
arquivo="/backups/omniroute-$(date +%Y%m%d-%H%M).tar.gz"
trap 'rm -f "$arquivo.tmp"' EXIT
if ! tar -czf "$arquivo.tmp" -C /dados .; then
  echo "backup falhou: tar; nenhuma cópia antiga foi apagada" >&2
  exit 1
fi
mv "$arquivo.tmp" "$arquivo"
find /backups -name 'omniroute-*.tar.gz' -mtime +6 -delete
echo "backup: $arquivo"
