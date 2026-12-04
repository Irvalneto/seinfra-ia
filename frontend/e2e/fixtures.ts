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
};

const json = (route: Route, corpo: unknown, status = 200) =>
  route.fulfill({ status, contentType: "application/json", body: JSON.stringify(corpo) });

/** API simulada no navegador: as chamadas a /api/* nunca chegam ao backend. */
export async function simularApi(page: Page, opcoes: Opcoes = {}) {
  const estado = { logado: opcoes.logado ?? true, respostas: [...(opcoes.respostas ?? [])], posts: [] as unknown[] };
  await page.route("**/api/**", async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    const caminho = url.pathname;
    const metodo = req.method();
    if (caminho === "/api/login") {
      const { senha } = req.postDataJSON();
      if (senha !== "senha-correta-1") return json(route, { detail: "E-mail ou senha incorretos." }, 401);
      estado.logado = true;
      return json(route, { id: 1, email: "servidor@seinfra.br", nome: "Servidora do Controle Interno" });
    }
    if (!estado.logado) return json(route, { detail: "Faça login." }, 401);
    if (caminho === "/api/me") return json(route, { id: 1, email: "servidor@seinfra.br", nome: "Servidora do Controle Interno" });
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
    if (caminho === "/api/conversas/5/documentos") return json(route, []);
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
