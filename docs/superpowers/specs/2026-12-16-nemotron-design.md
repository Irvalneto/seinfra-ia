# Nemotron 3 Ultra como motor da conversa (avaliação): design curto

Data: 2026-12-16. Aprovado pelo usuário na conversa ("para avaliar primeiro, pode seguir assim").

## Intenção e porquê

Ter um terceiro motor para as perguntas, o NVIDIA Nemotron 3 Ultra, ao lado do Gemini e do Claude, escolhido só por configuração. **Primeiro para avaliar** se ele dá conta do trabalho (citações certas, nada sem verificação) a custo baixo ou nulo. A leitura de que o motivo é custo (créditos do Claude e cota do Gemini) é nossa: o usuário não a contestou.

## Objetivos

- `SEINFRA_PROVEDOR=nemotron` faz o Nemotron responder às perguntas, com as mesmas ferramentas e o mesmo agente.
- Uso pela API gratuita da NVIDIA (`build.nvidia.com`, endereço `https://integrate.api.nvidia.com/v1`, formato Chat Completions da OpenAI).
- Medir com `seinfra-admin avaliar-agente` e comparar com a marca do Gemini (90% de acerto de citação; `com_aviso_nao_verificada == 0`).

## Não objetivos

- Uso em produção pelos usuários da SEINFRA. A camada gratuita é para testes e tem limite de pedidos por minuto. Se a avaliação for boa, a produção é uma decisão nova (serviço pago no mesmo formato, outros termos de uso dos dados).
- Embeddings e OCR: continuam como estão (Gemini/Tesseract/Claude). O Nemotron 3 Ultra só lê texto, e trocar embeddings exigiria reindexar o acervo (dimensão fixa 768).
- Servidor próprio do modelo (exige no mínimo 8×H100).

## Antiobjetivos

- Mudar o comportamento de quem não configura nada: o padrão continua Gemini.
- Ajustes de prompt "por provedor" no código: se a avaliação mostrar problemas, os ajustes vão no harness (arquivos), como no Plano 5.
- Chave da NVIDIA no código, no git, em log ou em mensagem ao usuário.

## Restrições

- O protocolo `ModeloLLM.gerar` (`backend/seinfra/agente/llm.py`) não muda; o novo adaptador o implementa.
- As regras de segurança do Claude valem igual: ferramenta com argumentos malformados ou cortados nunca roda; mensagens de erro fixas em português, sem detalhes da API.
- A chave do Gemini continua obrigatória (embeddings). Sem ela no ambiente, o acervo fica vazio e a pergunta de ponta a ponta e a avaliação não têm como citar.

## Abordagens consideradas

1. **Adaptador genérico no formato OpenAI (escolhida).** Cliente oficial `openai` apontando para o endereço configurado. Serve à NVIDIA hoje e, trocando só o endereço, ao OpenRouter ou a um serviço pago depois. Custo: um pacote novo (`openai`) e as diferenças de cada serviço (campos de raciocínio) tratadas com cuidado.
2. **SDK/integração própria da NVIDIA** (por exemplo, LangChain NVIDIA). Descartada: prende a um único serviço e traz uma camada a mais que o projeto não usa.
3. **Só via OpenRouter.** Descartada para agora: o usuário escolheu a API gratuita da NVIDIA; o caminho 1 cobre o OpenRouter depois sem código novo.

## Decisões de como fazer (todas aprovadas na conversa)

- **Configuração:** `SEINFRA_PROVEDOR` ganha `nemotron`; `SEINFRA_PROVEDOR_RESERVA` ganha `nemotron`. Chave em `NVIDIA_API_KEY`. Endereço `SEINFRA_NEMOTRON_BASE_URL` (padrão `https://integrate.api.nvidia.com/v1`) e modelo `SEINFRA_NEMOTRON_CHAT_MODEL` / `SEINFRA_NEMOTRON_PARECER_MODEL` (padrão: o identificador do Nemotron 3 Ultra no catálogo da NVIDIA, conferido ao vivo antes de fixar).
- **Chave:** segredo de rede do ambiente para `integrate.api.nvidia.com` (Authorization: Bearer), pedido pelo formulário seguro; o app usa `NVIDIA_API_KEY=via-proxy` no desenvolvimento.
- **Raciocínio:** desligado em consulta; ligado em análise e parecer. O texto do raciocínio nunca é mostrado.
- **Erros:** 429 (limite/cota), 5xx e tempo esgotado contam como sobrecarga e passam a pergunta para a reserva, antes de qualquer texto; demais erros viram mensagem fixa.
- **Reserva automática:** com o Nemotron principal, a reserva é o Gemini (chave sempre presente). Com Gemini ou Claude principais, a regra atual não muda (o Nemotron só é reserva se pedido explicitamente).
- **Rótulo** visível nos avisos: "Nemotron".
- **Pronto quando:** testes com cliente falso passam; teste ao vivo opcional (`SEINFRA_TESTE_VIVO=1`) passa; pergunta de ponta a ponta sobre o art. 125 da Lei 14.133 sai com `ferramenta`, `texto`, `citacoes`, `fim` `completa: true`; `avaliar-agente` roda e o resultado é comparado com a marca do Gemini.

## Deixado a quem constrói

- O nome exato do modelo e os campos de raciocínio do serviço da NVIDIA (`reasoning_content`, `chat_template_kwargs`/`enable_thinking` ou equivalente): conferir no serviço ao vivo e no SDK instalado antes de escrever.
- Como reconstruir o histórico (chamadas e respostas de ferramenta) no formato Chat Completions a partir de `Turno`, inclusive turnos produzidos por outro provedor.
- Limite de pedidos por minuto da camada gratuita durante a avaliação (espaçar perguntas, se preciso).
