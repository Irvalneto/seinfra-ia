import { render, screen } from "@testing-library/react";
import { paragrafo } from "./paragrafo";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Painel } from "@/components/Painel";
import { PainelProvider, usePainel } from "@/lib/painel";
import type { Citacao, CitacaoNorma, CitacaoPagina } from "@/lib/tipos";

const json = (corpo: unknown, status = 200) =>
  new Response(JSON.stringify(corpo), { status, headers: { "Content-Type": "application/json" } });

const c125: CitacaoNorma = {
  norma_id: "lei-14133-2021", norma_titulo: "Lei nº 14.133/2021", rotulo: "Art. 125", artigo: "125",
  situacao: "vigente", nota_vigencia: "", fonte_url: "https://planalto/14133",
};
const c65: CitacaoNorma = {
  norma_id: "lei-8666-1993", norma_titulo: "Lei nº 8.666/1993", rotulo: "Art. 65", artigo: "65",
  situacao: "revogada", nota_vigencia: "Revogada pela Lei 14.133/2021.", fonte_url: "https://planalto/8666",
};
const fl3: CitacaoPagina = { documento_id: 4, nome: "processo-obra.pdf", pagina: 3 };

const parte = (c: CitacaoNorma, texto: string, parte = 1) => ({
  norma_id: c.norma_id, norma_titulo: c.norma_titulo, rotulo: c.rotulo, artigo: c.artigo, parte,
  hierarquia: ["TÍTULO III", "CAPÍTULO VII"], texto, situacao: c.situacao, nota_vigencia: c.nota_vigencia, fonte_url: c.fonte_url, score: 1,
});

function Origem({ alvo, citacoes }: { alvo: CitacaoNorma | CitacaoPagina | "lista"; citacoes: Citacao[] }) {
  const { abrir } = usePainel();
  return <a href="#x" onClick={(e) => { e.preventDefault(); abrir(alvo, citacoes); }}>origem</a>;
}

function montar(alvo: CitacaoNorma | CitacaoPagina | "lista", citacoes: Citacao[] = [alvo as Citacao]) {
  render(<PainelProvider><Origem alvo={alvo} citacoes={citacoes} /><Painel /></PainelProvider>);
  return userEvent.setup();
}

let f: ReturnType<typeof vi.fn>;
beforeEach(() => {
  f = vi.fn(async (url: string) => {
    if (url === "/api/normas/lei-14133-2021/dispositivos/125") return json([parte(c125, "Art. 125. Nas alterações unilaterais…"), parte(c125, "§ 1º Continuação.", 2)]);
    if (url === "/api/normas/lei-8666-1993/dispositivos/65") return json([parte(c65, "Art. 65. Os contratos…")]);
    if (url === "/api/documentos-enviados/4/paginas/3") return json({ documento_id: 4, numero: 3, texto: "Termo aditivo nº 2.", origem: "ocr_gemini" });
    if (url === "/api/documentos-enviados/4/paginas/5") return json({ documento_id: 4, numero: 5, texto: "Medição nº 3.", origem: "ocr_claude" });
    if (url === "/api/documentos-enviados/4/paginas/6") return json({ documento_id: 4, numero: 6, texto: "Medição nº 4.", origem: "ocr_omniroute" });
    return json({ detail: "não" }, 404);
  });
  vi.stubGlobal("fetch", f);
});
afterEach(() => vi.unstubAllGlobals());

describe("Painel", () => {
  it("sem nada aberto, explica o que aparece ali", () => {
    render(<PainelProvider><Painel /></PainelProvider>);
    expect(screen.getByText(/Clique numa remissão/)).toBeInTheDocument();
  });

  it("abre o dispositivo citado com texto, situação, trilha e fonte", async () => {
    const u = montar(c125);
    await u.click(screen.getByText("origem"));
    expect(await screen.findByText(paragrafo("Art. 125. Nas alterações unilaterais…"))).toBeInTheDocument();
    expect(screen.getByText(paragrafo("§ 1º Continuação."))).toBeInTheDocument();
    expect(screen.getByText("Art. 125.").tagName).toBe("STRONG");
    expect(screen.getByText("vigente")).toBeInTheDocument();
    expect(screen.getByText("TÍTULO III › CAPÍTULO VII")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Ver na fonte/ })).toHaveAttribute("href", "https://planalto/14133");
    expect(screen.getByRole("heading", { name: /Art\. 125/ })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Abrir no acervo" })).toHaveAttribute("href", "/acervo/lei-14133-2021?art=125");
  });

  it("norma revogada diz revogada por escrito, com a nota de vigência", async () => {
    const u = montar(c65);
    await u.click(screen.getByText("origem"));
    expect(await screen.findByText("revogada")).toBeInTheDocument();
    expect(screen.getByText("Revogada pela Lei 14.133/2021.")).toBeInTheDocument();
  });

  it("abre a folha do processo com a origem do texto", async () => {
    const u = montar(fl3);
    await u.click(screen.getByText("origem"));
    expect(await screen.findByText("Termo aditivo nº 2.")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "fls. 3" })).toBeInTheDocument();
    expect(screen.getByText(/processo-obra\.pdf/)).toBeInTheDocument();
    expect(screen.getByText(/OCR/)).toBeInTheDocument();
  });

  it("documento expirado (410) avisa que foi apagado", async () => {
    f.mockImplementation(async () => json({ detail: "O documento expirou e foi apagado." }, 410));
    const u = montar(fl3);
    await u.click(screen.getByText("origem"));
    expect(await screen.findByText("O documento expirou e foi apagado.")).toBeInTheDocument();
  });

  it("lista ambígua mostra todas as citações, cada uma abrindo a sua", async () => {
    const u = montar("lista", [c125, c65]);
    await u.click(screen.getByText("origem"));
    await u.click(screen.getByRole("button", { name: /Art\. 65/ }));
    expect(await screen.findByText(paragrafo("Art. 65. Os contratos…"))).toBeInTheDocument();
  });

  it("Esc fecha e devolve o foco ao link de origem", async () => {
    const u = montar(c125);
    const origem = screen.getByText("origem");
    await u.click(origem);
    await screen.findByText(paragrafo("Art. 125. Nas alterações unilaterais…"));
    expect(screen.getByRole("complementary")).toHaveAttribute("data-aberto", "true");
    await u.keyboard("{Escape}");
    expect(screen.getByRole("complementary")).toHaveAttribute("data-aberto", "false");
    expect(origem).toHaveFocus();
  });

  it("página lida pelo Claude aparece como OCR", async () => {
    const u = montar({ documento_id: 4, nome: "processo-obra.pdf", pagina: 5 });
    await u.click(screen.getByText("origem"));
    expect(await screen.findByText("Texto da página: OCR")).toBeInTheDocument();
  });

  it("página lida pelo OmniRoute aparece como OCR", async () => {
    const u = montar({ documento_id: 4, nome: "processo-obra.pdf", pagina: 6 });
    await u.click(screen.getByText("origem"));
    expect(await screen.findByText("Texto da página: OCR")).toBeInTheDocument();
  });
});
