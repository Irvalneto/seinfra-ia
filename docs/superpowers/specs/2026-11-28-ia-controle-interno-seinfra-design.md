# IA do Controle Interno da SEINFRA/Belém — Documento de Design

Data: 2026-11-28 · Status: pronto para aprovação

## 1. Intenção e porquê

A Secretaria Municipal de Obras e Infraestrutura (SEINFRA) de Belém/PA tem uma
unidade de Controle Interno que precisa verificar, todos os dias, se licitações,
contratos, medições, aditivos e pagamentos de obras e serviços de engenharia
cumprem a legislação federal, a do Pará, a do município e, principalmente, as
Instruções Normativas e Resoluções do Tribunal de Contas dos Municípios do Pará (TCM-PA).

Essas normas estão espalhadas em PDFs, sites e diários oficiais. O objetivo é
uma IA que tenha esse acervo como **fonte de consulta direta** (convertido em
Markdown) e que ajude a equipe a:

1. **Consultar**: responder perguntas citando norma e artigo exatos.
2. **Analisar**: receber um documento ou processo (medição, aditivo, edital,
   contrato, apostilamento, nota de empenho…) e apontar conformidades e não
   conformidades **textuais/documentais** com base nas normas (v1). Conferência
   de números (limites de aditivo, BDI, quantitativos, preços SINAPI/SICRO,
   planilhas Excel) fica para a **v2**.
3. **Produzir**: redigir pareceres, checklists e notas técnicas de controle
   interno, prontos para revisão humana.

Motor: **Google Gemini**. Acesso: **pela internet, com login**.

## 2. Objetivos, não-objetivos e anti-objetivos

**Objetivos**
- Toda afirmação normativa vem com citação verificável (norma + artigo/inciso),
  com link para o trecho no acervo.
- Acervo enxuto: apenas normas indispensáveis à SEINFRA (lista na seção 5).
- Fácil de atualizar quando o TCM-PA publicar nova IN (adicionar um `.md` e reindexar).
- Comportamento da IA definido em arquivos editáveis, no formato de harness do
  Harness² (system prompt, guardrails, memória, skills), sem mexer em código.
- Interface profissional feita com a skill **designer-senior** do usuário.

**Não-objetivos (v1)**
- Não substitui o parecer do servidor: é ferramenta de apoio.
- (v1) Não confere cálculos, planilhas nem preços de referência — isso é v2.
- Não integra com sistemas do TCM-PA (Mural, GEO-Obras, e-Contas) nem com
  sistemas da Prefeitura; apenas os conhece como assunto.
- Não usa o framework Harness² como runtime (ele é ferramenta de pesquisa
  para benchmarks); usamos somente o seu **formato** de componentes.
- Não cobre o acervo inteiro do repositório `ctresb/leis`.

**Anti-objetivos (seria fracasso mesmo "funcionando")**
- Inventar artigo, número de norma ou prazo (alucinação jurídica).
- Citar norma revogada como vigente sem avisar (ex.: Lei 8.666/93 fora dos
  contratos antigos).
- Vazamento de documentos de processos entre usuários ou para fora.
- Respostas genéricas de "IA de internet" que ignoram as regras do TCM-PA.

## 3. Restrições

- Português do Brasil em toda a interface e nas respostas.
- Gemini via API paga (Google AI Studio / Gemini API) — dados não usados para
  treino. Modelos configuráveis por variável de ambiente.
- O site antigo `tcm.pa.gov.br` tem bloqueio antirrobô; **não** será contornado.
  Fontes do TCM-PA: `tcmpa.tc.br` (listagem de INs + PDFs) e o Diário Oficial
  eletrônico `tcm.ioepa.com.br` (para normas de 2022 em diante).
- Sites da Prefeitura de Belém não respondem fora do Brasil: as normas
  municipais serão fornecidas pelo usuário em PDF.
- Firecrawl não é necessário: o pipeline baixa PDFs/HTML e converte localmente.
  Se o usuário fornecer chave do Firecrawl, pode ser usado como alternativa
  para páginas HTML.
- Documentos enviados contêm dados de processos públicos e eventualmente
  dados pessoais (LGPD): retenção limitada. Não há exigência de os dados
  ficarem no Brasil, e o processamento pelo Gemini (Google) foi aceito.
