import { afterEach, describe, expect, it, vi } from "vitest";
import { api, aoExpirarSessao, ErroApi, perguntar } from "@/lib/api";

function resposta(status: number, corpo: unknown) {
  return new Response(JSON.stringify(corpo), { status, headers: { "Content-Type": "application/json" } });
}

afterEach(() => {
  vi.unstubAllGlobals();
  aoExpirarSessao(null);
});

describe("api", () => {
  it("transforma o detail da API em ErroApi", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => resposta(404, { detail: "Conversa não encontrada." })));
    await expect(api.get("/api/conversas/9")).rejects.toMatchObject({ status: 404, message: "Conversa não encontrada." });
    await expect(api.get("/api/conversas/9")).rejects.toBeInstanceOf(ErroApi);
  });

  it("usa a primeira msg quando o detail é uma lista (422)", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => resposta(422, { detail: [{ msg: "Campo obrigatório" }, { msg: "outro" }] })));
    await expect(api.post("/api/conversas", {})).rejects.toMatchObject({ status: 422, message: "Campo obrigatório" });
  });

  it("avisa a sessão expirada em qualquer 401", async () => {
    const expirou = vi.fn();
    aoExpirarSessao(expirou);
    vi.stubGlobal("fetch", vi.fn(async () => resposta(401, { detail: "Faça login." })));
    await expect(api.delete("/api/conversas/1")).rejects.toMatchObject({ status: 401 });
    expect(expirou).toHaveBeenCalledTimes(1);
  });

  it("devolve o JSON e manda cookie e corpo JSON", async () => {
    const f = vi.fn(async () => resposta(201, { id: 3 }));
    vi.stubGlobal("fetch", f);
    expect(await api.post<{ id: number }>("/api/conversas", { titulo: "x" })).toEqual({ id: 3 });
    const [url, init] = f.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("/api/conversas");
    expect(init.method).toBe("POST");
    expect(init.credentials).toBe("same-origin");
    expect(init.body).toBe('{"titulo":"x"}');
  });

  it("204 devolve undefined", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(null, { status: 204 })));
    expect(await api.delete("/api/conversas/1")).toBeUndefined();
  });

  it("perguntar entrega os eventos do SSE", async () => {
    const corpo = 'event: texto\ndata: {"texto":"oi"}\n\nevent: fim\ndata: {"resposta":"oi","citacoes":[],"avisos":[],"documentos":[],"completa":true}\n\n';
    const f = vi.fn(async () => new Response(corpo, { status: 200, headers: { "Content-Type": "text/event-stream" } }));
    vi.stubGlobal("fetch", f);
    const tipos: string[] = [];
    for await (const e of perguntar(5, "pergunta", "consulta", new AbortController().signal)) tipos.push(e.tipo);
    expect(tipos).toEqual(["texto", "fim"]);
    const [url, init] = f.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("/api/conversas/5/mensagens");
    expect(JSON.parse(init.body as string)).toEqual({ texto: "pergunta", modo: "consulta" });
  });

  it("perguntar lança ErroApi quando a API recusa antes do fluxo", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => resposta(404, { detail: "Conversa não encontrada." })));
    const it = perguntar(5, "p", null, new AbortController().signal);
    await expect(it.next()).rejects.toMatchObject({ status: 404 });
  });
});
