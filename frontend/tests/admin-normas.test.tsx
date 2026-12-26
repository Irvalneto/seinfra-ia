import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { nav, reiniciarNav } from "./navegacao";
import { AdminNormas } from "@/components/AdminNormas";
import { NovaNorma } from "@/components/NovaNorma";
import { RelatorioNorma } from "@/components/RelatorioNorma";
import { api } from "@/lib/api";
import { montarFicha, ROTULO_STATUS, sondar } from "@/lib/normasEnviadas";

function resposta(status: number, corpo?: unknown) {
  return new Response(corpo === undefined ? null : JSON.stringify(corpo),
    { status, headers: { "Content-Type": "application/json" } });
}

const DETALHE = {
  id: "in-9-2026-tcmpa", ficha: { titulo: "Instrução Normativa nº 9/2026/TCMPA", orgao: "TCM-PA", tipo: "Instrução Normativa",
    numero: "9", ano: 2026, situacao: "vigente", ementa: "", nota_vigencia: "", apelidos: [], ocr: false, colunas: 1 },
  nome_original: "in.pdf", status: "aguardando_aprovacao", erro: null,
  relatorio: { norma_id: "in-9-2026-tcmpa", n_dispositivos: 3, n_artigos: 2, ultimo_artigo: 2, lacunas: [], paginas_sem_texto: [], alertas: [] },
  dispositivos: [{ rotulo: "Preâmbulo", inicio: "INSTRUÇÃO NORMATIVA" }, { rotulo: "Art. 1º", inicio: "Fica instituído o controle." },
    { rotulo: "Art. 2º", inicio: "Esta Instrução entra em vigor." }],
  criado_em: "2026-12-06T10:00:00Z", atualizado_em: "2026-12-06T10:01:00Z",
};

beforeEach(() => reiniciarNav("/admin/normas"));
afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("normas enviadas — regras", () => {
  it("dá nome em palavras a cada status", () => {
    expect(ROTULO_STATUS).toEqual({
      convertendo: "Convertendo…", aguardando_aprovacao: "Aguardando sua conferência", erro: "Erro na conversão",
      indexando: "Entrando no acervo…", erro_cota: "Cota do Gemini esgotada", aprovada: "No acervo",
    });
    expect(sondar(["aprovada", "convertendo"])).toBe(true);
    expect(sondar(["aprovada", "erro", "aguardando_aprovacao"])).toBe(false);
  });

  it("monta a ficha com apelidos em lista e o ano como número", () => {
    expect(montarFicha({ id: "in-9-2026", titulo: " IN 9 ", tipo: "Instrução Normativa", numero: "9", ano: "2026",
      orgao: "TCM-PA", situacao: "vigente", ementa: "", nota_vigencia: "", apelidos: "IN 9, , IN nove ", ocr: true,
      duasColunas: true })).toEqual({ id: "in-9-2026", titulo: "IN 9", tipo: "Instrução Normativa", numero: "9", ano: 2026,
      orgao: "TCM-PA", situacao: "vigente", ementa: "", nota_vigencia: "", apelidos: ["IN 9", "IN nove"], ocr: true, colunas: "auto" });
  });
});

describe("nova norma", () => {
  it("sugere o identificador a partir de tipo, número e ano, e envia a ficha", async () => {
    vi.stubGlobal("fetch", vi.fn(async (url: string) =>
      url.startsWith("/api/admin/normas/sugerir-id") ? resposta(200, { id: "instrucao-normativa-9-2026" }) : resposta(404)));
    const upload = vi.spyOn(api, "upload").mockResolvedValue({ id: "instrucao-normativa-9-2026", status: "convertendo" });
    const aoEnviar = vi.fn();
    const u = userEvent.setup();
    render(<NovaNorma aoEnviar={aoEnviar} />);
    await u.type(screen.getByLabelText("Título"), "Instrução Normativa nº 9/2026/TCMPA");
    await u.type(screen.getByLabelText("Tipo"), "Instrução Normativa");
    await u.type(screen.getByLabelText("Número"), "9");
    await u.type(screen.getByLabelText("Ano"), "2026");
    await vi.waitFor(() => expect(screen.getByLabelText("Identificador")).toHaveValue("instrucao-normativa-9-2026"));
    await u.selectOptions(screen.getByLabelText("Órgão"), "TCM-PA");
    await u.type(screen.getByLabelText(/Apelidos/), "IN 9, IN nove");
    await u.upload(screen.getByLabelText("PDF da norma"), new File(["%PDF-1.7"], "in.pdf", { type: "application/pdf" }));
    await u.click(screen.getByRole("button", { name: "Enviar para conversão" }));
    await vi.waitFor(() => expect(aoEnviar).toHaveBeenCalled());
    const [caminho, , , campos] = upload.mock.calls[0];
    expect(caminho).toBe("/api/admin/normas");
    const ficha = JSON.parse((campos as Record<string, string>).ficha);
    expect(ficha).toMatchObject({ id: "instrucao-normativa-9-2026", orgao: "TCM-PA", ano: 2026, apelidos: ["IN 9", "IN nove"], colunas: 1 });
  });

  it("não envia sem PDF e mostra o motivo", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => resposta(200, { id: "x" })));
    const upload = vi.spyOn(api, "upload");
    const u = userEvent.setup();
    render(<NovaNorma aoEnviar={() => {}} />);
    await u.click(screen.getByRole("button", { name: "Enviar para conversão" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Escolha o PDF da norma.");
    expect(upload).not.toHaveBeenCalled();
  });
});

