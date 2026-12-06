import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useConversa } from "@/lib/conversa";
import { lerRascunho } from "@/lib/sessao";

const json = (corpo: unknown, status = 200) =>
  new Response(JSON.stringify(corpo), { status, headers: { "Content-Type": "application/json" } });
const sse = (corpo: string) => new Response(corpo, { status: 200, headers: { "Content-Type": "text/event-stream" } });
const ev = (nome: string, dados: unknown) => `event: ${nome}\ndata: ${JSON.stringify(dados)}\n\n`;
const fim = (resposta: string, completa = true, extra = {}) =>
  ev("fim", { resposta, citacoes: [], avisos: [], documentos: [], completa, ...extra });

let respostas: string[];
let f: ReturnType<typeof vi.fn>;

beforeEach(() => {
  respostas = [];
  f = vi.fn(async (url: string, init?: RequestInit) => {
    if (init?.method === "POST") return sse(respostas.shift() ?? "");
    return json({ id: 5, titulo: "t", atualizada_em: "", mensagens: [] });
  });
  vi.stubGlobal("fetch", f);
});
afterEach(() => vi.unstubAllGlobals());

async function iniciar() {
  const h = renderHook(() => useConversa(5));
  await vi.waitFor(() => expect(h.result.current.carregada).toBe(true));
  return h;
}

