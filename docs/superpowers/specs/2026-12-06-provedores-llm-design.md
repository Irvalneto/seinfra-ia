# Gemini e Claude configuráveis — Documento de Design (Plano 5)

Data: 2026-12-06 · Status: rascunho para aprovação · Spec-mãe: `2026-11-28-ia-controle-interno-seinfra-design.md`

## 1. Intenção e porquê

Hoje a IA do Controle Interno depende só do Google Gemini: nas respostas às
perguntas, no OCR das páginas escaneadas e nos embeddings da busca. No teste ao
vivo do Plano 4, o modelo principal do Gemini ficou sobrecarregado e a resposta
não saiu. O usuário decidiu que **Gemini e Claude (Anthropic) devem ser
configuráveis**, sem precisar mudar código para trocar, e que um possa servir de
reserva ao outro.

Sucesso: o administrador escolhe, só pela configuração, quem responde às
perguntas e quem faz o OCR; quando o escolhido está sobrecarregado ou sem cota,
a resposta sai pelo outro provedor, com aviso visível, em vez de falhar.

## 2. Objetivos, não-objetivos e anti-objetivos

**Objetivos**
- Provedor da conversa (agente) configurável: `gemini` ou `claude`.
- Provedor do OCR configurável: `gemini`, `claude` ou `tesseract`.
- Reserva entre provedores: com as duas chaves presentes, sobrecarga/cota do
  principal leva a resposta ao outro provedor, com o aviso "modelo reserva"
  (já existente) dizendo qual atendeu.
- Mesmo comportamento observável para o usuário com qualquer provedor:
  streaming, etapas, citações verificadas, avisos, minutas DOCX.
- Medir a qualidade do Claude no gabarito existente (`seinfra-admin avaliar-agente`)
  antes de recomendá-lo como principal.

**Não-objetivos**
- Trocar os embeddings da busca: a Anthropic não oferece serviço de embeddings;
  a busca continua no Gemini (`gemini-embedding-001`, 768 dimensões) e a chave do
  Gemini continua obrigatória.
- Roteamento por tipo de pedido (Claude para parecer, Gemini para consulta) —
  possível depois (opção C), não nesta etapa.
- Implantação (Docker Compose, Caddy, VM): fica para o Plano 6.
- Mudanças na interface: nenhuma tela nova; o aviso de reserva já existe.

**Anti-objetivos (seria fracasso mesmo funcionando)**
- Respostas do Claude com citações menos verificáveis que as do Gemini (a
  verificação determinística de citações é a mesma para os dois e não pode ser
  afrouxada).
- Reserva que esconde do usuário que outro provedor respondeu.
- Chave de API em código, git, log ou mensagem de erro.
- Gastar dinheiro de API sem o usuário saber (avaliação com modelo real só com
  aprovação).

## 3. Restrições

- Backend Python/FastAPI existente; SDK oficial `anthropic` para Python, nunca
  shims compatíveis com outros provedores.
- A camada `ModeloLLM` (`backend/seinfra/agente/llm.py`) é o ponto de extensão.
  O harness, as ferramentas e a verificação de citações não mudam de contrato.
  O laço do agente (`Agente.responder`) muda só no necessário: recomeçar a
  pergunta no provedor reserva (5.3) e passar o esforço da rodada (5.2).
- Ambiente de desenvolvimento: as chaves chegam pelo proxy da sessão
  (`GEMINI_API_KEY=via-proxy`); a da Anthropic seguirá o mesmo caminho (segredo
  de rede do ambiente), nunca colada no chat.
- Processos enviados contêm dados pessoais de terceiros: o texto vai ao provedor
  escolhido do mesmo modo que hoje vai ao Gemini; nada é gravado em log.
- Testes sem rede: provedores falsos nos testes unitários; testes com modelo
  real só marcados e opcionais.

## 4. Abordagens consideradas

- **A. Provedor por função, com o outro como reserva** (escolhida pelo usuário):
  conversa e OCR configuráveis separadamente; com as duas chaves, o outro
  provedor é a reserva. Ataca a sobrecarga vista no teste ao vivo e não fecha a
  porta para a C.
