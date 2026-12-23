---
name: Controle Interno · SEINFRA
description: Consulta às normas e análise de processos, com a resposta composta como texto compilado de legislação.
colors:
  papel: "#FBFAF7"
  papel-2: "#F3F1EB"
  tinta: "#1B2430"
  tinta-2: "#4F5966"
  fio: "#DDD8CE"
  remissao: "#1F4E99"
  nota-fundo: "#FBF1D6"
  nota-fio: "#B7791F"
  erro: "#B42318"
typography:
  display:
    fontFamily: "Source Serif 4 Variable, Source Serif 4, Georgia, serif"
    fontSize: "1.75rem"
    fontWeight: 600
    lineHeight: 1.2
    letterSpacing: "-0.015em"
  headline:
    fontFamily: "Source Serif 4 Variable, Source Serif 4, Georgia, serif"
    fontSize: "1.5rem"
    fontWeight: 600
    lineHeight: 1.2
    letterSpacing: "-0.015em"
  title:
    fontFamily: "Source Serif 4 Variable, Source Serif 4, Georgia, serif"
    fontSize: "1.25rem"
    fontWeight: 600
    lineHeight: 1.35
    letterSpacing: "-0.01em"
  body:
    fontFamily: "Source Serif 4 Variable, Source Serif 4, Georgia, serif"
    fontSize: "1.0625rem"
    fontWeight: 400
    lineHeight: 1.6
    fontFeature: "\"onum\", \"pnum\""
  body-ui:
    fontFamily: "system-ui, -apple-system, Segoe UI, Roboto, Helvetica Neue, Arial, sans-serif"
    fontSize: "0.9375rem"
    fontWeight: 400
    lineHeight: 1.5
    fontFeature: "\"tnum\""
  trilha:
    fontFamily: "Source Serif 4 Variable, Source Serif 4, Georgia, serif"
    fontSize: "0.9375rem"
    fontWeight: 400
    letterSpacing: "0.03em"
    fontFeature: "\"c2sc\", \"smcp\""
  label:
    fontFamily: "system-ui, -apple-system, Segoe UI, Roboto, Helvetica Neue, Arial, sans-serif"
    fontSize: "0.75rem"
    fontWeight: 600
    lineHeight: 1.5
  meta:
    fontFamily: "system-ui, -apple-system, Segoe UI, Roboto, Helvetica Neue, Arial, sans-serif"
    fontSize: "0.8125rem"
    fontWeight: 400
    lineHeight: 1.5
rounded:
  foco: "2px"
  sm: "3px"
  md: "4px"
  lg: "6px"
spacing:
  1: "4px"
  2: "8px"
  3: "12px"
  4: "16px"
  5: "20px"
  6: "24px"
  8: "32px"
  10: "40px"
  12: "48px"
components:
  button-primary:
    backgroundColor: "{colors.tinta}"
    textColor: "{colors.papel}"
    typography: "{typography.meta}"
    rounded: "{rounded.md}"
    padding: "0 12px"
    height: "32px"
  button-primary-form:
    backgroundColor: "{colors.tinta}"
    textColor: "{colors.papel}"
    rounded: "{rounded.md}"
    height: "42px"
  button-outline:
    backgroundColor: "{colors.papel}"
    textColor: "{colors.tinta}"
    typography: "{typography.meta}"
    rounded: "{rounded.md}"
    padding: "0 10px"
    height: "32px"
  button-danger:
    backgroundColor: "{colors.erro}"
    textColor: "{colors.papel}"
    rounded: "{rounded.md}"
    padding: "0 12px"
    height: "30px"
  button-text:
    textColor: "{colors.remissao}"
    typography: "{typography.meta}"
    padding: "4px"
  input-field:
    backgroundColor: "{colors.papel}"
    textColor: "{colors.tinta}"
    rounded: "{rounded.md}"
    padding: "0 12px"
    height: "42px"
  compositor:
    backgroundColor: "{colors.papel}"
    textColor: "{colors.tinta}"
    rounded: "{rounded.lg}"
    padding: "12px 14px 4px"
  nota:
    backgroundColor: "{colors.nota-fundo}"
    textColor: "{colors.tinta}"
    padding: "10px 14px 10px 12px"
  painel:
    backgroundColor: "{colors.papel-2}"
    textColor: "{colors.tinta}"
    padding: "20px 20px 48px"
    width: "380px"
  barra-superior:
    backgroundColor: "{colors.papel}"
    textColor: "{colors.tinta}"
    height: "48px"
    padding: "0 16px"
