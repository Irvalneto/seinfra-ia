import type { Page, Route } from "@playwright/test";

export const ev = (nome: string, dados: unknown) => `event: ${nome}\ndata: ${JSON.stringify(dados)}\n\n`;
export const fim = (resposta: string, citacoes: unknown[] = [], avisos: string[] = [], completa = true) =>
  ev("fim", { resposta, citacoes, avisos, documentos: [], completa });

export const C125 = {
  norma_id: "lei-14133-2021", norma_titulo: "Lei nº 14.133, de 1º de abril de 2021", rotulo: "Art. 125", artigo: "125",
  situacao: "vigente", nota_vigencia: "", fonte_url: "https://www.planalto.gov.br/ccivil_03/_ato2019-2022/2021/lei/l14133.htm",
};

export const RESPOSTA_125 =
  "Nas alterações unilaterais, o contratado é obrigado a aceitar acréscimos ou supressões de até **25%** do valor inicial atualizado do contrato, conforme o art. 125 da Lei nº 14.133/2021.\n\nNo caso de reforma de edifício ou de equipamento, o limite para acréscimos é de **50%**.";

type Opcoes = {
  logado?: boolean;
  mensagens?: unknown[];
  respostas?: string[];
  citacoesExtras?: unknown[];
  tituloNormaLongo?: boolean;
  documentos?: unknown[];
  admin?: boolean;
};

// Dados de demonstração (sintéticos): nenhum processo real.
export const NORMAS_DEMO = [
  { id: "in-22-2021-tcmpa", titulo: "Instrução Normativa nº 22/2021/TCMPA", tipo: "Instrução Normativa", numero: "22", ano: 2021, orgao: "TCM-PA", ementa: "Dispõe sobre a remessa de informações de obras e serviços de engenharia por meio do sistema GEO-Obras.", situacao: "vigente", nota_vigencia: "" },
  { id: "lei-14133-2021", titulo: "Lei nº 14.133, de 1º de abril de 2021", tipo: "Lei", numero: "14133", ano: 2021, orgao: "União", ementa: "Lei de Licitações e Contratos Administrativos.", situacao: "vigente", nota_vigencia: "" },
  { id: "lei-8666-1993", titulo: "Lei nº 8.666, de 21 de junho de 1993", tipo: "Lei", numero: "8666", ano: 1993, orgao: "União", ementa: "Regulamenta o art. 37, inciso XXI, da Constituição Federal, institui normas para licitações e contratos da Administração Pública.", situacao: "revogada", nota_vigencia: "Revogada pela Lei nº 14.133/2021; aplica-se apenas a contratos firmados sob sua vigência." },
  { id: "lc-101-2000", titulo: "Lei Complementar nº 101, de 4 de maio de 2000", tipo: "Lei Complementar", numero: "101", ano: 2000, orgao: "União", ementa: "Estabelece normas de finanças públicas voltadas para a responsabilidade na gestão fiscal.", situacao: "vigente", nota_vigencia: "" },
  { id: "lei-4320-1964", titulo: "Lei nº 4.320, de 17 de março de 1964", tipo: "Lei", numero: "4320", ano: 1964, orgao: "União", ementa: "Estatui Normas Gerais de Direito Financeiro para elaboração e controle dos orçamentos e balanços.", situacao: "vigente", nota_vigencia: "" },
];

export const INDICE_14133 = ["6", "18", "92", "117", "124", "125", "126", "130", "132", "140", "141", "155", "156"]
  .map((a) => ({ rotulo: `Art. ${a}`, artigo: a, hierarquia: [] }));

export const C8666 = {
  norma_id: "lei-8666-1993", norma_titulo: "Lei nº 8.666, de 21 de junho de 1993", rotulo: "Art. 65", artigo: "65",
  situacao: "revogada", nota_vigencia: "Revogada pela Lei nº 14.133/2021; aplica-se apenas a contratos firmados sob sua vigência.",
  fonte_url: "https://www.planalto.gov.br/ccivil_03/leis/l8666cons.htm",
};
export const FL14 = { documento_id: 3, nome: "PA 2026-0418 Drenagem Pratinha.pdf", pagina: 14 };

