import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { nav, reiniciarNav } from "./navegacao";
import { FormularioLogin } from "@/app/login/FormularioLogin";

function resposta(status: number, corpo: unknown) {
  return new Response(JSON.stringify(corpo), { status, headers: { "Content-Type": "application/json" } });
}

async function preencher() {
  const u = userEvent.setup();
  render(<FormularioLogin />);
  await u.type(screen.getByLabelText("E-mail"), "servidor@seinfra.br");
  await u.type(screen.getByLabelText("Senha"), "senha-correta-1");
  return u;
}

beforeEach(() => reiniciarNav("/login"));
afterEach(() => vi.unstubAllGlobals());

describe("login", () => {
  it("mostra o erro de credenciais junto ao formulário", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => resposta(401, { detail: "E-mail ou senha incorretos." })));
    const u = await preencher();
    await u.click(screen.getByRole("button", { name: "Entrar" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("E-mail ou senha incorretos.");
    expect(nav.replace).not.toHaveBeenCalled();
  });

  it("mostra o bloqueio por excesso de tentativas", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => resposta(429, { detail: "Muitas tentativas. Aguarde 15 minutos." })));
    const u = await preencher();
    await u.click(screen.getByRole("button", { name: "Entrar" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Muitas tentativas. Aguarde 15 minutos.");
  });

  it("volta para a rota pedida depois do login", async () => {
    reiniciarNav("/login", "voltar=%2Fc%2F5");
    vi.stubGlobal("fetch", vi.fn(async () => resposta(200, { id: 1, email: "servidor@seinfra.br", nome: "Servidor" })));
    const u = await preencher();
    await u.click(screen.getByRole("button", { name: "Entrar" }));
    await vi.waitFor(() => expect(nav.replace).toHaveBeenCalledWith("/c/5"));
  });

  it("ignora voltar que aponta para fora do sistema", async () => {
    reiniciarNav("/login", "voltar=%2F%2Fmalicioso.example");
    vi.stubGlobal("fetch", vi.fn(async () => resposta(200, { id: 1 })));
    const u = await preencher();
    await u.click(screen.getByRole("button", { name: "Entrar" }));
    await vi.waitFor(() => expect(nav.replace).toHaveBeenCalledWith("/"));
  });

  it("desabilita o botão e diz Entrando… durante a chamada", async () => {
    let soltar!: (r: Response) => void;
    vi.stubGlobal("fetch", vi.fn(() => new Promise<Response>((ok) => (soltar = ok))));
    const u = await preencher();
    await u.click(screen.getByRole("button", { name: "Entrar" }));
    const botao = screen.getByRole("button", { name: "Entrando…" });
    expect(botao).toBeDisabled();
    soltar(resposta(200, { id: 1 }));
    await vi.waitFor(() => expect(nav.replace).toHaveBeenCalled());
  });

  it("mostra e oculta a senha", async () => {
    const u = userEvent.setup();
    render(<FormularioLogin />);
    const senha = screen.getByLabelText("Senha");
    expect(senha).toHaveAttribute("type", "password");
    await u.click(screen.getByRole("button", { name: "Mostrar senha" }));
    expect(senha).toHaveAttribute("type", "text");
    expect(screen.getByLabelText("E-mail")).toHaveAttribute("autocomplete", "username");
    expect(senha).toHaveAttribute("autocomplete", "current-password");
  });
});