- **B. Uma chave que troca tudo:** mais simples, mas a reserva continua dentro
  do mesmo provedor e a sobrecarga do escolhido ainda derruba a resposta.
- **C. Provedor por tipo de pedido:** útil quando houver dados de qualidade e
  custo de cada um; alcançável a partir da A.

## 5. Como funciona (decidido)

### 5.1 Configuração (variáveis de ambiente, como as demais)
- `SEINFRA_PROVEDOR` = `gemini` (padrão, mantém o comportamento atual) | `claude`.
- `SEINFRA_PROVEDOR_RESERVA` = `gemini` | `claude` | `nenhum`. Padrão: o outro
  provedor se a chave dele existir; senão o modelo reserva do mesmo provedor
  (comportamento atual do Gemini). A reserva vale só para a conversa; o OCR
  tem a sua própria (5.4).
- **Ordem da reserva (chamada do construtor):** com outro provedor disponível, a
  ordem é principal → outro provedor; o modelo reserva do mesmo provedor
  (`gemini-3.5-flash-lite`) só entra quando não há outro provedor. Uma camada só
  de reserva, um aviso só por resposta, e a espera antes da troca não se soma.
- **Chave "presente":** qualquer valor não vazio conta, inclusive o marcador
  `via-proxy` usado no desenvolvimento (a chave real vem do proxy da sessão).
- `ANTHROPIC_API_KEY` (segredo; só no arquivo de configuração do servidor).
- `SEINFRA_CLAUDE_CHAT_MODEL` e `SEINFRA_CLAUDE_PARECER_MODEL`: padrão
  `claude-opus-5-5` nos dois.
- `SEINFRA_CLAUDE_ESFORCO_CONSULTA` (padrão `low`), `SEINFRA_CLAUDE_ESFORCO_ANALISE`
  (padrão `medium`) e `SEINFRA_CLAUDE_ESFORCO_PARECER` (padrão `high`):
  profundidade de raciocínio; é o controle de custo do Claude (trocar para
  `claude-sonnet-5-5` é só configuração). Mapeamento dos modos (chamada do
  construtor): consulta e sem modo → consulta; análise e sumário das peças →
  análise; parecer, checklist e nota técnica (os `MODOS_PARECER` atuais) → parecer.
- `SEINFRA_OCR` passa a aceitar `claude` além de `gemini` e `tesseract`;
  `SEINFRA_CLAUDE_OCR_MODEL` (padrão `claude-opus-5-5`).
- Na subida, a aplicação recusa iniciar com mensagem clara se o provedor
  escolhido não tiver chave.

### 5.2 Adaptador Claude da camada `ModeloLLM`
- Nova classe `ClaudeLLM` com o mesmo `gerar(sistema, turnos, ferramentas, modelo)`
  e os mesmos eventos (`TextoParcial`, `PedidoFerramenta`, `AvisoModelo`, `FimModelo`).
- Messages API com streaming e laço de ferramentas manual (o agente já é dono do
  laço; não usar Managed Agents nem Tool Runner).
- Declarações de ferramentas convertidas do formato atual para `input_schema`.
- Raciocínio adaptativo (o Opus 5.5 não permite desligá-lo); esforço por modo
  conforme 5.1; o texto do raciocínio não é mostrado. `gerar` ganha um parâmetro
  opcional de esforço (`"consulta" | "analise" | "parecer"`), que o agente e o
  sumário das peças passam; o adaptador Gemini o ignora.
- Dentro de uma mesma pergunta, os blocos devolvidos pelo Claude (inclusive os
  de raciocínio) voltam intactos na rodada seguinte — o `Turno` do modelo passa a
  guardar o conteúdo bruto do provedor, como hoje `ChamadaFerramenta.bruto`
  guarda a parte do Gemini.
- Tradução de finais e erros para as mesmas mensagens em português:
  `max_tokens` → aviso de resposta truncada; `refusal` → erro "o modelo recusou",
  sem detalhes internos; 429/529/5xx/tempo esgotado → `ErroModelo(sobrecarga=True)`;
  demais → erro definitivo. Textos de aviso deixam de citar "Gemini" e passam a
  citar o provedor que atendeu.
