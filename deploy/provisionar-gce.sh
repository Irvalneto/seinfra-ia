#!/usr/bin/env bash
# Cria a VM no Google Cloud. Rode no Cloud Shell (console.cloud.google.com, ícone ">_").
# Uso: PROJETO=meu-projeto ./provisionar-gce.sh     (DRY_RUN=1 só mostra os comandos)
set -euo pipefail
PROJETO=${PROJETO:?defina PROJETO com o id do projeto no Google Cloud}
ZONA=${ZONA:-southamerica-east1-a}
TIPO=${TIPO:-e2-small}
NOME=${NOME:-seinfra-ia}
REGIAO=${ZONA%-*}

g() {
  if [ "${DRY_RUN:-}" = 1 ]; then echo "+ gcloud $*"; else gcloud "$@"; fi
}
existe() {
  [ "${DRY_RUN:-}" = 1 ] && return 1
  gcloud "$@" >/dev/null 2>&1
}

g config set project "$PROJETO"
g services enable compute.googleapis.com

existe compute addresses describe "$NOME-ip" --region="$REGIAO" \
  || g compute addresses create "$NOME-ip" --region="$REGIAO"
if [ "${DRY_RUN:-}" = 1 ]; then
  IP=203.0.113.10
else
  IP=$(gcloud compute addresses describe "$NOME-ip" --region="$REGIAO" --format='value(address)')
fi

existe compute firewall-rules describe "$NOME-web" \
  || g compute firewall-rules create "$NOME-web" --allow=tcp:80,tcp:443 --target-tags=seinfra-web \
       --description="HTTP/HTTPS da IA do Controle Interno"

existe compute instances describe "$NOME" --zone="$ZONA" \
  || g compute instances create "$NOME" --zone="$ZONA" --machine-type="$TIPO" \
       --image-family=ubuntu-2404-lts-amd64 --image-project=ubuntu-os-cloud \
       --boot-disk-size=30GB --boot-disk-type=pd-balanced \
       --address="$IP" --tags=seinfra-web

cat <<FIM

VM pronta. IP: $IP
Próximo passo (ainda no Cloud Shell):
  gcloud compute ssh $NOME --zone=$ZONA
e, dentro da VM, siga o passo 3 do deploy/LEIAME.md.
FIM
