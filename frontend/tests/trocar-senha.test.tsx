import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { TrocarSenha } from "@/components/TrocarSenha";

function resposta(status: number, corpo?: unknown) {
  return new Response(corpo === undefined ? null : JSON.stringify(corpo),
    { status, headers: { "Content-Type": "application/json" } });
}

afterEach(() => vi.unstubAllGlobals());

async function preencher(atual: string, nova: string, repetir: string) {
  const u = userEvent.setup();
  render(<TrocarSenha aoFechar={() => {}} />);
  await u.type(screen.getByLabelText("Senha atual"), atual);
  await u.type(screen.getByLabelText("Senha nova"), nova);
  await u.type(screen.getByLabelText("Repita a senha nova"), repetir);
  await u.click(screen.getByRole("button", { name: "Trocar senha" }));
  return u;
}

describe("trocar minha senha", () => {
  it("não chama a API quando as senhas novas não conferem", async () => {
    const f = vi.fn();
    vi.stubGlobal("fetch", f);
    await preencher("senha-atual-1", "senha-nova-123", "senha-nova-124");
    expect(await screen.findByRole("alert")).toHaveTextContent("As senhas novas não conferem.");
    expect(f).not.toHaveBeenCalled();
  });

  it("mostra o erro do servidor", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => resposta(422, { detail: "A senha atual não confere." })));
    await preencher("errada-errada", "senha-nova-123", "senha-nova-123");
    expect(await screen.findByRole("alert")).toHaveTextContent("A senha atual não confere.");
  });

  it("confirma a troca e manda a senha atual e a nova", async () => {
    const f = vi.fn(async () => resposta(204));
    vi.stubGlobal("fetch", f);
    await preencher("senha-atual-1", "senha-nova-123", "senha-nova-123");
    expect(await screen.findByRole("status")).toHaveTextContent("Senha trocada.");
    const [url, init] = f.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("/api/me/senha");
    expect(JSON.parse(init.body as string)).toEqual({ atual: "senha-atual-1", nova: "senha-nova-123" });
  });
});
