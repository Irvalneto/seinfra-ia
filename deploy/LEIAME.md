# Implantação da IA do Controle Interno

Este roteiro põe o site no ar numa máquina virtual (VM) pequena do Google Cloud, com HTTPS, banco de dados, cópia de segurança diária e atualização com um comando. Não é preciso instalar nada no seu computador: tudo roda pelo navegador.

**Custo estimado:** cerca de US$ 15 por mês (VM e2-small em São Paulo, disco de 30 GB e IP fixo), mais o uso das APIs do Gemini ou do Claude.

## O que você vai precisar

- Uma conta Google com acesso ao [Google Cloud](https://console.cloud.google.com) e um cartão para o faturamento.
- A chave da API do Gemini (obrigatória: a busca no acervo usa os embeddings do Gemini).
- Opcional: a chave da API da Anthropic, para usar o Claude. Deixe para depois da verificação descrita em "Ligar o Claude".

## 1. Projeto e faturamento

1. No [console do Google Cloud](https://console.cloud.google.com), crie um projeto (por exemplo, `seinfra-ia`). Anote o **ID do projeto**, que aparece embaixo do nome.
2. Em **Faturamento**, vincule uma conta de faturamento ao projeto.
3. Recomendado: em **Faturamento → Orçamentos e alertas**, crie um orçamento de US$ 25 por mês com alerta por e-mail.

## 2. Criar a VM

1. No console, clique no ícone **>_** (Cloud Shell), no canto superior direito. Abre um terminal no navegador.
2. Cole, trocando `SEU-PROJETO` pelo ID do projeto:

   ```bash
   git clone https://github.com/Irvalneto/seinfra-ia.git && cd seinfra-ia/deploy
   PROJETO=SEU-PROJETO ./provisionar-gce.sh
   ```

   O script liga a API do Compute Engine, reserva um IP fixo, libera as portas 80 e 443 e cria a VM `seinfra-ia` (e2-small, Ubuntu 24.04, disco de 30 GB, em São Paulo). Pode rodar de novo sem problema: o que já existe é mantido. Para só ver os comandos, sem criar nada, use `DRY_RUN=1`.

3. No fim, ele mostra o IP da VM. Anote.

## 3. Instalar

Ainda no Cloud Shell, entre na VM:

```bash
gcloud compute ssh seinfra-ia --zone=southamerica-east1-a
```

Dentro da VM:

```bash
sudo git clone https://github.com/Irvalneto/seinfra-ia.git /opt/seinfra-ia
sudo /opt/seinfra-ia/deploy/instalar.sh
```

O instalador:

1. cria 2 GB de memória extra (swap), sem a qual a montagem do site não cabe na VM;
2. instala o Docker;
3. pergunta o domínio. Aperte Enter para usar o endereço automático `IP-COM-HIFENS.sslip.io`, que já funciona com HTTPS;
4. pede as chaves das APIs. O que você digita não aparece na tela, e as chaves ficam só em `/opt/seinfra-ia/deploy/.env`, que só o root lê;
5. monta e sobe o site (a primeira vez leva de 10 a 15 minutos);
6. indexa o acervo de normas e agenda uma rodada diária às 03:17 para completar o que a cota grátis do Gemini deixar para trás (registro em `/var/log/seinfra-indexar.log`);
7. pede e-mail, nome e senha do primeiro usuário, que já entra como **administrador** (pode incluir normas e cadastrar as outras pessoas pelo site; veja "Administração pelo site").

No fim, mostra o endereço do site. O certificado HTTPS sai no primeiro acesso e pode levar até um minuto.

Se algo falhar no meio, corrija e rode `sudo /opt/seinfra-ia/deploy/instalar.sh` de novo: os passos já feitos são pulados, e a configuração e os dados são mantidos.

## Uso do dia a dia

Todos os comandos abaixo rodam dentro da VM (passo 3, primeiro comando), na pasta `/opt/seinfra-ia/deploy`:

```bash
cd /opt/seinfra-ia/deploy
```

**Atualizar para a versão mais nova** (os dados ficam):

```bash
sudo ./atualizar.sh
```

Na primeira atualização para a versão com a tela de administração, só o primeiro usuário cadastrado (o da instalação) continua administrador; os demais passam a usuários comuns. Se mais alguém precisar administrar, promova a pessoa em Administração → Usuários.

**Ver se está tudo de pé:**

```bash
sudo docker compose ps
```

**Ver os registros do sistema** (Ctrl+C para sair):

```bash
sudo docker compose logs -f backend
```

**Criar um administrador pela linha de comando** (o normal é cadastrar pelo site; use isto só se ninguém conseguir mais entrar como administrador):

```bash
sudo docker compose run --rm backend seinfra-admin criar-usuario --email pessoa@exemplo.gov.br --nome "Nome da Pessoa"
```

**Reiniciar:**

```bash
sudo docker compose restart
```

## Administração pelo site

Quem é administrador vê o link **Administração** na barra do topo. Quem não é não vê o link e, se abrir o endereço direto, volta para a consulta.

**Incluir uma norma nova no acervo:**

1. Em Administração → Normas, preencha a ficha (título, tipo, número, ano, órgão, situação) e escolha o PDF. O identificador é sugerido a partir do tipo, número e ano; ele aparece nos links das citações e não pode repetir o de outra norma.
2. Marque "Ler páginas escaneadas (OCR)" se o PDF for imagem, e "Diário oficial em duas colunas" se for página de DOE.
3. Clique em **Enviar para conversão**. A norma aparece na lista como "Convertendo…" e, em alguns segundos, "Aguardando sua conferência".
4. Abra a norma e confira o relatório: quantos artigos saíram, se há lacunas na numeração, páginas sem texto e alertas. A lista de dispositivos mostra como o texto foi dividido; cada linha é um trecho que a busca vai citar. **Baixar .md** traz o texto convertido inteiro.
5. Se estiver certo, clique em **Aprovar e incluir no acervo**. A norma passa a "Entrando no acervo…" e depois "No acervo", e já pode ser citada nas respostas. Se a conversão não achou nenhum artigo, o botão fica desligado: confira o PDF (talvez precise de OCR), descarte e envie de novo.
6. Se aparecer "Cota do Gemini esgotada", a cota diária do Gemini acabou no meio da inclusão: nada ficou pela metade. Clique em **Tentar de novo** no dia seguinte.

Uma norma já aprovada não pode ser descartada pelo site. As normas que vêm com o sistema não aparecem nessa lista, e a rodada diária de indexação não apaga as que foram incluídas pelo site.

**Cadastrar e gerir pessoas** (Administração → Usuários):

- **Novo usuário:** nome, e-mail e uma senha inicial de pelo menos 10 caracteres. Marque "Administrador" só para quem vai incluir normas e cadastrar pessoas. Passe a senha à pessoa por um canal seguro.
- **Trocar senha:** define uma senha nova para a pessoa e a desconecta de onde estiver logada.
- **Desativar:** a pessoa sai na hora e não entra mais; as conversas dela ficam guardadas. **Reativar** devolve o acesso.
- Ninguém altera a própria conta nessa tela, e o sistema não deixa ficar sem nenhum administrador ativo.

**Trocar a própria senha:** clique no seu nome na barra do topo (no celular, em "Conta"), informe a senha atual e a nova. Você continua logado neste aparelho e sai dos outros.

## Cópias de segurança

O banco é copiado todo dia, e as cópias dos últimos 7 dias ficam na VM. Para baixar a mais recente para o Cloud Shell (e de lá para o seu computador, pelo menu **⋮ → Fazer download** do Cloud Shell):

```bash
gcloud compute ssh seinfra-ia --zone=southamerica-east1-a --command \
  'sudo docker run --rm -v seinfra_backups:/b alpine sh -c "cat \$(ls -t /b/*.sql.gz | head -1)"' > seinfra-backup.sql.gz
```

Recomendado: baixe uma cópia por semana e guarde fora do Google Cloud. Os documentos enviados ficam no volume `seinfra_uploads`; o banco guarda o texto extraído deles.

### Restaurar uma cópia

Isso **substitui** todo o banco atual pelo conteúdo da cópia (usuários, conversas e processos).

1. Se a cópia está no seu computador, envie-a primeiro ao Cloud Shell (menu **⋮ → Fazer upload**) e de lá para a VM:

   ```bash
   gcloud compute scp seinfra-backup.sql.gz seinfra-ia:~ --zone=southamerica-east1-a
   ```

   Numa VM nova (depois de "Desligar e apagar"), faça antes os passos 2 e 3: a instalação cria uma configuração nova, com senha do banco nova, e a cópia não depende dela. As chaves das APIs são pedidas de novo.

2. Dentro da VM:

   ```bash
   cd /opt/seinfra-ia/deploy
   sudo docker compose stop backend frontend backup
   sudo docker compose exec -T db psql -q -U postgres -c 'DROP DATABASE seinfra' -c 'CREATE DATABASE seinfra'
   gunzip -c ~/seinfra-backup.sql.gz | sudo docker compose exec -T db psql -q -v ON_ERROR_STOP=1 -U postgres -d seinfra
   sudo docker compose up -d --wait
   ```

Os documentos enviados (volume `seinfra_uploads`) não estão na cópia; o texto extraído deles, sim.

## Usar um domínio próprio

1. No DNS do domínio (por exemplo, `ia.seinfra.belem.pa.gov.br`), crie um registro **A** apontando para o IP da VM.
2. Na VM, troque o domínio em `.env` e reinicie o Caddy:

   ```bash
   cd /opt/seinfra-ia/deploy
   sudo sed -i 's/^SEINFRA_DOMINIO=.*/SEINFRA_DOMINIO=ia.seinfra.belem.pa.gov.br/' .env
   sudo docker compose up -d
   ```

O certificado do domínio novo sai no primeiro acesso.

## Ligar o Claude

O Claude como provedor ainda precisa de uma verificação com a chave real (veja o PR do Plano 5). Depois dela:

1. Na VM, edite `/opt/seinfra-ia/deploy/.env` com `sudo nano .env`:
   - tire o `#` da linha `ANTHROPIC_API_KEY=` e cole a chave depois do `=`;
   - para o Claude responder às perguntas, tire também o `#` da linha `SEINFRA_PROVEDOR=claude`. Sem isso, o Gemini continua como principal e, com a chave da Anthropic presente, o Claude vira o reserva automático.
2. Aplique: `sudo docker compose up -d`.

## OmniRoute (opcional)

O OmniRoute é um gateway de modelos que fica na mesma VM e dá ao site um só endereço para respostas, OCR e busca, com provedores gratuitos variados. O que ele faz, os riscos e as variáveis estão em `docs/omniroute.md`. Instalar não muda o site: ele só passa a usar o OmniRoute quando você trocar as variáveis, depois da verificação ao vivo.

### 1. Memória da VM

O OmniRoute não cabe ao lado do site numa e2-small (2 GB); o instalador recusa máquinas com menos de 4 GB. Passe a VM para **e2-medium** (4 GB), o que aumenta o custo mensal (confira o preço no console). No Cloud Shell, com o site fora do ar por uns 2 minutos (o IP fixo e os dados são mantidos):

```bash
gcloud compute instances stop seinfra-ia --zone=southamerica-east1-a
gcloud compute instances set-machine-type seinfra-ia --zone=southamerica-east1-a --machine-type=e2-medium
gcloud compute instances start seinfra-ia --zone=southamerica-east1-a
```

### 2. Instalar

Dentro da VM, com o site no ar:

```bash
sudo /opt/seinfra-ia/deploy/atualizar.sh
sudo /opt/seinfra-ia/deploy/omniroute/instalar.sh
```

O `atualizar.sh` traz esta versão do repositório. O instalador cria `deploy/omniroute/.env` (só o root lê), sobe o OmniRoute e o Redis dele, e o liga à rede do site: o backend o alcança em `http://omniroute:20128/v1`. O painel fica só dentro da VM. A primeira vez baixa uns 600 MB.

### 3. Configurar no painel

No Cloud Shell, abra um túnel até a VM e deixe-o aberto:

```bash
gcloud compute ssh seinfra-ia --zone=southamerica-east1-a -- -N -L 8080:127.0.0.1:20128
```

Clique em **Visualização na Web → Visualizar na porta 8080**. No painel:

1. Crie a senha de login (não pule: sem senha, o login do painel fica desligado). O código de uso único que ele pede aparece na VM com `sudo docker compose -f /opt/seinfra-ia/deploy/omniroute/compose.yml logs omniroute | grep BOOTSTRAP`.
2. Em **Providers**, conecte os provedores. Deixe de fora os que usam a sessão do navegador e não ligue o modo "stealth".
3. Crie um combo para as consultas e outro para os pareceres (modelos que chamam ferramentas bem), escolha um modelo com visão para o OCR e um modelo de embeddings no formato `provedor/modelo`.
4. Em **API Keys**, crie a chave do SEINFRA. Ela só aparece uma vez.

### 4. Ligar o site ao OmniRoute

Em `/opt/seinfra-ia/deploy/.env` (`sudo nano`), tire o `#` das linhas `SEINFRA_OMNIROUTE_BASE_URL=` e `OMNIROUTE_API_KEY=` e cole a chave depois do `=`. Aplique com `sudo docker compose up -d`, na pasta `deploy`. Por enquanto, não mude `SEINFRA_PROVEDOR`, `SEINFRA_OCR` nem `SEINFRA_EMBEDDINGS`: a troca vem depois da verificação ao vivo, e a da busca exige `seinfra-corpus reindexar` (veja `docs/omniroute.md`).

### Endereço público, para a verificação ao vivo

A verificação ao vivo roda fora da VM e precisa de um endereço com HTTPS:

```bash
sudo /opt/seinfra-ia/deploy/omniroute/instalar.sh --publico
```

O painel e o `/v1` passam a responder em `https://omniroute.<domínio do site>` (com o endereço automático, `omniroute.IP-COM-HIFENS.sslip.io`). O `/v1` exige a chave e o painel, a senha. Com domínio próprio, crie antes o registro DNS `omniroute` apontando para o IP da VM. Terminada a verificação, feche:

```bash
sudo /opt/seinfra-ia/deploy/omniroute/instalar.sh --fechar
```

### Atualizar e cópias

O `atualizar.sh` não mexe no OmniRoute. Para trazer a versão nova dele:

```bash
cd /opt/seinfra-ia/deploy/omniroute && sudo docker compose pull && sudo docker compose up -d --wait
```

Os dados do OmniRoute (provedores, com as chaves cifradas, combos e chaves de acesso) são copiados todo dia, com 7 dias guardados. Para baixar a mais recente pelo Cloud Shell:

```bash
gcloud compute ssh seinfra-ia --zone=southamerica-east1-a --command \
  'sudo docker run --rm -v omniroute_copias:/b alpine sh -c "cat \$(ls -t /b/*.tar.gz | head -1)"' > omniroute-backup.tar.gz
```

## Desligar e apagar

Para parar de pagar a VM, apague-a pelo Cloud Shell. Isso apaga também os dados, então baixe uma cópia de segurança antes:

```bash
gcloud compute instances delete seinfra-ia --zone=southamerica-east1-a
gcloud compute addresses delete seinfra-ia-ip --region=southamerica-east1
gcloud compute firewall-rules delete seinfra-ia-web
```
