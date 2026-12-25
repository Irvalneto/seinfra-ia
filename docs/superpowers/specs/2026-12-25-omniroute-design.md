# OmniRoute como provedor da SEINFRA IA (respostas, OCR e busca): design

Data: 2026-12-25. Escopo e escolhas aprovados na conversa com o usuário; o texto final deste documento aguarda a aprovação dele. Revisado por um construtor independente; as perguntas dele foram respondidas aqui.

## Intenção e porquê

Poder rodar a SEINFRA IA inteira pelo **OmniRoute** (https://github.com/cheaper-inference/OmniRoute), um roteador auto-hospedado que expõe um endereço único no formato da OpenAI (`/v1`) e encaminha cada pedido a um de centenas de provedores, muitos gratuitos. Uso **em produção**, não só em testes, e **em tudo**: respostas da IA (consulta, análise, parecer, sumário das peças), OCR das páginas escaneadas e embeddings da busca. A leitura de que o motivo é custo e independência de cotas (Gemini sem cota, créditos do Claude esgotados) é nossa; o usuário não a contestou.

Riscos que o usuário declarou conhecer e aceitar: os dados (inclusive o conteúdo de processos) podem passar por provedores gratuitos variados; a chamada de ferramentas pode ser instável em modelos gratuitos; há risco de termos de uso nos provedores; é mais um servidor para manter.

## Objetivos

1. `SEINFRA_PROVEDOR=omniroute`: as respostas saem pelo OmniRoute, com as mesmas ferramentas, verificação de citações e avisos.
2. `SEINFRA_OCR=omniroute`: o OCR das páginas sai por um modelo com visão no OmniRoute, com o Tesseract de reserva.
3. `SEINFRA_EMBEDDINGS=omniroute`: os embeddings da busca (acervo, processos enviados e perguntas) saem pelo endpoint `/v1/embeddings` do OmniRoute, com **qualquer modelo e qualquer dimensão**.
4. Com os três no OmniRoute, a aplicação sobe e funciona **sem chave do Gemini nem do Claude**.
5. Antes de virar o padrão de produção, a qualidade é medida e comparada com a marca atual do Gemini (ver "Pronto quando").

## Não objetivos

- Instalar, hospedar ou configurar o OmniRoute em si (provedores, contas, combos). Isso fica com o usuário; entregamos só como apontar o app para ele e quais ajustes recomendamos.
- Embeddings multimodais (imagem → vetor). Só texto.
- Trocar de modelo de embeddings sem reindexar. Nunca há mistura de vetores de modelos diferentes.
- Mudar o comportamento de quem não configura nada: o padrão continua Gemini para as três funções.

## Antiobjetivos (seria um fracasso mesmo funcionando)

- Busca que mistura, sem avisar, vetores de modelos ou dimensões diferentes (resultados errados e silenciosos).
- Uma resposta servida por outro modelo sem nenhum registro de qual foi.
- Chave do OmniRoute em código, git, log ou mensagem ao usuário.
- Ferramenta executada com argumentos malformados ou cortados.

## Restrições

- Protocolos existentes não mudam: `ModeloLLM.gerar` (`backend/seinfra/agente/llm.py`), `Ocr.texto_da_pagina(png) -> str` (`backend/seinfra/ocr.py`), `Embedder` (`backend/seinfra/busca/embeddings.py`: `dim`, `embed_documentos`, `embed_consulta`).
- O adaptador `OpenAICompativelLLM` do Plano 6 (`backend/seinfra/agente/openai_compat.py`) é a base das respostas. As regras de segurança dele valem igual.
- O banco hoje fixa `vector(768)` em `dispositivos.embedding` e `paginas_documento.embedding`, com índice HNSW em `dispositivos`. O `config.py` recusa `SEINFRA_EMBED_DIM` diferente de 768 (`_dim_fixa`). As duas coisas mudam.
- O pgvector só indexa com HNSW vetores de até 2.000 dimensões (tipo `vector`). O acervo tem ~2,6 mil trechos e um processo até 2.000 páginas: busca exata, sem índice, é aceitável acima desse limite.
- O OmniRoute não aceita combos em `/v1/embeddings` (exige `provedor/modelo`, ex.: `jina-ai/jina-embeddings-v5-omni-small`). Nas respostas e no OCR, combos funcionam.
- `paginas_documento.origem` tem uma restrição de valores (`ocr_claude` entrou por migração idempotente no Plano 5); a origem nova `ocr_omniroute` entra do mesmo jeito, e o rótulo dela aparece na interface (frontend).
- Deploy previsto: uma VM com Docker Compose e Caddy. O OmniRoute roda ao lado, como outro serviço.
- Português do Brasil em toda mensagem ao usuário; mensagens de erro fixas, sem detalhes da API.

## Abordagens consideradas

Para as respostas e o OCR havia um caminho sensato (o adaptador do Plano 6 e um OCR por imagem no formato da OpenAI). A escolha real foi a dos embeddings:

1. **O mesmo modelo de hoje via OmniRoute** (`openrouter/google/gemini-embedding-001`, 768). Sem mudança no banco, mas continua sendo o Google por trás, é pago pela OpenRouter, e o formato da OpenAI não leva o tipo de tarefa (documento/pergunta) que usamos hoje. Descartada: não tira a busca do Google.
2. **Um modelo gratuito de 768 dimensões.** Sem mudança no banco; reindexação. Descartada pelo usuário em favor da 3: restringe a escolha de modelo.
3. **Qualquer modelo, qualquer dimensão (escolhida).** Exige migrar o banco para a dimensão do modelo escolhido e reindexar acervo e processos. Mais flexível; mais trabalho agora.

## Decisões de como fazer

Marcadas **(usuário)** quando o usuário decidiu; **(nossa)** quando é proposta nossa, sujeita à aprovação deste documento.

### Configuração (nossa)

- `SEINFRA_PROVEDOR` e `SEINFRA_PROVEDOR_RESERVA` ganham `omniroute`. `SEINFRA_OCR` ganha `omniroute`. Nova `SEINFRA_EMBEDDINGS` = `gemini` (padrão) | `omniroute`.
- `SEINFRA_OMNIROUTE_BASE_URL` (sem padrão: obrigatória quando qualquer função usa o OmniRoute; ex.: `http://omniroute:20128/v1` no Compose) e `OMNIROUTE_API_KEY`.
- Modelos: `SEINFRA_OMNIROUTE_CHAT_MODEL`, `SEINFRA_OMNIROUTE_PARECER_MODEL` (combos ou `provedor/modelo`), `SEINFRA_OMNIROUTE_OCR_MODEL` (com visão), `SEINFRA_OMNIROUTE_EMBED_MODEL` (`provedor/modelo`). Sem padrões inventados: obrigatórios quando a função correspondente usa o OmniRoute, e a mensagem de erro nomeia a variável.
- `SEINFRA_EMBED_DIM` passa a aceitar qualquer inteiro positivo; continua 768 por padrão (Gemini). Com o OmniRoute, é **uma checagem**: o modelo tem de devolver essa dimensão. Só com `SEINFRA_OMNIROUTE_EMBED_PEDIR_DIMENSAO=true` o app envia `dimensions` ao `/v1/embeddings` (para cortar modelos grandes, ex.: Qwen3-Embedding 4096 → 1024, e manter o índice HNSW); fica desligado por padrão porque alguns provedores recusam o parâmetro. **(nossa, após a revisão)**
- Prefixos opcionais de embeddings `SEINFRA_EMBED_PREFIXO_CONSULTA` e `SEINFRA_EMBED_PREFIXO_DOCUMENTO` (vazios por padrão), porque modelos assimétricos (ex.: Qwen3-Embedding, E5) perdem qualidade sem a instrução de pergunta; substituem o `task_type` do Gemini.
- Chave "presente" segue a regra atual (qualquer valor não vazio, inclusive `via-proxy`).

### Exigência de chaves (nossa)

- A chave do Gemini passa a ser exigida só quando alguma função usa o Gemini (provedor, reserva, OCR ou embeddings). A do OmniRoute, só quando alguma função usa o OmniRoute. A mensagem nomeia a variável, nunca o valor.

### Respostas (nossa)

- Provedor `omniroute` monta `OpenAICompativelLLM` com rótulo **"OmniRoute"**, apontando para `SEINFRA_OMNIROUTE_BASE_URL`.
- **Sem** `chat_template_kwargs` (é próprio do Nemotron): o adaptador ganha o modo "sem controle de raciocínio", e o raciocínio fica a cargo do combo no OmniRoute.
- Reserva automática com o OmniRoute principal: o Gemini se a chave existir; senão, nenhuma (o próprio OmniRoute já faz fallback entre provedores). O OmniRoute só é reserva de outro provedor se pedido.
- **Robustez para servidores variados** — os itens adiados da revisão do Plano 6 passam a ser obrigatórios, cada um com teste:
  - nome da ferramenta repetido em cada pedaço do stream não é concatenado;
  - argumentos vazios (`""`) são reenviados no histórico como `"{}"` (e argumentos válidos, reenviados em JSON normalizado);
  - raciocínio no texto sem `<think>` de abertura (só `…</think>`) não é mostrado;
  - chamadas sem `index` no stream não se fundem (nova chamada quando chega um id novo);
  - **402** (crédito/pagamento) vira sobrecarga e vai à reserva, com mensagem fixa. **403** continua erro visível com o código, sem reserva: chave revogada ou modelo bloqueado por política do OmniRoute (ex.: `STRICT_ZERO_COST`) precisam aparecer, não ser escondidos pelo Gemini. Vale também para o Nemotron (adaptador compartilhado). **(nossa, após a revisão)**
- **Registro do modelo que respondeu:** o nome do modelo devolvido nos pedaços do stream (`chunk.model`) vai para a auditoria (`auditoria.detalhe`), sem o texto da pergunta. Não é mostrado na tela.

### OCR (nossa)

- `OmniRouteOcr` envia a página como imagem (PNG em data URI) a `SEINFRA_OMNIROUTE_OCR_MODEL` pelo chat no formato da OpenAI, com a mesma instrução de transcrição usada pelos OCRs atuais, e fica sob `OcrComReserva` com o Tesseract.
- Mesmas regras do OCR do Claude: página cortada por tamanho vai ao Tesseract; 429/402/403 contam como cota (a reserva assume); erro vira mensagem fixa.
- Origem `ocr_omniroute` em `paginas_documento`, por migração idempotente; rótulo na interface: "OCR (OmniRoute)".

### Busca e embeddings (usuário: opção 3; detalhes nossos)

- `OmniRouteEmbedder` chama `/v1/embeddings` com `SEINFRA_OMNIROUTE_EMBED_MODEL`, em lotes, aplicando os prefixos e normalizando os vetores como o `GeminiEmbedder` faz. Se o modelo devolver dimensão diferente de `SEINFRA_EMBED_DIM`, erro claro (nunca grava).
- **O banco guarda qual modelo e dimensão estão indexados** (uma linha de configuração da busca). Ao subir, a aplicação compara com a configuração:
  - iguais → sobe normalmente;
  - diferentes → **não sobe**, com a mensagem "Os embeddings indexados são de <modelo> (<dim>); a configuração pede <modelo> (<dim>). Rode `seinfra-corpus reindexar`." Nunca mistura.
  - banco novo (sem nada indexado) → adota a configuração.
- **`seinfra-corpus reindexar`** — **a aplicação segue no ar durante a reindexação** (decisão delegada pelo usuário: "o que for melhor"; escolhemos esta porque, com cotas gratuitas, a reindexação pode levar dias, e a ferramenta é de uso diário):
  - os vetores novos são calculados numa **cópia ao lado** (colunas ou tabelas-sombra com a dimensão do modelo novo); a aplicação continua buscando com o modelo antigo, sem saber da cópia;
  - recalcula o acervo (com o cache em disco por modelo que já existe, `corpus/_embeddings/<modelo>/`) e as páginas dos processos enviados (a partir do texto já gravado, sem refazer OCR); processos que chegam durante a reindexação entram na cópia antes da troca;
  - **retomável**: se a cota acabar, roda de novo e continua de onde parou;
  - quando tudo está calculado, **troca de uma vez** (uma transação): a cópia vira a principal, o índice certo fica no lugar (HNSW até 2.000 dimensões; acima, sem índice e busca exata) e a linha de configuração passa a dizer o modelo novo. A partir daí, a aplicação precisa ser reiniciada com a configuração nova (a antiga deixa de subir, com a mensagem de modelo diferente);
  - **desistir** no meio: `seinfra-corpus reindexar --cancelar` apaga a cópia; nada muda para a aplicação.
- Enquanto não houver troca, a aplicação com a configuração nova não sobe (modelo diferente do indexado), e a com a configuração antiga funciona normalmente.
- Falha do embedding da pergunta continua caindo na busca só textual, com o aviso atual. **Não existe reserva de embeddings** (outro modelo daria vetores incomparáveis).

### Documentação (nossa)

- `backend/.env.example` com o bloco do OmniRoute.
- Uma página curta `docs/omniroute.md`: como apontar o app (Compose: serviço `omniroute` na mesma rede), quais variáveis, como reindexar, e as recomendações: desligar os provedores "por cookie do navegador" e o modo "stealth" do OmniRoute (para um órgão público), preferir combos com modelos que chamam ferramentas bem, e considerar `STRICT_ZERO_COST` se a intenção for só gratuito.

## Pronto quando

1. Testes sem rede (clientes falsos) cobrindo configuração, adaptador, OCR, embeddings, a checagem de modelo/dimensão ao subir e a reindexação (com o Postgres de teste, inclusive dimensão acima de 2.000).
2. Testes ao vivo opcionais (`SEINFRA_TESTE_VIVO=1`) contra um OmniRoute no ar: uma resposta com ferramenta, uma página de OCR e um lote de embeddings.
3. Reindexação real do acervo com o modelo escolhido e `seinfra-corpus avaliar` (acerto da busca, recall@k) comparado com a marca do Gemini.
4. Pergunta de ponta a ponta sobre o art. 125 da Lei 14.133 com `completa: true` e citação.
5. `seinfra-admin avaliar-agente` com `SEINFRA_PROVEDOR_RESERVA=nenhum`, comparado com a marca do Gemini (90% de acerto de citação; `com_aviso_nao_verificada == 0`). Só depois disso o OmniRoute vira o padrão em produção — decisão do usuário, fora deste trabalho.

Os itens 2–5 dependem de um OmniRoute acessível a partir do ambiente de desenvolvimento (endereço público via Caddy, host liberado e chave como segredo de rede, `Authorization: Bearer`). Sem isso, ficam registrados como pendentes, sem bloquear o código.

## Decisões menores fixadas na revisão (nossas)

- Banco já existente com vetores e sem a linha de configuração da busca é tratado como `gemini-embedding-001`/768.
- Os prefixos de documento e de pergunta e o pedido de dimensão fazem parte da identidade dos embeddings (linha de configuração e chave do cache em disco).
- Páginas de processos nunca vão para o cache `corpus/_embeddings` (que está no git).
- O modelo que escreveu o sumário das peças também é registrado.
- Todo comando que grava ou busca vetores faz a mesma checagem de modelo/dimensão (`indexar`, `buscar`, `avaliar`, `avaliar-agente`), não só a aplicação web.
- `admin_cli` e `web/app.py` deixam de montar o `GeminiEmbedder` direto e usam o embedder configurado.

## Deixado a quem constrói

- O mecanismo exato de coluna e índice com dimensão variável no pgvector (coluna sem dimensão + índice por expressão, ou `ALTER COLUMN TYPE` na reindexação), desde que o comportamento acima valha e o banco novo suba sem passo manual.
- Tamanho dos lotes de embeddings e como tratar 429 durante a reindexação (parar e salvar o que já foi feito, como o `indexar` atual faz com a cota do Gemini).
- A instrução de transcrição do OCR: reaproveitar a dos OCRs atuais.
- Onde guardar a linha de configuração da busca (tabela nova ou existente).