/** Uma consulta e uma análise de processo, com notas, como a pessoa veria num dia de trabalho. */
export function mensagensDemonstracao() {
  const ontem = new Date(Date.now() - 3_600_000).toISOString();
  return [
    { papel: "usuario", conteudo: "Qual o limite de acréscimo em contrato de obra por aditivo?", citacoes: [], avisos: [], modo: "consulta", criada_em: ontem },
    { papel: "assistente", conteudo: RESPOSTA_125 + "\n\nPara contratos assinados sob a Lei nº 8.666/1993, o limite equivalente está no art. 65, que continua aplicável a esses contratos.", citacoes: [C125, C8666], avisos: ["Art. 65 da Lei nº 8.666, de 21 de junho de 1993 — Revogada pela Lei nº 14.133/2021; aplica-se apenas a contratos firmados sob sua vigência."], modo: "consulta", criada_em: ontem },
    { papel: "usuario", conteudo: "O termo aditivo do processo anexado respeita esse limite?", citacoes: [], avisos: [], modo: "analise", criada_em: new Date().toISOString() },
    {
      papel: "assistente",
      conteudo: "**Conforme.** O Termo Aditivo nº 02/2026 (fls. 14) acresce **18,4%** ao valor inicial atualizado do contrato, abaixo do limite de 25% do art. 125 da Lei nº 14.133/2021.\n\n| Item | Valor | Folhas |\n|---|---|---|\n| Valor inicial atualizado | R$ 2.418.906,33 | fls. 3 |\n| Acréscimo do 2º aditivo | R$ 445.078,77 | fls. 14 |\n| Percentual | 18,4% | — |\n\n**Ponto de atenção:** a justificativa técnica é citada como Parecer nº 041/2026-DIOP, às fls. 9/12, mas essas páginas não foram lidas nesta análise.",
      citacoes: [C125, FL14], avisos: ["Páginas 9 a 12 do processo citadas sem terem sido lidas por inteiro. Confira antes de usar."], modo: "analise", criada_em: new Date().toISOString(),
    },
  ];
}

export const DOC_DEMO = {
  id: 3, conversa_id: 5, nome_original: "PA 2026-0418 Drenagem Pratinha.pdf", tipo: "pdf", tamanho_bytes: 18_400_000, paginas_total: 212,
  paginas_processadas: 212, status: "pronto", erro: null, criado_em: new Date().toISOString(), expira_em: new Date(Date.now() + 90 * 86_400_000).toISOString(),
};

const json = (route: Route, corpo: unknown, status = 200) =>
  route.fulfill({ status, contentType: "application/json", body: JSON.stringify(corpo) });

