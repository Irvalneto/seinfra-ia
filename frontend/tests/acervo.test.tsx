import { render, screen, within } from "@testing-library/react";
import { paragrafo } from "./paragrafo";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { nav, reiniciarNav } from "./navegacao";
import { LeitorNorma, ListaNormas } from "@/components/Acervo";

const json = (corpo: unknown, status = 200) =>
  new Response(JSON.stringify(corpo), { status, headers: { "Content-Type": "application/json" } });

const NORMAS = [
  { id: "lei-14133-2021", titulo: "Lei nº 14.133, de 1º de abril de 2021", tipo: "Lei", numero: "14133", ano: 2021, orgao: "União", ementa: "Lei de Licitações e Contratos Administrativos.", situacao: "vigente", nota_vigencia: "" },
  { id: "lei-8666-1993", titulo: "Lei nº 8.666, de 21 de junho de 1993", tipo: "Lei", numero: "8666", ano: 1993, orgao: "União", ementa: "Regulamenta o art. 37 da Constituição.", situacao: "revogada", nota_vigencia: "Revogada pela Lei 14.133/2021." },
  { id: "in-22-2021-tcmpa", titulo: "Instrução Normativa nº 22/2021/TCMPA", tipo: "Instrução Normativa", numero: "22", ano: 2021, orgao: "TCM-PA", ementa: "GEO-Obras.", situacao: "vigente", nota_vigencia: "" },
  { id: "lei-pa-1", titulo: "Lei Estadual nº 1", tipo: "Lei", numero: "1", ano: 2000, orgao: "Pará", ementa: "Estadual.", situacao: "vigente", nota_vigencia: "" },
];

const COMPLETA = {
  ...NORMAS[0], fonte_url: "https://planalto/14133",
  dispositivos: [{ rotulo: "Art. 6", artigo: "6", hierarquia: [] }, { rotulo: "Art. 125", artigo: "125", hierarquia: ["CAPÍTULO VII"] }],
};
const parte = (artigo: string, texto: string) => ({
  norma_id: "lei-14133-2021", norma_titulo: COMPLETA.titulo, rotulo: `Art. ${artigo}`, artigo, parte: 1, hierarquia: [],
  texto, situacao: "vigente", nota_vigencia: "", fonte_url: COMPLETA.fonte_url, score: 1,
});

beforeEach(() => {
  reiniciarNav("/acervo");
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    if (url === "/api/normas") return json(NORMAS);
    if (url === "/api/normas/lei-14133-2021") return json(COMPLETA);
    if (url === "/api/normas/lei-14133-2021/dispositivos/125") return json([parte("125", "Art. 125. Nas alterações unilaterais…")]);
    if (url === "/api/normas/lei-14133-2021/dispositivos/6") return json([parte("6", "Art. 6º Para os fins desta Lei…")]);
    return json({ detail: "Norma não encontrada." }, 404);
  }));
});
afterEach(() => vi.unstubAllGlobals());

describe("lista do acervo", () => {
  it("agrupa por órgão, TCM-PA primeiro", async () => {
    render(<ListaNormas />);
    const grupos = await screen.findAllByRole("region");
    expect(grupos.map((g) => g.getAttribute("aria-label"))).toEqual(["TCM-PA", "União", "Pará"]);
    expect(within(grupos[1]).getAllByRole("link")).toHaveLength(2);
  });

  it("filtra por número com ou sem ponto", async () => {
    const u = userEvent.setup();
    render(<ListaNormas />);
    await screen.findAllByRole("region");
    await u.type(screen.getByRole("searchbox", { name: "Filtrar normas" }), "14.133");
    expect(screen.getAllByRole("link").map((l) => l.textContent)).toEqual([expect.stringContaining("Lei nº 14.133")]);
  });

  it("norma revogada diz revogada", async () => {
    render(<ListaNormas />);
    const link = await screen.findByRole("link", { name: /Lei nº 8\.666/ });
    expect(within(link.closest("li")!).getByText("revogada")).toBeInTheDocument();
  });
});

describe("leitor de norma", () => {
  it("?art=125 abre direto o artigo", async () => {
    reiniciarNav("/acervo/lei-14133-2021", "art=125");
    render(<LeitorNorma normaId="lei-14133-2021" />);
    expect(await screen.findByText(paragrafo("Art. 125. Nas alterações unilaterais…"))).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Art. 125" })).toHaveAttribute("aria-current", "true");
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Lei nº 14.133");
    expect(screen.getByRole("link", { name: /Ver na fonte/ })).toHaveAttribute("href", "https://planalto/14133");
  });

  it("sem art abre o primeiro e trocar de artigo atualiza o endereço", async () => {
    reiniciarNav("/acervo/lei-14133-2021");
    render(<LeitorNorma normaId="lei-14133-2021" />);
    expect(await screen.findByText(paragrafo("Art. 6º Para os fins desta Lei…"))).toBeInTheDocument();
    expect(screen.getByText("Art. 6º").tagName).toBe("STRONG");
    await userEvent.click(screen.getByRole("link", { name: "Art. 125" }));
    expect(nav.replace).toHaveBeenCalledWith("/acervo/lei-14133-2021?art=125", { scroll: false });
  });

  it("norma inexistente avisa e oferece a volta", async () => {
    reiniciarNav("/acervo/nao-existe");
    render(<LeitorNorma normaId="nao-existe" />);
    expect(await screen.findByText("Norma não encontrada.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Voltar ao acervo/ })).toHaveAttribute("href", "/acervo");
  });

  it("a volta ao acervo usa ícone desenhado, não seta de texto", async () => {
    reiniciarNav("/acervo/lei-14133-2021", "art=125");
    render(<LeitorNorma normaId="lei-14133-2021" />);
    const volta = await screen.findByRole("link", { name: "Voltar ao acervo" });
    expect(volta.textContent).toBe("Voltar ao acervo");
    expect(volta.querySelector("svg")).not.toBeNull();
  });
});