---

# Design System: Controle Interno · SEINFRA

## Overview

**Creative North Star: "O Texto Compilado"**

A interface é uma página de lei compilada, não um chat. O servidor lê a resposta como lê a legislação no expediente: parágrafos em corpo de texto serifado, a citação entra no fluxo como remissão sublinhada, e os avisos ficam à margem como notas de redação. A pergunta vira linha de título; a resposta vira texto normativo; o dispositivo citado abre ao lado, num painel em papel levemente mais escuro, com rótulo, norma, situação de vigência, trilha hierárquica e o texto do artigo.

O sistema é plano e sóbrio. Papel branco quente, tinta preta-azulada e um único azul institucional que significa sempre a mesma coisa: "isto leva a outro texto". A separação entre blocos é feita por fios de 1px e por um único degrau tonal de papel, nunca por sombras ou cartões flutuantes. A densidade é de ferramenta de trabalho diário: medida de leitura de 68ch, espaçamento em múltiplos de 4px, tipografia de interface em 13 a 15px e corpo de texto em 17px para leitura prolongada.

A identidade oficial (brasão, cores institucionais) não foi fornecida e não é inventada: a casa se apresenta só pelo nome "Controle Interno · SEINFRA", em texto. O modo escuro existe e segue `prefers-color-scheme`, mantendo os mesmos papéis com valores próprios.

**Key Characteristics:**
- Duas vozes tipográficas: serifa de texto para conteúdo normativo, sans de sistema para a interface.
- Um só acento cromático (`--remissao`), reservado a remissões, links, foco e progresso.
- Fios de 1px (`--fio`) e um degrau tonal (`--papel-2`) no lugar de sombras.
- Avisos em faixa de nota âmbar com fio à esquerda, sempre visíveis, nunca recolhidos.
- Texto revogado marcado por riscado, como no texto compilado.
- Cantos discretos (4px), ícones desenhados num só traço de 1.5px.

## Colors

Paleta de papel e tinta com um único azul de remissão e duas cores de sinal (nota e erro); todas definidas como propriedades em `:root` de `frontend/app/globals.css`, com contrapartes próprias no modo escuro.

### Primary
- **Azul de Remissão** (`--remissao`): a cor de tudo que leva a outro texto: remissões no corpo da resposta (sublinhado a 45% de opacidade, pleno no hover), rótulos da lista "Remissões", links "Abrir no acervo" / "Ver na fonte", ações de texto ("Ver peças", "Sair", "Mostrar"), anel de foco (2px), cursor de digitação, seleção de texto (22%) e barra de progresso do processo. No escuro, clareia para um azul legível sobre papel escuro.

### Secondary
- **Âmbar de Nota** (`--nota-fundo` com `--nota-fio`): a faixa de nota à margem. O fundo âmbar claro carrega o aviso; o fio âmbar de 1px à esquerda e o ícone de alerta marcam a borda. Só existe para avisos (citação não verificada, vigência, modelo reserva, histórico cortado).

### Tertiary
- **Vermelho de Revogação** (`--erro`): erros de formulário e de envio, rótulo "revogada" / "parcialmente revogada", estado "parcial" ou "erro" de processo, hover de apagar, preenchimento do botão de perigo e o tom de erro da nota (fundo a 10% sobre o papel, fio vermelho).

### Neutral
- **Papel Quente** (`--papel`): fundo de toda a aplicação, da barra superior, das caixas de entrada e dos botões de contorno; também o texto sobre botões cheios.
- **Papel de Margem** (`--papel-2`): o único degrau tonal; fundo do painel do dispositivo citado e de seu cabeçalho fixo, hover das linhas da lista de conversas, fundo de código.
- **Tinta Preta-Azulada** (`--tinta`): texto principal, preenchimento do botão primário, sublinhado de aba ativa e fio de item atual.
- **Tinta Secundária** (`--tinta-2`): metadados, rótulos de seção, placeholders, situação "vigente", trilha hierárquica, marcadores de lista; também a borda de hover dos contornos e o fio de cabeçalho de tabela.
- **Fio** (`--fio`): todas as linhas de 1px (separação de colunas, itens de lista, bordas de campos e botões de contorno, base da barra superior) e trilho da barra de progresso.

