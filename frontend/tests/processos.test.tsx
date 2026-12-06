import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Anexar } from "@/components/Anexar";
import { Painel } from "@/components/Painel";
import { Processos } from "@/components/Processos";
import { api, ErroApi } from "@/lib/api";
import { PainelProvider } from "@/lib/painel";
import { useProcessos } from "@/lib/processos";
import type { DocumentoEnviado } from "@/lib/tipos";

const json = (corpo: unknown, status = 200) =>
  new Response(JSON.stringify(corpo), { status, headers: { "Content-Type": "application/json" } });

const doc = (d: Partial<DocumentoEnviado>): DocumentoEnviado => ({
  id: 1, conversa_id: 5, nome_original: "processo.pdf", tipo: "pdf", tamanho_bytes: 1000, paginas_total: 480,
  paginas_processadas: 0, status: "recebido", erro: null, criado_em: "2026-12-04T10:00:00-03:00",
  expira_em: "2027-03-04T10:00:00-03:00", ...d,
});

function Area() {
  const p = useProcessos(5);
  return (
    <PainelProvider>
      <Anexar aoEscolher={p.enviar} erro={p.erroEnvio} enviando={p.enviando} />
      <Processos processos={p} />
      <Painel />
    </PainelProvider>
  );
}

let lista: DocumentoEnviado[];
let f: ReturnType<typeof vi.fn>;
const arquivo = (nome: string) => new File(["%PDF"], nome, { type: nome.endsWith(".pdf") ? "application/pdf" : "application/octet-stream" });

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  lista = [];
  f = vi.fn(async (url: string, init?: RequestInit) => {
    if (url === "/api/conversas/5/documentos") return json(lista);
    if (url.endsWith("/reprocessar")) return json({ ok: true }, 202);
    if (url === "/api/documentos-enviados/1" && init?.method === "DELETE") return new Response(null, { status: 204 });
    if (url === "/api/documentos-enviados/1") return json({ ...lista[0], sumario: [{ peca: "Termo aditivo nº 2", paginas: "3-7", observacao: "" }] });
    if (url === "/api/documentos-enviados/1/paginas/3") return json({ documento_id: 1, numero: 3, texto: "Termo aditivo.", origem: "texto" });
    return json({ detail: "?" }, 404);
  });
  vi.stubGlobal("fetch", f);
});
afterEach(() => {
  vi.restoreAllMocks();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const usuario = () => userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
const listagens = () => f.mock.calls.filter(([u]) => u === "/api/conversas/5/documentos").length;

describe("processos anexados", () => {
  it("upload recusado mostra a mensagem da API junto ao botão e não cria item", async () => {
    vi.spyOn(api, "upload").mockRejectedValue(new ErroApi(413, "O arquivo passa do limite de 200 MB."));
    render(<Area />);
    await usuario().upload(screen.getByLabelText("Anexar processo"), arquivo("grande.pdf"));
    expect(await screen.findByRole("alert")).toHaveTextContent("O arquivo passa do limite de 200 MB.");
    expect(screen.queryByRole("listitem")).not.toBeInTheDocument();
  });

  it("tipo não aceito é recusado no navegador", async () => {
    const upload = vi.spyOn(api, "upload");
    render(<Area />);
    await userEvent.setup({ applyAccept: false, advanceTimers: vi.advanceTimersByTime }).upload(screen.getByLabelText("Anexar processo"), arquivo("planilha.xlsx"));
    expect(await screen.findByRole("alert")).toHaveTextContent("Envie PDF ou DOCX.");
    expect(upload).not.toHaveBeenCalled();
  });

  it("upload aceito mostra Recebido e acompanha até ficar pronto", async () => {
    vi.spyOn(api, "upload").mockImplementation(async () => {
      lista = [doc({})];
      return lista[0];
    });
    render(<Area />);
    await usuario().upload(screen.getByLabelText("Anexar processo"), arquivo("processo.pdf"));
    expect(await screen.findByText(/Recebido/)).toBeInTheDocument();
    lista = [doc({ status: "processando", paginas_processadas: 120 })];
    await act(() => vi.advanceTimersByTimeAsync(3000));
    expect(await screen.findByText("Processando 120 de 480 páginas")).toBeInTheDocument();
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "120");
    lista = [doc({ status: "pronto", paginas_processadas: 480 })];
    await act(() => vi.advanceTimersByTimeAsync(3000));
    expect(await screen.findByText(/Pronto/)).toBeInTheDocument();
    const depois = listagens();
    await act(() => vi.advanceTimersByTimeAsync(9000));
    expect(listagens()).toBe(depois);
  });

  it("uma sondagem que falha não para o acompanhamento", async () => {
    lista = [doc({ status: "processando", paginas_processadas: 120 })];
    render(<Area />);
    expect(await screen.findByText("Processando 120 de 480 páginas")).toBeInTheDocument();
    f.mockImplementationOnce(async () => json({ detail: "Bad Gateway" }, 502));
    await act(() => vi.advanceTimersByTimeAsync(3000));
    lista = [doc({ status: "pronto", paginas_processadas: 480 })];
    await act(() => vi.advanceTimersByTimeAsync(3000));
    expect(await screen.findByText(/Pronto/)).toBeInTheDocument();
  });

  it("parcial mostra o motivo e permite reprocessar", async () => {
    lista = [doc({ status: "parcial", paginas_processadas: 480, erro: "3 páginas sem OCR." })];
    render(<Area />);
    expect(await screen.findByText("Parcial — 3 páginas sem OCR.")).toBeInTheDocument();
    await usuario().click(screen.getByRole("button", { name: "Reprocessar" }));
    expect(f.mock.calls.some(([u, i]) => u === "/api/documentos-enviados/1/reprocessar" && (i as RequestInit).method === "POST")).toBe(true);
  });

  it("Ver peças lista o sumário e cada folha abre no painel", async () => {
    lista = [doc({ status: "pronto", paginas_processadas: 480 })];
    render(<Area />);
    const u = usuario();
    await u.click(await screen.findByRole("button", { name: "Ver peças" }));
    const peca = await screen.findByText("Termo aditivo nº 2");
    await u.click(within(peca.closest("li")!).getByRole("button", { name: "fls. 3" }));
    expect(await screen.findByText("Termo aditivo.")).toBeInTheDocument();
  });

  it("remover pede confirmação e tira o item", async () => {
    lista = [doc({ status: "pronto", paginas_processadas: 480 })];
    render(<Area />);
    const u = usuario();
    await u.click(await screen.findByRole("button", { name: "Remover processo.pdf" }));
    expect(f.mock.calls.some(([, i]) => (i as RequestInit)?.method === "DELETE")).toBe(false);
    lista = [];
    await u.click(screen.getByRole("button", { name: "Remover" }));
    await vi.waitFor(() => expect(screen.queryByText("processo.pdf")).not.toBeInTheDocument());
  });
});
