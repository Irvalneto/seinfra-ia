# OmniRoute como gateway de modelos

O OmniRoute é um gateway no formato OpenAI. Com ele, o SEINFRA pode usar um só endereço para as respostas do agente
(`SEINFRA_PROVEDOR=omniroute`), o OCR das páginas escaneadas (`SEINFRA_OCR=omniroute`) e os embeddings da busca
(`SEINFRA_EMBEDDINGS=omniroute`). Cada uso é independente: pode-se ligar só um deles.

## Instalação

Suba o OmniRoute como um serviço chamado `omniroute`, na mesma rede Docker do app. Para a imagem, as variáveis e o
volume do próprio gateway, siga o guia de instalação (self-host) do OmniRoute; aqui só se mostra como o app o alcança.

```yaml
services:
  omniroute:
    # ... conforme o guia de self-host do OmniRoute (imagem, volume, variáveis do gateway)
    networks: [seinfra]
    # a porta do gateway é a 20128; não precisa ser publicada fora da rede

  app:
    # ... serviço existente do SEINFRA
    networks: [seinfra]
    environment:
      SEINFRA_OMNIROUTE_BASE_URL: http://omniroute:20128/v1
      OMNIROUTE_API_KEY: ${OMNIROUTE_API_KEY}

networks:
  seinfra: {}
```

A URL **termina em `/v1`**; sem isso o app recusa a configuração. A chave `OMNIROUTE_API_KEY` é criada no painel do
OmniRoute e vai no `.env` (nunca no repositório).

## Variáveis

| Variável | Para quê |
|---|---|
| `SEINFRA_PROVEDOR`, `SEINFRA_PROVEDOR_RESERVA` | `omniroute` como principal ou reserva das respostas |
| `SEINFRA_OCR` | `omniroute` para ler páginas escaneadas (o Tesseract continua como reserva) |
| `SEINFRA_EMBEDDINGS` | `omniroute` para os embeddings da busca |
| `SEINFRA_OMNIROUTE_BASE_URL`, `OMNIROUTE_API_KEY` | endereço (com `/v1`) e chave |
| `SEINFRA_OMNIROUTE_CHAT_MODEL` | modelo ou combo das consultas |
| `SEINFRA_OMNIROUTE_PARECER_MODEL` | modelo ou combo dos pareceres |
| `SEINFRA_OMNIROUTE_OCR_MODEL` | modelo com visão para o OCR |
| `SEINFRA_OMNIROUTE_EMBED_MODEL` | modelo de embeddings |
| `SEINFRA_EMBED_DIM` | dimensão dos vetores (padrão 768) |
| `SEINFRA_OMNIROUTE_EMBED_PEDIR_DIMENSAO` | se `true`, envia `dimensions` ao servidor |
| `SEINFRA_EMBED_PREFIXO_CONSULTA`, `SEINFRA_EMBED_PREFIXO_DOCUMENTO` | prefixos de instrução |
| `SEINFRA_OMNIROUTE_SEGURAR_TEXTO` | segura o texto até o fim da rodada |

Não há modelo padrão: use os nomes que aparecem no painel do OmniRoute.

## Modelos

- **Consulta e parecer:** use combos do OmniRoute (lista de modelos com fallback). Prefira modelos que chamam
  ferramentas bem: o agente depende disso para buscar e citar dispositivos.
- **OCR:** um modelo com visão (aceita imagem no chat).
- **Embeddings:** use o modelo no formato `provedor/modelo`. Combos **não** servem em `/v1/embeddings`.
- **`SEINFRA_EMBED_DIM`:** deve ser a dimensão real que o modelo devolve; o app confere e recusa vetores de outro
  tamanho. Ligue `SEINFRA_OMNIROUTE_EMBED_PEDIR_DIMENSAO=true` apenas se o modelo aceitar o parâmetro `dimensions`
  (modelos com dimensão reduzível) e você quiser uma dimensão menor que a nativa.
- **Prefixos:** modelos assimétricos (consulta e documento tratados de forma diferente) pedem um prefixo de instrução
  em cada lado; defina `SEINFRA_EMBED_PREFIXO_CONSULTA` e `SEINFRA_EMBED_PREFIXO_DOCUMENTO` conforme o modelo. Mudar
  prefixo muda a identidade dos embeddings e exige reindexar.
- **`SEINFRA_OMNIROUTE_SEGURAR_TEXTO=true`:** útil se o gateway mistura raciocínio e texto na resposta; o texto só é
  mostrado ao fim da rodada.

## Trocar o modelo de embeddings (reindexação)

O app se recusa a iniciar se o modelo indexado difere do configurado. Para trocar sem tirar a busca do ar:

1. Com o app rodando na configuração **antiga**, rode o comando com as variáveis **novas**
   (`SEINFRA_EMBEDDINGS`, `SEINFRA_OMNIROUTE_EMBED_MODEL`, `SEINFRA_EMBED_DIM`, prefixos): `seinfra-corpus reindexar`.
2. Se a cota acabar, o comando diz quantos textos faltam; rode de novo para continuar de onde parou.
3. Ao fim, a troca é feita de uma vez. **Reinicie o app** com a configuração nova logo em seguida. Até o reinício,
   o app antigo busca só por texto e grava as páginas enviadas sem embedding (nunca mistura vetores de modelos
   diferentes).
4. Depois de reiniciar com a configuração nova, rode `seinfra-corpus reindexar` mais uma vez: ele completa os
   embeddings das páginas enviadas entre a troca e o reinício e diz quantas completou.
5. Para desistir no meio, rode `seinfra-corpus reindexar --cancelar`; nada muda na busca. Se o comando disser que o
   modelo devolveu outra dimensão, corrija `SEINFRA_EMBED_DIM` e rode `--cancelar` antes de começar de novo.

Depois da troca, compare a qualidade com `seinfra-corpus avaliar` (recall@k).

## Recomendações

- Desligue no OmniRoute os provedores que dependem de cookie do navegador e o modo "stealth": são instáveis e podem
  violar termos de uso; para um serviço institucional, use provedores com chave de API.
- Se a intenção é usar só modelos gratuitos, ative `STRICT_ZERO_COST` no OmniRoute.
- Mantenha o Gemini como reserva (`SEINFRA_PROVEDOR_RESERVA`) enquanto avalia o gateway.

## Teste ao vivo

```
SEINFRA_TESTE_VIVO=1 SEINFRA_OMNIROUTE_BASE_URL=... OMNIROUTE_API_KEY=... \
SEINFRA_OMNIROUTE_CHAT_MODEL=... SEINFRA_OMNIROUTE_OCR_MODEL=... \
SEINFRA_OMNIROUTE_EMBED_MODEL=... SEINFRA_EMBED_DIM=<dimensão do modelo> \
uv run pytest tests/test_omniroute_vivo.py -v
```

O teste de embeddings usa sempre o OmniRoute, qualquer que seja `SEINFRA_EMBEDDINGS`, e é pulado sem
`SEINFRA_OMNIROUTE_EMBED_MODEL`. `SEINFRA_EMBED_DIM` deve ser a dimensão que o modelo devolve.