### Named Rules
**A Regra da Remissão Única.** `--remissao` é o único acento e significa sempre "leva a outro texto ou ao foco". Não pinta superfícies, não preenche o botão primário, não decora títulos.

**A Regra da Nota à Margem.** O âmbar é exclusivo dos avisos; o vermelho, de erro e revogação. Nenhum aviso é rebaixado a tooltip, ícone solto ou texto cinza.

**A Regra do Riscado.** Dispositivo revogado aparece riscado (fio de 1px), acompanhado do rótulo "revogada" em `--erro`, como no texto compilado.

## Typography

**Display Font:** Source Serif 4 Variable (com Source Serif 4, Georgia, serif), via `--texto`
**Body Font:** Source Serif 4 Variable para o texto normativo; pilha de sistema (`--ui`: system-ui, Segoe UI, Roboto, Arial) para a interface
**Label/Mono Font:** `--mono` (ui-monospace, Cascadia Mono, Consolas) apenas para código dentro da resposta

**Character:** A serifa de texto, com tamanho óptico automático e algarismos de estilo antigo, dá à resposta a cor de página de lei; a sans de sistema, com algarismos tabulares, faz a interface parecer ferramenta de trabalho e sai do caminho.

### Hierarchy
- **Display** (serifa 600, 1.75rem, 1.2, −0.015em): título de página: nome da norma no acervo, título do acervo, estado vazio da consulta. O login usa a mesma voz em 2rem.
- **Headline** (serifa 600, 1.5rem, 1.2, −0.015em): rótulo do dispositivo no painel ("Art. 125").
- **Title** (serifa 600, 1.25rem, 1.35, −0.01em): a pergunta do usuário, como linha de título sobre a resposta; títulos internos da resposta vão de 1.375rem a 1.0625rem.
- **Body** (serifa 400, 1.0625rem, 1.6, algarismos de estilo antigo): corpo da resposta e texto do artigo, limitado a 68ch (`--leitura`). O rótulo do dispositivo dentro do parágrafo ("Art. 125.", "§ 1º") vai em peso 650.
- **Body UI** (sans 400, 0.9375rem, 1.5, algarismos tabulares): toda a interface; tabelas da resposta usam a sans em 0.875rem.
- **Trilha** (serifa 0.9375rem, versaletes `all-small-caps`, +0.03em, `--tinta-2`): hierarquia do dispositivo (Título › Capítulo) acima do texto do artigo.
- **Meta** (sans 400 ou 600, 0.8125rem): botões, abas, modos, dicas, situação de processo.
- **Label** (sans 600, 0.75rem, `--tinta-2`, caixa normal): rótulos de região ("Texto citado", "Remissões", "Hoje", "Ontem"), situação de vigência, data da pergunta.

### Named Rules
**A Regra das Duas Vozes.** Serifa para o que é texto (resposta, pergunta, artigo, nome de norma); sans para o que é comando ou dado de interface. Um parágrafo normativo nunca sai em sans, e um botão nunca sai em serifa.

**A Regra do Rótulo em Negrito.** O rótulo do dispositivo abre o parágrafo em peso 650, como na publicação oficial; o resto do parágrafo segue em 400.

## Layout

Área de trabalho em três colunas sob uma barra superior fixa de 48px: conversas (260px) | leitura (flexível) | painel do dispositivo (380px). Colunas separadas por fios de 1px; o painel fica em `--papel-2`. A coluna de leitura centraliza uma medida de 68ch mais 32px de margem; o compositor fica preso ao pé dessa coluna com a mesma largura, separado por um fio superior.

Ritmo vertical da conversa: 40px antes de cada pergunta, 16px entre pergunta e resposta, 32px de folga e fio de 1px fechando cada resposta; parágrafos espaçados 0.85em. Espaçamento em múltiplos de 4px (4, 8, 12, 16, 20, 24, 32, 40, 48).

Responsivo:
- **Abaixo de 1100px:** o painel sai da grade e vira gaveta fixa à direita (até 420px), aberta pelo botão "Texto citado".
- **Abaixo de 760px:** a lista de conversas também vira gaveta à esquerda (até 320px / 88vw), aberta por "Conversas"; a barra superior encurta o nome para "Controle Interno", esconde o nome do usuário e a dica de teclado.
- **Acervo:** coluna única de até 820px (lista) e leitor de até 1100px com índice de artigos fixo de 180px à esquerda; abaixo de 760px o índice vira uma faixa de rótulos com contorno.
- **Login:** coluna de 380px, alinhada ao topo, com respiro superior de `clamp(48px, 14vh, 160px)`.