describe("useConversa", () => {
  it("acumula os pedaços de texto e fecha com a resposta final", async () => {
    respostas.push(ev("texto", { texto: "O limite " }) + ev("texto", { texto: "é 25%." }) + fim("O limite é 25%.", true, { citacoes: [{ norma_id: "l", norma_titulo: "L", rotulo: "Art. 125", artigo: "125", situacao: "vigente", nota_vigencia: "", fonte_url: "" }] }));
    const { result } = await iniciar();
    await act(() => result.current.enviar("Qual o limite?", "consulta"));
    const [p, r] = result.current.mensagens;
    expect(p).toMatchObject({ papel: "usuario", conteudo: "Qual o limite?" });
    expect(r).toMatchObject({ papel: "assistente", conteudo: "O limite é 25%." });
    expect(r.citacoes).toHaveLength(1);
    expect(result.current.emAndamento).toBe(false);
    expect(result.current.erro).toBe("");
  });

  it("traduz a ferramenta em etapa", async () => {
    let soltar!: () => void;
    const pronto = new Promise<void>((ok) => (soltar = ok));
    f.mockImplementationOnce(async () => json({ id: 5, mensagens: [] }));
    f.mockImplementationOnce(async () => new Response(new ReadableStream({
      async start(c) {
        c.enqueue(new TextEncoder().encode(ev("ferramenta", { nome: "buscar_no_processo", args: {} })));
        await pronto;
        c.enqueue(new TextEncoder().encode(fim("ok")));
        c.close();
      },
    }), { status: 200 }));
    const { result } = await iniciar();
    let envio!: Promise<void>;
    act(() => { envio = result.current.enviar("p", null); });
    await vi.waitFor(() => expect(result.current.etapa).toBe("Lendo o processo…"));
    soltar();
    await act(() => envio);
    expect(result.current.etapa).toBe("");
  });

  it("fim incompleto mantém o parcial e mostra o erro do backend", async () => {
    respostas.push(ev("texto", { texto: "Parcial" }) + ev("erro", { mensagem: "O serviço de IA está sobrecarregado. Tente de novo.", temporario: true }) + fim("", false));
    const { result } = await iniciar();
    await act(() => result.current.enviar("p", null));
    expect(result.current.mensagens[1].conteudo).toBe("Parcial");
    expect(result.current.erro).toBe("O serviço de IA está sobrecarregado. Tente de novo.");
  });

  it("fluxo cortado sem fim mostra a interrupção e tentar de novo reenvia", async () => {
    respostas.push(ev("texto", { texto: "Meia resp" }));
    respostas.push(ev("texto", { texto: "Inteira." }) + fim("Inteira."));
    const { result } = await iniciar();
    await act(() => result.current.enviar("Pergunta X", "analise"));
    expect(result.current.erro).toBe("A resposta foi interrompida.");
    expect(result.current.mensagens[1].conteudo).toBe("Meia resp");
    await act(() => result.current.tentarDeNovo());
    const posts = f.mock.calls.filter(([, i]) => (i as RequestInit)?.method === "POST");
    expect(posts).toHaveLength(2);
    expect(JSON.parse((posts[1][1] as RequestInit).body as string)).toEqual({ texto: "Pergunta X", modo: "analise" });
    expect(result.current.mensagens.map((m) => m.conteudo)).toEqual(["Pergunta X", "Inteira."]);
    expect(result.current.erro).toBe("");
  });

  it("parar aborta e anota que foi interrompida pelo usuário", async () => {
    f.mockImplementationOnce(async () => json({ id: 5, mensagens: [] }));
    f.mockImplementationOnce(async (_u: string, init: RequestInit) => new Response(new ReadableStream({
      start(c) {
        c.enqueue(new TextEncoder().encode(ev("texto", { texto: "Começo" })));
        init.signal!.addEventListener("abort", () => c.error(new DOMException("abortado", "AbortError")));
      },
    }), { status: 200 }));
    const { result } = await iniciar();
    let envio!: Promise<void>;
    act(() => { envio = result.current.enviar("p", null); });
    await vi.waitFor(() => expect(result.current.mensagens[1]?.conteudo).toBe("Começo"));
    act(() => result.current.parar());
    await act(() => envio);
    expect(result.current.emAndamento).toBe(false);
    expect(result.current.erro).toBe("");
    expect(result.current.mensagens[1].avisos).toContain("Resposta interrompida por você.");
  });

  it("401 ao enviar devolve a pergunta ao rascunho para depois do login", async () => {
    f.mockImplementation(async (_url: string, init?: RequestInit) =>
      init?.method === "POST" ? json({ detail: "Faça login." }, 401) : json({ id: 5, titulo: "t", mensagens: [] }));
    const { result } = await iniciar();
    sessionStorage.clear();
    await act(() => result.current.enviar("Qual o limite do aditivo?", "consulta"));
    expect(lerRascunho(5)).toBe("Qual o limite do aditivo?");
  });

  it("fim incompleto ainda mostra os avisos que vêm no fim", async () => {
    respostas.push(ev("texto", { texto: "Parcial" }) + fim("", false, { avisos: ["Resposta gerada pelo modelo reserva."] }));
    const { result } = await iniciar();
    await act(() => result.current.enviar("p", null));
    expect(result.current.mensagens[1].avisos).toContain("Resposta gerada pelo modelo reserva.");
    expect(result.current.erro).not.toBe("");
  });

  it("pergunta enviada antes de a conversa carregar entra depois do histórico", async () => {
    let carregar!: () => void;
    const historico = [
      { papel: "usuario", conteudo: "antiga", citacoes: [], avisos: [], modo: null, criada_em: "" },
      { papel: "assistente", conteudo: "resposta antiga", citacoes: [], avisos: [], modo: null, criada_em: "" },
    ];
    f.mockImplementation(async (_url: string, init?: RequestInit) => {
      if (init?.method === "POST") return sse(ev("texto", { texto: "nova" }) + fim("nova"));
      await new Promise<void>((ok) => (carregar = ok));
      return json({ id: 5, titulo: "t", mensagens: historico });
    });
    const { result } = renderHook(() => useConversa(5));
    let envio!: Promise<void>;
    act(() => { envio = result.current.enviar("p", null); });
    await vi.waitFor(() => expect(carregar).toBeDefined());
    carregar();
    await act(() => envio);
    expect(result.current.mensagens.map((m) => m.conteudo)).toEqual(["antiga", "resposta antiga", "p", "nova"]);
  });
});