- Tempo-limite igual ao do Gemini (`SEINFRA_GEMINI_TIMEOUT_S` vira
  `SEINFRA_LLM_TIMEOUT_S`, mantendo o nome antigo como alternativa).

### 5.3 Reserva entre provedores
- **Granularidade (chamada do construtor):** a troca de provedor acontece por
  pergunta, não por rodada, e mora em `Agente.responder`. Se o principal falhar
  por sobrecarga, em qualquer rodada, **antes de qualquer texto da resposta
  chegar ao usuário**, a pergunta recomeça do início no provedor reserva. As
  etapas de ferramenta já mostradas não contam como "mostrado": na tela elas são
  uma linha de estado que só muda de texto, então repetir não aparece duplicado.
- Ao recomeçar, o contexto das ferramentas volta ao zero: dispositivos e páginas
  lidos e minutas geradas na tentativa anterior são descartados, para a
  verificação de citações só considerar o que a tentativa que respondeu leu e
  para nenhuma minuta sair duplicada.
- Isso evita traduzir histórico com raciocínio e assinaturas de um provedor para
  o outro. Custo: ferramentas locais (busca, leitura) rodam de novo — barato.
- Falha depois de texto já mostrado não troca de provedor: vale o comportamento
  atual (parcial visível + erro + "Tentar de novo").
- O aviso mostrado diz o provedor e o modelo que atenderam.

### 5.4 OCR pelo Claude
- `ClaudeOcr` com o mesmo `PROMPT_OCR`, enviando a página como imagem PNG.
- O OCR **não** usa a reserva da conversa: o Claude só faz OCR se
  `SEINFRA_OCR=claude` for escolhido de propósito. Motivo: com o Opus, um processo
  de 2.000 páginas escaneadas custa da ordem de dezenas de dólares; cair nele sem
  ninguém saber contraria o anti-objetivo de gasto invisível. A reserva do OCR
  continua sendo o Tesseract local, para qualquer principal.
- Cota esgotada (429) passa o resto do documento ao Tesseract, como hoje.
  Sobrecarga momentânea (529, 5xx, tempo esgotado) passa só aquela página.
- Nova origem de página `ocr_claude`: o `CHECK` da tabela `paginas_documento`
  ganha esse valor (migração idempotente no `schema.sql`).

### 5.5 Pontos que continuam no Gemini
- Embeddings (busca do acervo e das páginas dos processos) e o comando de
  indexação do acervo.
- O processador de documentos usa o provedor da conversa para o sumário das peças.

### 5.6 Qualidade
- Rodar o gabarito de perguntas (`avaliar-agente`) com o Claude e comparar com a
  marca do Gemini (acerto de citação de 90%). Isso gasta crédito real nas duas
  APIs: só com aprovação do usuário, informando o custo estimado antes.
- Se o harness precisar de ajuste para o Claude, o ajuste vai no próprio harness
  (arquivos), sem ramificar o código por provedor.

## 6. Calls do construtor (decididos por mim — o usuário pode corrigir)
- Padrão continua Gemini, para nada mudar em quem já usa sem configurar.
- Modelo Claude padrão: `claude-opus-5-5` em todos os usos; custo controlado por
  esforço por modo (consulta `low`, parecer `high`).
- Troca de provedor por pergunta (5.3), não por rodada; recomeço limpo do
  contexto das ferramentas; etapas já mostradas não impedem a troca.
- Ordem da reserva: principal → outro provedor; o modelo reserva do mesmo
  provedor só quando não há outro.
- Esforço: consulta `low`, análise e sumário `medium`, parecer/checklist/nota
  técnica `high`.
- OCR pelo Claude só por escolha explícita; a reserva do OCR continua o Tesseract.
- Avaliação de qualidade com modelo real só com aprovação.

## 7. Deixado ao construtor
- Estrutura interna do adaptador, nomes privados, forma dos testes.
- Repetições automáticas: usar as do SDK da Anthropic onde bastarem, mantendo o
  comportamento atual de 2 repetições antes de cair para a reserva.

## 8. Pendências de entrada
- Chave da Anthropic (conta no Claude Console, cobrança à parte da assinatura do
  Claude) — entra como segredo de rede do ambiente para os testes ao vivo e no
  arquivo de configuração do servidor no Plano 6.