- **Processos enviados:** PDFs mistos — parte nativamente digital, parte
  escaneada (por empresas contratadas). Tamanho típico ~100 páginas;
  apostilamentos ~12; licitações podem passar de **1.000 páginas**.
- **Uso:** uma única pessoa (v1). Custo deve ser compatível com isso.

## 4. Abordagens consideradas

| | Abordagem | Trade-off |
|---|---|---|
| **A (escolhida)** | Backend próprio com índice por artigo e busca híbrida (palavra-chave + embeddings Gemini), harness em arquivos, frontend Next.js | Mais trabalho; máxima precisão de citação e controle |
| B | File Search gerenciado do Gemini | Mais rápido de fazer; menos controle de citação/chunking, mais dependência |
| C | Contexto longo sem busca | Simples; caro e lento por pergunta; acervo (~1M tokens) não cabe inteiro |

**Escolha do usuário: A**, porque num parecer de controle interno errar o
artigo é caro, e a busca por palavra exata ("art. 125 da 14.133") é essencial.

## 5. Acervo normativo (aprovado pelo usuário)

Cada norma vira um arquivo Markdown com frontmatter padronizado (seção 6.1).

**TCM-PA (baixar do `tcmpa.tc.br` / DOE `tcm.ioepa.com.br` e converter)**
- LC Estadual 109/2016 — Lei Orgânica do TCM-PA (já no repo `ctresb/leis`)
- Ato 23/2020 — Regimento Interno (+ alterações, ex.: Ato 25/2021)
- IN 05/2025 — Sistema de Controle Interno municipal (+ IN 10/2025, que altera)
- IN 22/2021 — Mural de Licitações (obras/engenharia via GEO-Obras)
- Resolução Administrativa 40/2017 — GEO-Obras
- Resoluções 11.535/2014, 11.832/2015 e 43/2017 — Mural (Anexo III: documentos mínimos)
- IN 02/2019 + IN 19/2020 — remessas eletrônicas e prestações de contas
- IN 01/2020 — inadimplência de remessas
- IN 11/2021 — Portais de Transparência
- IN 06/2025 — emendas parlamentares impositivas (capítulo de controle interno)

**Federais e estaduais (do repo `ctresb/leis`, já em Markdown)**
- Constituição Federal de 1988; Constituição do Estado do Pará
- Lei 14.133/2021 — **texto integral do Planalto** (o repo só tem a publicação dos vetos derrubados)
- Lei 4.320/64; LC 101/2000 (LRF) + LC 131/2009
- Lei 8.429/92 (compilada, com a 14.230/21); Lei 12.846/13; Lei 12.527/11 (LAI)
- Decreto-Lei 4.657/42 (LINDB, com a 13.655/18)
- Decreto 7.983/2013 (orçamento de referência de obras — SINAPI/SICRO)
- Lei 5.194/66 + Lei 6.496/77 (ART); Lei 12.378/2010 (RRT/CAU)
- Lei 9.784/99 (processo administrativo, aplicação subsidiária)
- Lei 8.666/93 — marcada como **revogada; aplicável só a contratos firmados sob ela**

**Municipais (o usuário fornecerá os PDFs)**
- Lei Orgânica do Município de Belém
- Lei 8.496/2006 (Sistema de Controle Interno / AGM)
- Lei 9.538/2019 e a lei que criou a Controladoria-Geral do Município (CGM)
- Lei 10.143/2025 (competências da SEINFRA) e regimento/decreto de estrutura, se houver
- Decretos municipais da 14.133: 107.433, 107.634, 107.809–107.812,
  107.921–107.924, 108.266, 108.442, 108.646, 108.649 (2023) e 109.446/2024
- Manuais/checklists internos da CGM/SEINFRA, se existirem

**Fora do acervo:** LGPD, Estatuto da Pessoa com Deficiência.

## 6. Como funciona (decidido)

### 6.1 Pipeline do acervo (`corpus/`)
- Script de ingestão baixa (ou recebe) cada norma, converte PDF/HTML → Markdown
  e grava em `corpus/<esfera>/<orgao>/<arquivo>.md`.