describe("relatório da norma", () => {
  it("mostra o relatório e aprova", async () => {
    const f = vi.fn(async (url: string, init?: RequestInit) =>
      init?.method === "POST" ? resposta(202, { ok: true }) : resposta(200, DETALHE));
    vi.stubGlobal("fetch", f);
    const u = userEvent.setup();
    render(<RelatorioNorma id="in-9-2026-tcmpa" />);
    expect(await screen.findByText("Aguardando sua conferência")).toBeInTheDocument();
    expect(screen.getByText("Art. 1º")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Baixar .md" })).toHaveAttribute("href", "/api/admin/normas/in-9-2026-tcmpa/markdown");
    await u.click(screen.getByRole("button", { name: "Aprovar e incluir no acervo" }));
    await vi.waitFor(() => expect(f).toHaveBeenCalledWith("/api/admin/normas/in-9-2026-tcmpa/aprovar", expect.objectContaining({ method: "POST" })));
  });

  it("sem artigos, Aprovar fica desabilitado e o motivo aparece", async () => {
    const semArtigos = { ...DETALHE, relatorio: { ...DETALHE.relatorio, n_artigos: 0, alertas: ["Nenhum artigo detectado"] } };
    vi.stubGlobal("fetch", vi.fn(async () => resposta(200, semArtigos)));
    render(<RelatorioNorma id="in-9-2026-tcmpa" />);
    expect(await screen.findByRole("button", { name: "Aprovar e incluir no acervo" })).toBeDisabled();
    expect(screen.getByText(/A conversão não encontrou artigos/)).toBeInTheDocument();
  });

  it("descartar pede confirmação e volta para a lista", async () => {
    const f = vi.fn(async (_url: string, init?: RequestInit) =>
      init?.method === "DELETE" ? resposta(204) : resposta(200, DETALHE));
    vi.stubGlobal("fetch", f);
    const u = userEvent.setup();
    render(<RelatorioNorma id="in-9-2026-tcmpa" />);
    await u.click(await screen.findByRole("button", { name: "Descartar" }));
    expect(f).not.toHaveBeenCalledWith(expect.anything(), expect.objectContaining({ method: "DELETE" }));
    await u.click(screen.getByRole("button", { name: "Confirmar descarte" }));
    await vi.waitFor(() => expect(nav.replace).toHaveBeenCalledWith("/admin/normas"));
  });

  it("com a cota esgotada oferece tentar de novo", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => resposta(200, { ...DETALHE, status: "erro_cota" })));
    render(<RelatorioNorma id="in-9-2026-tcmpa" />);
    expect(await screen.findByRole("button", { name: "Tentar de novo" })).toBeEnabled();
    expect(screen.queryByRole("button", { name: "Descartar" })).toBeInTheDocument();
  });
});

describe("acompanhamento", () => {
  afterEach(() => vi.useRealTimers());

  it("uma falha de rede no meio da conversão não para o acompanhamento do relatório", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const respostas = [resposta(200, { ...DETALHE, status: "convertendo", relatorio: null, dispositivos: null }),
      resposta(502), resposta(200, DETALHE)];
    vi.stubGlobal("fetch", vi.fn(async () => respostas.shift() ?? resposta(200, DETALHE)));
    render(<RelatorioNorma id="in-9-2026-tcmpa" />);
    expect(await screen.findByText("Convertendo…")).toBeInTheDocument();
    await vi.advanceTimersByTimeAsync(3000);
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    await vi.advanceTimersByTimeAsync(3000);
    expect(await screen.findByText("Aguardando sua conferência")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("uma falha de rede não para o acompanhamento da lista", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const item = { id: "in-9-2026-tcmpa", titulo: "IN 9", orgao: "TCM-PA", erro: null,
      criado_em: "2026-12-06T10:00:00Z", atualizado_em: "2026-12-06T10:01:00Z" };
    const respostas = [resposta(200, [{ ...item, status: "convertendo" }]), resposta(502),
      resposta(200, [{ ...item, status: "aguardando_aprovacao" }])];
    vi.stubGlobal("fetch", vi.fn(async (url: string) =>
      url === "/api/admin/normas" ? (respostas.shift() ?? resposta(200, [])) : resposta(404)));
    render(<AdminNormas />);
    expect(await screen.findByText("Convertendo…")).toBeInTheDocument();
    await vi.advanceTimersByTimeAsync(3000);
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    await vi.advanceTimersByTimeAsync(3000);
    expect(await screen.findByText("Aguardando sua conferência")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});
