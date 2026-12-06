#!/bin/sh
# Cópia de segurança do banco: um arquivo por dia em /backups, guardados 7 dias.
set -eu
arquivo="/backups/seinfra-$(date +%Y%m%d-%H%M).sql.gz"
pg_dump -h db -U postgres seinfra | gzip > "$arquivo.tmp"
mv "$arquivo.tmp" "$arquivo"
find /backups -name 'seinfra-*.sql.gz' -mtime +6 -delete
echo "backup: $arquivo"