- Frontmatter obrigatório: `titulo`, `tipo`, `numero`, `ano`, `orgao`
  (TCM-PA, União, Pará, Belém), `ementa`, `situacao` (vigente / revogada /
  parcialmente revogada), `nota_vigencia` (texto livre, ex. regra da 8.666),
  `fonte_url`, `baixado_em`, `sha256` do arquivo original.
- Os PDFs originais ficam guardados ao lado (`_originais/`) para auditoria.
- Uma lista-mestra (`corpus/manifesto.yaml`) declara quais normas compõem o acervo.
- Revisão humana: cada conversão gera um relatório (nº de artigos detectados,
  páginas sem texto/OCR) para o usuário conferir antes de entrar no índice.

### 6.2 Índice e busca
- Cada norma é dividida por **dispositivo** (artigo, com seus parágrafos,
  incisos e alíneas; anexos divididos por seção). Cada pedaço guarda
  norma, artigo, caminho hierárquico (Título/Capítulo/Seção) e texto.
- Banco: PostgreSQL com `pgvector` (embeddings Gemini) e busca textual em
  português (`tsvector`). Resultado combina as duas (fusão por ranking).
- Atalho determinístico: referências explícitas ("art. 125 da Lei 14.133",
  "IN 22/2021") são resolvidas direto, sem busca semântica.

### 6.3 Harness (comportamento da IA em arquivos — formato Harness²)
```
harness/
  harness.yaml            # manifesto: componentes e ordem de composição
  systemprompt.md         # papel: assistente do Controle Interno da SEINFRA
  guardrails.md           # regras sempre ativas (ver abaixo)
  LongTermMEMORY.md       # fatos duráveis: estrutura da SEINFRA, sistemas do TCM-PA, glossário
  tool_guidance.md        # como e quando usar cada ferramenta
  skills/
    consulta-normativa/SKILL.md
    analise-documento/SKILL.md     # medição, aditivo, edital, contrato…
    parecer-controle-interno/SKILL.md
    checklist/SKILL.md
    nota-tecnica/SKILL.md
```
O backend lê esses arquivos e monta o prompt do Gemini; trocar um texto não
exige deploy de código (apenas reinício).

**Guardrails mínimos**
- Só afirmar regra normativa com citação vinda das ferramentas; se não achar,
  dizer que não encontrou no acervo.
- Avisar quando citar norma revogada ou com vigência condicionada.
- Sempre terminar pareceres/notas com aviso de que é minuta para revisão do servidor.
- Nunca inventar números de norma, artigos, prazos ou valores.

### 6.4 Ferramentas do agente (function calling do Gemini)
- `buscar_normas(consulta, filtros?)` → trechos com citação.
- `ler_dispositivo(norma, artigo)` → texto integral do artigo.
- `listar_normas(filtros?)` → o que existe no acervo e a situação de cada uma.
- `buscar_no_processo(id, consulta)` → páginas relevantes do processo enviado.
- `ler_documento_enviado(id, paginas)` → texto de um intervalo de páginas.
- `gerar_documento(tipo, conteudo)` → exporta parecer/checklist/nota em DOCX.

O modelo escolhe a skill pelo pedido do usuário; a interface também oferece
atalhos explícitos ("Analisar documento", "Gerar parecer", "Gerar checklist").

### 6.5 Processamento dos processos enviados
- Ao enviar, o PDF é dividido em páginas. Páginas com texto nativo usam esse
  texto; páginas escaneadas (sem texto ou texto ilegível) passam por OCR com
  o próprio Gemini (leitura de imagem/PDF), em lotes.
- O texto fica guardado **por página** e indexado (mesma busca híbrida do
  acervo), para que processos de 1.000+ páginas não precisem caber inteiros
  no contexto: o agente busca e lê só as páginas relevantes e cita
  "fls./pág. N" do processo.
- Processamento assíncrono com barra de progresso; o usuário pode
  conversar sobre as páginas já processadas.
- Primeira etapa de toda análise: o agente monta um **sumário do processo**
  (quais peças existem e em que páginas: termo, ART, publicação, parecer
  jurídico…), que serve de base para o checklist de conformidade.

