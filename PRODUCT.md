# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack

Next.js (frontend), decidido no documento de design aprovado (`docs/superpowers/specs/2026-11-28-ia-controle-interno-seinfra-design.md` §6.6/§7), consumindo a API FastAPI já existente em `backend/` (rotas `/api/*`, sessão por cookie `seinfra_sessao`, respostas do chat em SSE). Deploy previsto: uma VM pequena com Docker Compose e proxy HTTPS (Caddy).

## Users

Uma única pessoa na v1: servidor(a) do Controle Interno da SEINFRA (Secretaria Municipal de Obras e Infraestrutura) de Belém/PA, especialista em controle de obras públicas, que também administra o sistema. Usa a ferramenta no computador do trabalho, em tela grande, ao longo do expediente. O celular é ocasional (consulta rápida), não o foco.

O trabalho: verificar se licitações, contratos, medições, aditivos e pagamentos de obras e serviços de engenharia cumprem a legislação federal, estadual, municipal e, principalmente, as Instruções Normativas e Resoluções do TCM-PA.

## Product Purpose

Assistente de IA com o acervo normativo da SEINFRA como fonte direta, para:

1. **Consultar** (tarefa mais frequente, várias vezes ao dia): perguntas sobre leis e INs, com resposta curta e citação exata de norma e artigo.
2. **Analisar** processos enviados (PDF digital ou escaneado, DOCX; de 12 a mais de 1.000 páginas), apontando conformidades e não conformidades textuais/documentais e citando as folhas.
3. **Produzir** minutas de parecer, checklist e nota técnica em DOCX, para revisão humana.

Sucesso: a pessoa confia na resposta porque cada afirmação normativa traz a citação verificável (norma + artigo, ou "fls. N" do processo) e porque a ferramenta avisa, de forma visível, quando algo não foi verificado.

## Positioning

Não é um chat genérico de IA: só responde com base num acervo enxuto e curado de normas indispensáveis à SEINFRA (TCM-PA, Lei 14.133, LRF, Lei 4.320, CF e outras), verifica de forma determinística cada citação contra o que foi de fato lido no acervo ou no processo, e sinaliza vigência (norma revogada, texto compilado). A resposta é ferramenta de apoio, nunca o parecer final.

## Operating Context

- Rotina de escritório: perguntas rápidas entre outras tarefas; sessões longas quando há um processo para analisar.
- Documentos do dia a dia: processos administrativos em PDF (peças: edital, contrato, ART/RRT, termo aditivo, medição, nota de empenho, apostilamento), numerados por folhas ("fls."), muitas vezes escaneados por empresas contratadas.
- Sistemas que o usuário conhece como assunto (sem integração): Mural de Licitações, GEO-Obras, e-Contas do TCM-PA.
- Saídas entram em processos oficiais como minuta de parecer (DOCX com cabeçalho "Prefeitura Municipal de Belém · SEINFRA · Controle Interno" e campo de assinatura).

## Capabilities and Constraints

Funcionalidades já existentes no backend (Planos 1–3):

- Login por e-mail e senha (sem cadastro aberto), sessão com expiração, limite de tentativas; auditoria sem o texto das perguntas.
- Conversas com histórico; respostas em streaming (SSE) com eventos de texto, ferramenta usada, citações, avisos e fim.
- Modos de resposta: consulta, análise, parecer.
- Citações de norma (norma, rótulo do artigo, situação/nota de vigência, link da fonte) e de folhas de processo (documento, página).
- Avisos visíveis: "citação não verificada no acervo", "página N citada sem ter sido lida", modelo reserva em uso, histórico cortado, vigência.
- Minutas DOCX para download (parecer, checklist, nota técnica), com aviso de minuta.
- Envio de processos (PDF/DOCX até 200 MB e 2.000 páginas) para uma conversa; status recebido/processando/pronto/parcial/erro/expirado; progresso por páginas; sumário das peças com folhas; reprocessar; apagar; retenção de 90 dias.
- Acervo: 30 normas indexadas; consulta e leitura de dispositivos por norma/artigo.

Restrições:

- Português do Brasil em toda a interface.
- Uma pessoa na v1; o modelo de dados já separa dono de conversa/documento.
- Respostas podem demorar (até ~2 min em análises) e o Gemini pode ficar sobrecarregado ou sem cota: a interface precisa mostrar espera, progresso e erros temporários com clareza.
- Fora do escopo da v1: conferência de números/planilhas (v2), integração com sistemas do TCM-PA ou da Prefeitura.

Em aberto (não decidido):

- Identidade visual: o usuário deixou a escolha para a etapa de direção visual. Não há brasão, manual de marca nem cores oficiais fornecidos; nada disso pode ser inventado.
- Telas de administração de normas (envio de nova norma e aprovação do relatório de conversão) previstas no spec; a API correspondente ainda não existe.

## Brand Commitments

Nome em uso: "Controle Interno · SEINFRA" (documentos gerados usam "Prefeitura Municipal de Belém · Secretaria Municipal de Obras e Infraestrutura – SEINFRA · Controle Interno"). Voz: técnica, precisa, sóbria, em português formal de administração pública; nunca promete o que não verificou.

## Evidence on Hand

- Acervo real: `corpus/` (30 normas em Markdown, manifesto, perguntas-gabarito).
- Avaliações reais: busca recall@8 = 1,00 (10/10); acerto de citação do agente 90% (`corpus/_relatorios/avaliacao-agente.md`).
- Ausentes (não fabricar): brasão/logotipo, cores oficiais, depoimentos, métricas de uso.

## Product Principles

1. Toda afirmação normativa mostra de onde veio; a citação é o produto, não um detalhe.
2. Incerteza é visível: aviso de citação não verificada, de vigência e de modelo reserva nunca fica escondido.
3. A consulta rápida é o caminho mais curto da tela principal; análise de processo e minuta vêm logo atrás, sem trocar de ferramenta.
4. A IA apoia; o servidor decide e assina.

## Accessibility & Inclusion

WCAG 2.2 AA como piso (contraste de texto, foco visível, navegação por teclado), pois é ferramenta de uso prolongado no expediente. Nenhuma necessidade específica do usuário foi informada além disso.