**A Regra da Medida.** Nenhum texto de leitura ultrapassa 68ch (`--leitura`); a página de norma limita cabeçalho a 72ch e texto a 68ch.

## Elevation & Depth

O sistema é plano. Não há sombras de elevação, cartões flutuantes nem desfoque. A profundidade vem de três recursos: fios de 1px em `--fio`, o degrau tonal `--papel-2` do painel e o deslocamento horizontal das gavetas no tablet e no celular. O único `box-shadow` do código é um anel de 1px em `--remissao` que engrossa a borda do compositor em foco; é estado de foco, não elevação.

**A Regra do Fio.** Bloco se separa de bloco por um fio de 1px ou por um degrau de papel. Se uma separação parece precisar de sombra, ela precisa de um fio.

**A Regra da Gaveta Plana.** Gavetas (painel, conversas) deslizam sobre o conteúdo sem sombra e sem véu; a borda é o próprio fio de 1px.

## Shapes

Formas retas com cantos discretos. Botões, campos, linhas de lista e caixas de confirmação usam 4px; o compositor e a área de soltar arquivo, 6px; código em linha, 3px; o anel de foco, 2px. A faixa de nota e o painel não têm canto arredondado: são margens da página, não objetos. Linhas são sempre de 1px; só as marcas de estado ativo (aba da barra, modo selecionado) usam 2px. A área de soltar arquivo é o único contorno tracejado (1px em `--remissao`).

Ícones: um conjunto próprio desenhado em grade de 20×20, traço único de 1.5px, pontas e junções arredondadas, `currentColor`, usados em 16 a 18px (mais, lixeira, clipe, fechar, lista, enviar, parar, externo, baixar, alerta, livro).

## Components

### Buttons
Contidos e funcionais; nenhum botão usa o azul como preenchimento.
- **Shape:** cantos de 4px; altura 32px na área de trabalho, 42px no login, 28 a 30px em ações de linha.
- **Primary:** preenchido em `--tinta` com texto `--papel`, peso 600, 0.8125rem, padding horizontal de 12px ("Enviar", "Entrar"). Desabilitado a 40% de opacidade no compositor, 65% no login.
- **Contorno:** fundo `--papel`, borda de 1px em `--fio`, texto `--tinta` 600 ("Nova consulta", "Anexar processo", "Conversas", "Texto citado", "Cancelar"). Hover troca a borda para `--tinta-2`.
- **Perigo:** preenchido em `--erro`, texto `--papel`, só dentro de uma confirmação explícita ("Apagar").
- **Texto:** sem fundo nem borda, `--remissao` 600 em 0.8125rem; hover sublinha ("Ver peças", "Sair", "Mostrar", "Voltar").
- **Ícone:** quadrado de 28 a 32px sem fundo, `--tinta-2`; hover vai para `--tinta` (fechar) ou `--erro` (lixeira).
- **Focus:** anel de 2px em `--remissao` com 2px de afastamento, em todo elemento focável.

### Chips
Não há chips como componente. Abaixo de 760px, o índice de artigos do acervo vira uma faixa de rótulos com contorno de 1px em `--fio` e 4px de canto; o atual ganha borda `--tinta`.

### Cards / Containers
Não há cartões. Os contêineres são regiões da página:
- **Painel do dispositivo:** fundo `--papel-2`, fio à esquerda, cabeçalho fixo de 44px com rótulo de região e ação de texto; corpo com padding de 20px. Conteúdo: headline do dispositivo, norma em sans 600, situação de vigência em label, trilha em versaletes, fio, texto do artigo em serifa 1rem, links de ação.
- **Confirmação em linha:** caixa de 1px em `--fio`, 4px de canto, padding de 10px, dentro da própria lista.

### Inputs / Fields
- **Style:** fundo `--papel`, borda de 1px em `--fio`, 4px de canto, altura de 40 a 42px, padding horizontal de 12px. Hover troca a borda para `--tinta-2`.
- **Focus:** borda `--remissao` mais anel de 2px em `--remissao` encostado.
- **Error:** mensagem em `--erro`, 0.875rem, peso 500, abaixo do campo.

