#!/bin/sh
# Cópia de segurança do banco: um arquivo por dia em /backups, guardados 7 dias.
# Sem pipe: no dash não há pipefail, e um pg_dump falho viraria um .sql.gz vazio e "válido".
set -eu
arquivo="/backups/seinfra-$(date +%Y%m%d-%H%M).sql.gz"
trap 'rm -f "$arquivo.sql.tmp" "$arquivo.tmp"' EXIT
if ! pg_dump -h db -U postgres -f "$arquivo.sql.tmp" seinfra; then
  echo "backup falhou: pg_dump; nenhuma cópia antiga foi apagada" >&2
  exit 1
fi
gzip -c "$arquivo.sql.tmp" > "$arquivo.tmp"
mv "$arquivo.tmp" "$arquivo"
find /backups -name 'seinfra-*.sql.gz' -mtime +6 -delete
echo "backup: $arquivo"
