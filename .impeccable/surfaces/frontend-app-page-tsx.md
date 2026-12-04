---
version: 1
slug: "frontend-app-page-tsx"
primary_target: "frontend/app/page.tsx"
related_targets: []
---

# Surface brief — Consulta (tela principal)

Scope: tela principal do app web (chat de consulta com histórico, painel do artigo citado, envio de processo, modos Consulta/Análise/Parecer). Visitor mode: Operate. Build path: code-led (sem geração de imagem nesta sessão).

Audience and job: servidor(a) do Controle Interno da SEINFRA, no computador do trabalho, várias consultas rápidas por dia sobre normas; às vezes sessões longas analisando um processo anexado.

Success (confirmed by user): citação à vista (norma + artigo ao lado da resposta, texto do artigo a um clique sem sair da conversa); avisos impossíveis de ignorar (citação não verificada, vigência, modelo reserva); a resposta parece documento oficial, não balão de chat.
Must not feel: chatbot genérico; informal (cores alegres, emoji); pesado/burocrático (cinza, apertado, difícil de ler o dia todo).

Unresolved: identidade oficial (brasão/cores) não fornecida — não inventar; usar só o nome "Controle Interno · SEINFRA".

## Direction contract

THESIS: a resposta é uma página de texto compilado — o servidor lê como lê a lei no dia a dia: parágrafos de corpo legível, citação como remissão no fluxo do texto, notas de redação e avisos como anotações à margem. Recusa o arranjo-padrão de chat (balões, avatares, bolhas alternadas, chips soltos).
OWN-WORLD: papel branco quente, tinta preta-azulada, um azul institucional de remissão como único acento; riscado para texto revogado; faixa de nota (âmbar claro com fio à esquerda) para avisos. Tipografia de texto para o corpo das respostas, sans de trabalho para a interface. Fios finos de 1px separando blocos, sem sombras nem cartões flutuantes.
STORY: o usuário pergunta, vê a resposta se compor como texto normativo, percebe de onde vem cada afirmação, abre o artigo ao lado, confere avisos, segue perguntando ou anexa o processo.
FIRST VIEWPORT: barra superior fina com "Controle Interno · SEINFRA"; coluna esquerda estreita de conversas; coluna central de leitura (~68ch) com a conversa como sequência de pergunta (linha de título) e resposta (corpo de texto); à direita, painel do dispositivo citado (rótulo, norma, situação de vigência, texto do artigo, link da fonte); compositor fixo no pé da coluna central com seletor de modo e botão de anexar processo — a ação primária é escrever a pergunta.
FORM: texto compilado de legislação (página de lei com remissões e notas), posição 1 da minha lista ordenada; roll seed key ba20edbf (atribuída a posição 3, prancha técnica; usuário escolheu a pick).
FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance
