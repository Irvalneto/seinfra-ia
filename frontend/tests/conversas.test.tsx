import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { nav, reiniciarNav } from "./navegacao";
import { Conversas } from "@/components/Conversas";
import { rotuloDia } from "@/lib/datas";

function resposta(status: number, corpo?: unknown) {
  return corpo === undefined ? new Response(null, { status })
    : new Response(JSON.stringify(corpo), { status, headers: { "Content-Type": "application/json" } });
}

const LISTA = [
  { id: 9, titulo: "Limite de aditivo em obra", atualizada_em: "2026-12-04T10:00:00-03:00" },
  { id: 8, titulo: "Prazo do GEO-Obras", atualizada_em: "2026-12-04T08:00:00-03:00" },
  { id: 5, titulo: "Medição sem ART", atualizada_em: "2026-12-03T17:00:00-03:00" },
  { id: 2, titulo: "Um título muito longo ".repeat(10).trim(), atualizada_em: "2026-11-20T09:00:00-03:00" },
];

let f: ReturnType<typeof vi.fn>;

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true, now: new Date("2026-12-04T15:00:00-03:00") });
  reiniciarNav("/c/9");
  f = vi.fn(async (url: string, init?: RequestInit) => {
    if (url === "/api/conversas" && init?.method === "POST") return resposta(200, { id: 12, titulo: "Nova consulta", atualizada_em: "2026-12-04T15:00:00-03:00" });
    if (init?.method === "DELETE") return resposta(204);
    return resposta(200, LISTA);
  });
  vi.stubGlobal("fetch", f);
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("rotuloDia", () => {
  it("diz Hoje, Ontem ou a data dd/mm/aaaa", () => {
    const hoje = new Date("2026-12-04T15:00:00-03:00");
    expect(rotuloDia("2026-12-04T01:00:00-03:00", hoje)).toBe("Hoje");
    expect(rotuloDia("2026-12-03T23:59:00-03:00", hoje)).toBe("Ontem");
    expect(rotuloDia("2026-11-20T09:00:00-03:00", hoje)).toBe("20/11/2026");
  });
});

describe("Conversas", () => {
  it("agrupa por dia na ordem da API e marca a atual", async () => {
    render(<Conversas atual={9} />);
    const grupos = await screen.findAllByRole("group");
    expect(grupos.map((g) => g.getAttribute("aria-label"))).toEqual(["Hoje", "Ontem", "20/11/2026"]);
    expect(within(grupos[0]).getAllByRole("link").map((l) => l.textContent)).toEqual(["Limite de aditivo em obra", "Prazo do GEO-Obras"]);
    expect(screen.getByRole("link", { name: "Limite de aditivo em obra" })).toHaveAttribute("aria-current", "page");
  });

  it("Nova consulta cria a conversa e abre", async () => {
    const u = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    render(<Conversas atual={9} />);
    await u.click(screen.getByRole("button", { name: "Nova consulta" }));
    await vi.waitFor(() => expect(nav.push).toHaveBeenCalledWith("/c/12"));
    expect(f.mock.calls.some(([u, i]) => u === "/api/conversas" && (i as RequestInit)?.method === "POST")).toBe(true);
  });

  it("apagar pede confirmação inline com o aviso sobre os anexos", async () => {
    const u = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    render(<Conversas atual={9} />);
    await screen.findAllByRole("group");
    await u.click(screen.getByRole("button", { name: "Apagar a conversa Prazo do GEO-Obras" }));
    expect(screen.getByText("Os processos anexados também serão apagados.")).toBeInTheDocument();
    expect(f.mock.calls.some(([, i]) => (i as RequestInit)?.method === "DELETE")).toBe(false);
    await u.click(screen.getByRole("button", { name: "Cancelar" }));
    expect(screen.queryByText("Os processos anexados também serão apagados.")).not.toBeInTheDocument();
  });

  it("apagar a conversa aberta chama DELETE e sai dela", async () => {
    const u = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    render(<Conversas atual={9} />);
    await screen.findAllByRole("group");
    await u.click(screen.getByRole("button", { name: "Apagar a conversa Limite de aditivo em obra" }));
    await u.click(screen.getByRole("button", { name: "Apagar" }));
    await vi.waitFor(() => expect(nav.replace).toHaveBeenCalledWith("/"));
    expect(f.mock.calls.some(([u, i]) => u === "/api/conversas/9" && (i as RequestInit)?.method === "DELETE")).toBe(true);
    expect(screen.queryByRole("link", { name: "Limite de aditivo em obra" })).not.toBeInTheDocument();
  });

  it("título longo vai inteiro no title", async () => {
    render(<Conversas atual={9} />);
    const longo = LISTA[3].titulo;
    expect(await screen.findByRole("link", { name: longo })).toHaveAttribute("title", longo);
  });
});