/** API simulada no navegador: as chamadas a /api/* nunca chegam ao backend. */
export async function simularApi(page: Page, opcoes: Opcoes = {}) {
  const estado = { logado: opcoes.logado ?? true, respostas: [...(opcoes.respostas ?? [])], posts: [] as unknown[],
    normas: [] as NormaSimulada[] };
  await page.route("**/api/**", async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    const caminho = url.pathname;
    const metodo = req.method();
    if (caminho === "/api/login") {
      const { senha } = req.postDataJSON();
      if (senha !== "senha-correta-1") return json(route, { detail: "E-mail ou senha incorretos." }, 401);
      estado.logado = true;
      return json(route, { id: 1, email: "servidor@seinfra.br", nome: "Servidora do Controle Interno", admin: opcoes.admin ?? false });
    }
    if (!estado.logado) return json(route, { detail: "Faça login." }, 401);
    if (caminho === "/api/me")
      return json(route, { id: 1, email: "servidor@seinfra.br", nome: "Servidora do Controle Interno", admin: opcoes.admin ?? false });
    if (caminho.startsWith("/api/admin/")) {
      if (!opcoes.admin) return json(route, { detail: "Só administradores podem fazer isso." }, 403);
      return administracao(route, caminho, metodo, estado.normas);
    }
    if (caminho === "/api/conversas" && metodo === "GET")
      return json(route, [
        { id: 5, titulo: "Limite de acréscimo em contrato de obra", atualizada_em: new Date().toISOString() },
        { id: 4, titulo: "Prazo para informar medição no GEO-Obras", atualizada_em: new Date(Date.now() - 86_400_000).toISOString() },
      ]);
    if (caminho === "/api/conversas" && metodo === "POST")
      return json(route, { id: 5, titulo: "Nova consulta", atualizada_em: new Date().toISOString() });
    if (caminho === "/api/conversas/5")
      return json(route, { id: 5, titulo: "Limite de acréscimo", atualizada_em: new Date().toISOString(), mensagens: opcoes.mensagens ?? [] });
    if (caminho === "/api/conversas/5/mensagens") {
      estado.posts.push(req.postDataJSON());
      return route.fulfill({ status: 200, contentType: "text/event-stream", body: estado.respostas.shift() ?? fim("") });
    }
    if (caminho === "/api/conversas/5/documentos") return json(route, opcoes.documentos ?? []);
    if (caminho === "/api/normas") return json(route, NORMAS_DEMO);
    if (caminho === "/api/normas/lei-14133-2021")
      return json(route, { ...NORMAS_DEMO[1], fonte_url: C125.fonte_url, dispositivos: INDICE_14133 });
    if (caminho === "/api/documentos-enviados/3/paginas/14")
      return json(route, { documento_id: 3, numero: 14, origem: "ocr_gemini", texto: "TERMO ADITIVO Nº 02/2026 AO CONTRATO Nº 118/2025-SEINFRA\n\nCLÁUSULA PRIMEIRA — DO OBJETO\nO presente termo tem por objeto o acréscimo de 18,4% (dezoito inteiros e quatro décimos por cento) ao valor inicial atualizado do contrato, referente a serviços de drenagem não previstos na planilha original.\n\nCLÁUSULA SEGUNDA — DA JUSTIFICATIVA\nConforme Parecer Técnico nº 041/2026-DIOP, às fls. 9/12." });
    if (caminho.startsWith("/api/normas/lei-14133-2021/dispositivos/125"))
      return json(route, [{
        ...C125, parte: 1, hierarquia: ["TÍTULO III — DOS CONTRATOS ADMINISTRATIVOS", "CAPÍTULO VII — DA ALTERAÇÃO DOS CONTRATOS E DOS PREÇOS"],
        texto: "Art. 125. Nas alterações unilaterais a que se refere o inciso I do caput do art. 124 desta Lei, o contratado será obrigado a aceitar, nas mesmas condições contratuais, acréscimos ou supressões de até 25% (vinte e cinco por cento) do valor inicial atualizado do contrato que se fizerem nas obras, nos serviços ou nas compras, e, no caso de reforma de edifício ou de equipamento, o limite para os acréscimos será de 50% (cinquenta por cento).",
        score: 1,
      }]);
    if (caminho.startsWith("/api/normas/")) {
      const titulo = opcoes.tituloNormaLongo ? "Instrução Normativa ".repeat(15).trim() : "Norma de teste";
      return json(route, [{ ...C125, norma_id: "x", norma_titulo: titulo, parte: 1, hierarquia: [], texto: "Texto do artigo.", score: 1 }]);
    }
    return json(route, { detail: "Não encontrado." }, 404);
  });
  return estado;
}

type NormaSimulada = { id: string; titulo: string; orgao: string; status: string; consultas: number };

export const USUARIOS_DEMO = [
  { id: 1, email: "servidor@seinfra.br", nome: "Servidora do Controle Interno", admin: true, ativo: true, criado_em: "2026-11-28T12:00:00Z" },
  { id: 2, email: "analista.obras@seinfra.br", nome: "Analista de Obras com um nome bem comprido para testar a largura", admin: false, ativo: true, criado_em: "2026-12-01T12:00:00Z" },
  { id: 3, email: "estagiario@seinfra.br", nome: "Estagiário", admin: false, ativo: false, criado_em: "2026-12-02T12:00:00Z" },
];

