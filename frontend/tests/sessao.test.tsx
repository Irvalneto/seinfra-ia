import { render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { nav, reiniciarNav } from "./navegacao";
import { api } from "@/lib/api";
import { guardarRascunho, lerRascunho, SessaoProvider, useSessao } from "@/lib/sessao";

function resposta(status: number, corpo: unknown) {
  return new Response(JSON.stringify(corpo), { status, headers: { "Content-Type": "application/json" } });
}

function Nome() {
  const { usuario } = useSessao();
  return <p>{usuario ? usuario.nome : "carregando"}</p>;
}

beforeEach(() => {
  reiniciarNav("/c/5");
  sessionStorage.clear();
});
afterEach(() => vi.unstubAllGlobals());

describe("sessão", () => {
  it("carrega o usuário de /api/me", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => resposta(200, { id: 1, email: "s@x", nome: "Servidora" })));
    render(<SessaoProvider><Nome /></SessaoProvider>);
    expect(await screen.findByText("Servidora")).toBeInTheDocument();
  });

  it("sem sessão vai para o login com a rota de volta", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => resposta(401, { detail: "Faça login." })));
    render(<SessaoProvider><Nome /></SessaoProvider>);
    await vi.waitFor(() => expect(nav.replace).toHaveBeenCalledWith("/login?voltar=%2Fc%2F5"));
  });

  it("401 em qualquer chamada depois de carregado também volta ao login", async () => {
    const f = vi.fn(async () => resposta(200, { id: 1, email: "s@x", nome: "Servidora" }));
    vi.stubGlobal("fetch", f);
    render(<SessaoProvider><Nome /></SessaoProvider>);
    await screen.findByText("Servidora");
    f.mockImplementation(async () => resposta(401, { detail: "Faça login." }));
    await expect(api.get("/api/conversas")).rejects.toMatchObject({ status: 401 });
    expect(nav.replace).toHaveBeenCalledWith("/login?voltar=%2Fc%2F5");
  });

  it("o rascunho da pergunta sobrevive à ida ao login", () => {
    guardarRascunho(5, "Qual o limite do aditivo?");
    expect(lerRascunho(5)).toBe("Qual o limite do aditivo?");
    expect(lerRascunho(6)).toBe("");
    guardarRascunho(5, "");
    expect(lerRascunho(5)).toBe("");
  });

  it("sair chama logout e vai para o login", async () => {
    const f = vi.fn(async (url: string) => (url === "/api/logout" ? new Response(null, { status: 204 }) : resposta(200, { id: 1, nome: "S" })));
    vi.stubGlobal("fetch", f);
    function Sair() {
      const { sair } = useSessao();
      return <button onClick={sair}>Sair</button>;
    }
    render(<SessaoProvider><Sair /></SessaoProvider>);
    screen.getByRole("button", { name: "Sair" }).click();
    await vi.waitFor(() => expect(nav.replace).toHaveBeenCalledWith("/login"));
    expect(f.mock.calls.some(([u]) => u === "/api/logout")).toBe(true);
  });
});