### 6.6 Aplicação
- **Backend**: Python (FastAPI) — agente, harness, ferramentas, ingestão e API.
- **Frontend**: Next.js, desenhado com a skill **designer-senior** do usuário.
- **Telas**: login; chat com histórico de conversas; painel lateral de
  citações (clicar abre o artigo no acervo); envio de documentos (PDF/DOCX);
  navegador do acervo; área de administração (usuários e normas).
- **Respostas** em streaming, com citações clicáveis.

### 6.7 Login e acesso
- Acesso pela internet, com login (e-mail + senha com hash forte, sessão com
  expiração, limite de tentativas). Sem cadastro aberto.
- v1: **um único usuário**, que é também o administrador (acervo, reindexação).
  O modelo de dados já guarda o dono de cada conversa/documento, para permitir
  mais usuários no futuro sem refazer.
- Registro de auditoria: quando, qual ação, quais normas foram citadas.

### 6.8 Qualidade
- Conjunto de **perguntas-gabarito** (~30, montado com o usuário) com a
  citação esperada; rodado a cada mudança no harness ou no acervo para medir
  acerto de citação. Opcionalmente, mais tarde, usar o Harness² para refinar
  o harness com base nesse conjunto.

## 7. Calls do construtor (decididos por mim — o usuário pode corrigir)
- Backend Python/FastAPI + frontend Next.js, PostgreSQL + pgvector.
- Modelos padrão: um Gemini "Pro" para análise/pareceres e um "Flash" para
  consultas rápidas; embeddings `gemini-embedding-*` — todos por variável de ambiente.
- Documentos enviados guardados por 90 dias e depois apagados (configurável).
- Exportação em DOCX.
- Repositório novo `seinfra-ia` no GitHub do usuário.
- **Vigência (v1):** texto consolidado vigente, preservando as anotações
  "redação dada pela Lei X / revogado pela Lei Y" em cada dispositivo (os
  textos do repo e do Planalto já trazem isso) + `situacao`/`nota_vigencia`
  por norma. Sem versionamento por data ("qual regra valia em 2022") na v1;
  quando a pergunta depender da data, a IA avisa e cita a nota de vigência.
- **Formato do harness:** mesmo layout de arquivos do Harness²
  (`harness.yaml` com `components` e `compose_order`, `systemprompt.md`,
  `guardrails.md`, `LongTermMEMORY.md`, `skills/<nome>/SKILL.md`,
  `tool_descriptions/tool_guidance.md`), com loader próprio. Compatibilidade
  total com o runtime do Harness² (que depende do OpenCode) não é exigida.
- **Manutenção:** o administrador envia uma nova norma em PDF pela tela de
  admin, confere o relatório de conversão e aprova a entrada no índice.
  Edição do harness (prompts/skills) é feita por desenvolvedor via git.
- **Retenção:** conversas ficam até o usuário apagar; documentos enviados
  apagados após 90 dias (configurável) — a conversa permanece, o anexo some.
  Logs de auditoria sem o texto das perguntas.
- **Hospedagem:** uma VM pequena (ex.: Google Cloud Compute Engine) com
  Docker Compose — PostgreSQL+pgvector, backend, frontend e proxy HTTPS
  (Caddy) — barato e suficiente para um usuário. Região livre.
- **Modelos de documento:** sem modelo oficial informado; a v1 usa um layout
  próprio e sóbrio (cabeçalho SEINFRA/Controle Interno, numeração, campo de
  assinatura). Se a CGM/SEINFRA tiver modelos, eles passam a ser o template DOCX.

## 8. Deixado ao construtor
- Bibliotecas de conversão PDF→Markdown e de OCR; heurística de divisão por artigo.
- Estrutura de pastas do código, ORM, migrações, testes.
- Detalhes de UI dentro das diretrizes da skill designer-senior.
- Formato exato do frontmatter além dos campos obrigatórios.

## 9. Pendências de entrada (não bloqueiam o início)
- Domínio (pode começar com o endereço da VM).
- Envio da skill designer-senior (via GitHub ou Remote Control).
- PDFs das normas municipais.
- Chave da API Gemini (formulário seguro).