### Navigation
- **Barra superior:** 48px, fundo `--papel`, fio inferior. Nome da casa em sans 600 0.875rem; abas "Consulta" e "Acervo" em 0.875rem `--tinta-2`, a ativa em `--tinta` 600 com sublinhado de 2px que encosta no fio. Usuário e "Sair" à direita.
- **Lista de conversas:** agrupada por dia (label), itens em sans 0.875rem com até duas linhas; hover em `--papel-2`; item atual em 600 com fio de 1px em `--tinta` à esquerda; lixeira aparece no hover, no foco e no item atual (sempre visível em telas de toque).
- **Seletor de modo:** "Consulta / Análise / Parecer" como abas de texto em 0.8125rem sobre o compositor; o selecionado em `--tinta` 600 com sublinhado de 2px.
- **Índice do acervo:** rótulos de artigo em 0.8125rem pendurados num fio vertical de 1px; o atual em `--tinta` 600 com o fio escurecido.

### Nota à margem (assinatura)
Faixa de largura total da coluna, fundo `--nota-fundo`, fio de 1px em `--nota-fio` à esquerda, ícone de alerta de 16px na cor do fio, texto sans 0.875rem/1.5 em `--tinta`, padding 10px 14px 10px 12px. Variação de erro: fundo `--erro` a 10% sobre `--papel`, fio e ícone em `--erro`. Sempre acima do corpo da resposta, com `role="note"`.

### Remissão (assinatura)
No corpo: link em `--remissao` que não quebra linha, sublinhado de 1px a 45% de opacidade, pleno no hover; clicar abre o dispositivo no painel sem sair da conversa. Ao fim da resposta, a seção "Remissões" lista cada citação numa linha com fio superior: rótulo em `--remissao` 600 ("Art. 125", "fls. 14"), título da norma ou do documento em `--tinta-2`, e "revogada" em `--erro` quando for o caso.

### Compositor
Caixa de `--papel` com 1px em `--fio` e 6px de canto; hover em `--tinta-2`; foco com borda e anel de 1px em `--remissao`. Textarea sem borda que cresce com o conteúdo até 8 linhas; linha de ações com "Anexar processo" (contorno), dica de teclado em label e "Enviar" (primário).

### Faixa de processo
Linha do processo anexado acima da conversa: nome em sans 600, situação em meta (`--erro` para parcial/erro), ações de texto à direita; progresso como trilho de 2px em `--fio` preenchido por `--remissao`; peças em lista numerada com folhas em `--tinta-2` e links "fls. N".

## Do's and Don'ts

### Do:
- **Do** compor toda resposta como texto: pergunta em title serifado, corpo em serifa 1.0625rem/1.6 limitado a 68ch.
- **Do** usar `--remissao` só para remissões, links, ações de texto, foco e progresso.
- **Do** separar blocos com fios de 1px em `--fio` e usar `--papel-2` como único degrau tonal.
- **Do** mostrar todo aviso como nota à margem (`--nota-fundo` + fio `--nota-fio` + ícone de alerta), acima do corpo da resposta.
- **Do** riscar dispositivos revogados e acompanhar com o rótulo "revogada" em `--erro`.
- **Do** desenhar ícones novos na grade 20×20 com traço de 1.5px e pontas arredondadas, em `currentColor`.
- **Do** animar só transições de estado curtas: `--t-rapido` (150ms) para cor e borda, `--t-estado` (220ms) para gavetas e progresso, sempre com `--curva`, e respeitar `prefers-reduced-motion`.
- **Do** definir cada cor nova como propriedade em `:root` com contraparte no bloco de modo escuro.

### Don't:
- **Don't** usar balões, avatares, bolhas alternadas ou chips soltos para mensagens; a conversa é pergunta e texto.
- **Don't** usar sombras de elevação, cartões flutuantes ou desfoque; o único `box-shadow` admitido é o anel de foco do compositor.
- **Don't** preencher botões ou superfícies com `--remissao`; o botão primário é `--tinta`.
- **Don't** usar âmbar fora de avisos nem vermelho fora de erro, perigo e revogação.
- **Don't** compor texto normativo em sans nem controles de interface em serifa.
- **Don't** inventar brasão, logotipo ou cores oficiais; a casa aparece só como "Controle Interno · SEINFRA", em texto.
- **Don't** usar emoji ou caracteres de texto como ícone; ícones são SVG desenhados.
- **Don't** arredondar além de 6px.
