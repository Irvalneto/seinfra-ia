# Plano 7 — Administração pela web (design curto)

Spec-mãe: `docs/superpowers/specs/2026-11-28-ia-controle-interno-seinfra-design.md` (§7 "Manutenção" e §6.7 "Login e acesso"). O Plano 4 deixou as telas de administração "para um plano próprio". O usuário pediu "uma escolha razoável": **todas as decisões abaixo são calls do construtor** e podem ser corrigidas.

## Intenção

O administrador mantém a IA sem terminal nem desenvolvedor. Isso cobre duas tarefas: incluir uma norma nova (por exemplo, quando o TCM-PA publicar uma IN ou quando chegarem os PDFs municipais de Belém) e decidir quem acessa o sistema.

## Objetivos

1. **Normas.** O administrador envia o PDF e a ficha da norma, confere o relatório de conversão e só então aprova. A norma aprovada entra no acervo: busca, agente, navegador e citações.
2. **Usuários.** O administrador cria contas, troca senhas, ativa e desativa contas e dá ou tira o papel de administrador. Cada pessoa pode trocar a própria senha.
3. **Permissões.** Só administradores veem e usam a administração, e o servidor garante isso.

## Não-objetivos

- Editar o texto convertido na tela. Se a conversão sair ruim, o administrador descarta a norma e o desenvolvedor ajusta pelo git.
- Substituir ou apagar uma norma que veio do repositório. Normas enviadas pela web usam um id novo.
- Editar o harness (prompts e skills); isso continua pelo git, como manda a spec.
- Enviar e-mail, recuperar senha sozinho ou usar login externo.
- Excluir usuários. Uma conta desativada guarda o histórico e não entra mais.

## Anti-objetivos

- Uma norma entrar no acervo sem que um administrador tenha visto o relatório.
- Um usuário comum chegar à administração, inclusive pela API.
- O administrador ler as conversas ou os processos de outra pessoa.
- Senha aparecer em log, auditoria ou resposta da API.
- O sistema ficar sem nenhum administrador ativo.

## Abordagens consideradas

- **A (escolhida): a norma enviada pela web vive no banco.**
  - Uma tabela nova, `normas_enviadas`, guarda a ficha, o Markdown gerado, o relatório e o status. O PDF fica no volume de uploads.
  - Ao aprovar, a norma é indexada nas mesmas tabelas `normas` e `dispositivos` do acervo do git. Daí para a frente, todo o resto do sistema já a enxerga.
  - Ela sobrevive às atualizações porque o banco fica em volume. O `seinfra-corpus indexar` do git não apaga normas que não estão no manifesto (usa `ON CONFLICT` por id), então as duas fontes convivem.
  - O administrador pode baixar o `.md`, já com o cabeçalho de dados, para levar ao git se quiser.
- **B (descartada): a tela grava no GitHub (commit ou PR) e a VM atualiza.** Exigiria uma chave com escrita no repositório guardada na VM, que é pública. Também exigiria uma reconstrução a cada norma e um desenvolvedor para aceitar o PR. Contraria "sem terminal nem desenvolvedor".
- **C (descartada): gravar arquivos `.md` num volume sobreposto ao `corpus/`.** Criaria uma segunda fonte de arquivos ao lado da imagem e exigiria regras de precedência e de reindexação. O banco já é a fonte de leitura do sistema todo.

## Como funciona

### Normas

- **Status:** `convertendo` → `aguardando_aprovacao` (ou `erro`) → `indexando` → `aprovada`. Se a cota acabar durante a indexação, o status vira `erro_cota`, com "Tentar de novo". "Descartar" apaga o registro e o PDF, mas só antes de a norma ser aprovada.
- **Formulário:** campos iguais aos de `EntradaManifesto`:
  - título, tipo, número, ano, órgão (União, Pará, TCM-PA ou Belém), situação, ementa (opcional), nota de vigência (opcional) e apelidos;
  - "OCR de páginas sem texto" (usa o motor de OCR configurado, com o Tesseract de reserva) e "Diário oficial em duas colunas" (`colunas: "auto"`).
- **Id:** sugerido como `tipo-numero-ano` em slug. A sugestão pode ser editada e é validada pelo `SLUG`. Um id que já existe em `normas` ou em `normas_enviadas` é recusado.
- **Limite do PDF:** o mesmo dos processos (`SEINFRA_MAX_UPLOAD_MB`). O arquivo precisa ser PDF válido.
- **Conversão:** roda em segundo plano, numa fila única de normas, para não travar a requisição. Reaproveita `converter`, `dividir` e `gerar_relatorio` do pipeline do acervo, com a mesma entrada de `arquivo_local`. Uma falha vira mensagem fixa em português, sem rastro interno.
- **Relatório na tela:**
  - número de artigos, lacunas na numeração, páginas sem texto e alertas;
  - a lista de dispositivos detectados (rótulo e início do texto), para conferir se a divisão saiu certa;
  - o botão "Baixar .md".
- **Aprovação:** "Aprovar e indexar" fica bloqueado quando o relatório diz "Nenhum artigo detectado".
- **Indexação:** usa o embedder com cache do volume `embeddings`.
- **Ao reiniciar o backend:** normas em `convertendo` ou `indexando` são retomadas.
- **Auditoria:** cada passo registra quem fez e o id da norma.

### Usuários

- **Esquema:**
  - `usuarios.admin` passa a ter padrão `false`; as contas que já existem mantêm o valor que têm.
  - Entra `usuarios.ativo` (padrão `true`).
  - O `seinfra-admin criar-usuario` continua criando administrador, porque é ele que cria a primeira conta na instalação.
- **Conta desativada:** não entra, e as sessões abertas dela são encerradas na hora. O login recusado usa a mesma mensagem genérica de senha errada.
- **Tela "Usuários":**
  - lista com nome, e-mail, papel, situação e data de criação;
  - "Novo usuário": nome, e-mail, senha inicial digitada duas vezes e "administrador";
  - "Trocar senha", que encerra as sessões daquela pessoa;
  - "Tornar administrador" e "Tirar de administrador";
  - "Desativar" e "Reativar".
- **Travas no servidor:** ninguém desativa nem rebaixa a si mesmo, e nenhuma ação pode deixar zero administradores ativos.
- **"Trocar minha senha":** qualquer usuário, pedindo a senha atual. As outras sessões da pessoa são encerradas.
- **Senhas:** mesma regra mínima de hoje (`MIN_SENHA`). Nunca voltam na API nem vão para a auditoria.

### Acesso e interface

- **API:** rotas `/api/admin/*` com uma dependência `admin_atual` (401 sem login, 403 para quem não é administrador). `/api/me` passa a dizer `admin`.
- **Telas:** "Administração" aparece no menu só para administradores, em `/admin/normas`, `/admin/normas/[id]` e `/admin/usuarios`. Seguem o `DESIGN.md` e os componentes do Plano 4, sem tokens novos.
- **Navegação:** quem não é administrador e abre essas páginas é levado de volta ao início.
- **"Trocar minha senha":** fica no menu da conta.

## Deixado ao construtor

Nomes de rotas e componentes, o layout das tabelas e dos formulários (seguindo o `DESIGN.md`), o formato JSON do relatório e como a fila de normas convive com o processador de documentos.