/** Administração simulada: a norma enviada "converte" na segunda consulta e "entra no acervo" depois de aprovada. */
function administracao(route: Route, caminho: string, metodo: string, normas: NormaSimulada[]) {
  const agora = new Date().toISOString();
  if (caminho === "/api/admin/usuarios") return json(route, USUARIOS_DEMO);
  if (caminho === "/api/admin/normas/sugerir-id") {
    const q = new URL(route.request().url()).searchParams;
    const slug = (t: string) => t.normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
    return json(route, { id: [slug(q.get("tipo") ?? ""), slug(q.get("numero") ?? ""), q.get("ano")].join("-") });
  }
  if (caminho === "/api/admin/normas" && metodo === "POST") {
    const corpo = route.request().postDataBuffer()?.toString("latin1") ?? "";
    const ficha = JSON.parse(/name="ficha"\r\n\r\n(.*?)\r\n--/s.exec(corpo)?.[1] ?? "{}");
    const n = { id: ficha.id, titulo: Buffer.from(ficha.titulo ?? "", "latin1").toString("utf8"), orgao: ficha.orgao, status: "convertendo", consultas: 0 };
    normas.unshift(n);
    return json(route, { id: n.id, status: n.status, criado_em: agora }, 201);
  }
  const avancar = (n: NormaSimulada) => {
    n.consultas += 1;
    if (n.consultas >= 2 && n.status === "convertendo") n.status = "aguardando_aprovacao";
    if (n.consultas >= 2 && n.status === "indexando") n.status = "aprovada";
  };
  if (caminho === "/api/admin/normas") {
    normas.forEach(avancar);
    return json(route, normas.map(({ consultas: _c, ...n }) => ({ ...n, erro: null, criado_em: agora, atualizado_em: agora })));
  }
  const m = /^\/api\/admin\/normas\/([^/]+)(\/aprovar)?$/.exec(caminho);
  const n = m && normas.find((x) => x.id === decodeURIComponent(m[1]));
  if (!n) return json(route, { detail: "Norma não encontrada." }, 404);
  if (m[2]) {
    n.status = "indexando";
    n.consultas = 0;
    return json(route, { ok: true }, 202);
  }
  avancar(n);
  const pronta = n.status !== "convertendo";
  return json(route, {
    id: n.id, ficha: { titulo: n.titulo, orgao: n.orgao }, nome_original: "in.pdf", status: n.status, erro: null,
    relatorio: pronta ? { n_dispositivos: 3, n_artigos: 2, ultimo_artigo: 2, lacunas: [], paginas_sem_texto: [], alertas: [] } : null,
    dispositivos: pronta ? [{ rotulo: "Art. 1º", inicio: "Fica instituído o controle de medições." }, { rotulo: "Art. 2º", inicio: "Entra em vigor na data da publicação." }] : null,
    criado_em: agora, atualizado_em: agora,
  });
}

/** Conversa com conteúdo extremo para testar a largura da página. */
export function mensagensExtremas() {
  const colunas = Array.from({ length: 12 }, (_, i) => `Coluna ${i + 1} com cabeçalho longo`);
  const tabela = `| ${colunas.join(" | ")} |\n|${colunas.map(() => "---").join("|")}|\n| ${colunas.map(() => "R$ 1.234.567,89").join(" | ")} |`;
  const longo = "Parágrafo de análise com citação ao art. 125 e às fls. 3/6 do processo. ".repeat(80);
  const citacoes = [C125, ...Array.from({ length: 39 }, (_, i) => ({
    ...C125, norma_id: `norma-${i}`, norma_titulo: "Instrução Normativa nº 22/2021/TCMPA — ".repeat(8) + i, rotulo: `Art. ${i + 1}`, artigo: String(i + 1),
  }))];
  return [
    { papel: "usuario", conteudo: "Analise o processo " + "muito ".repeat(60) + "extenso", citacoes: [], avisos: [], modo: "analise", criada_em: new Date().toISOString() },
    {
      papel: "assistente", conteudo: `${longo}\n\n${tabela}\n\nhttps://exemplo.gov.br/${"caminho-muito-longo-".repeat(20)}`,
      citacoes, avisos: ["Citação não verificada no acervo: art. 999 (norma não identificada). Confira antes de usar."],
      modo: "analise", criada_em: new Date().toISOString(),
    },
  ];
}
