import { render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { nav, reiniciarNav } from "./navegacao";
import { BarraSuperior } from "@/components/BarraSuperior";
import LayoutAdmin from "@/app/(app)/admin/layout";
import { SessaoProvider } from "@/lib/sessao";
import { formularioUpload } from "@/lib/api";

function resposta(status: number, corpo: unknown) {
  return new Response(JSON.stringify(corpo), { status, headers: { "Content-Type": "application/json" } });
}

function comUsuario(admin: boolean) {
  vi.stubGlobal("fetch", vi.fn(async () => resposta(200, { id: 1, email: "a@seinfra.br", nome: "Ana", admin })));
}

beforeEach(() => reiniciarNav("/"));
afterEach(() => vi.unstubAllGlobals());

describe("acesso à administração", () => {
  it("a barra mostra Administração só para administradores", async () => {
    comUsuario(false);
    const { unmount } = render(<SessaoProvider><BarraSuperior /></SessaoProvider>);
    expect(await screen.findByText("Ana")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Administração" })).not.toBeInTheDocument();
    unmount();
    comUsuario(true);
    render(<SessaoProvider><BarraSuperior /></SessaoProvider>);
    expect(await screen.findByRole("link", { name: "Administração" })).toHaveAttribute("href", "/admin/normas");
  });

  it("marca Administração como atual nas telas de administração", async () => {
    reiniciarNav("/admin/usuarios");
    comUsuario(true);
    render(<SessaoProvider><BarraSuperior /></SessaoProvider>);
    expect(await screen.findByRole("link", { name: "Administração" })).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("link", { name: "Consulta" })).not.toHaveAttribute("aria-current");
  });

  it("o layout da administração devolve o usuário comum ao início, sem mostrar a tela", async () => {
    reiniciarNav("/admin/normas");
    comUsuario(false);
    render(<SessaoProvider><LayoutAdmin><p>conteúdo restrito</p></LayoutAdmin></SessaoProvider>);
    await vi.waitFor(() => expect(nav.replace).toHaveBeenCalledWith("/"));
    expect(screen.queryByText("conteúdo restrito")).not.toBeInTheDocument();
  });

  it("o layout mostra a tela e a navegação Normas | Usuários para o administrador", async () => {
    reiniciarNav("/admin/usuarios");
    comUsuario(true);
    render(<SessaoProvider><LayoutAdmin><p>conteúdo restrito</p></LayoutAdmin></SessaoProvider>);
    expect(await screen.findByText("conteúdo restrito")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Usuários" })).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("link", { name: "Normas" })).toHaveAttribute("href", "/admin/normas");
    expect(nav.replace).not.toHaveBeenCalled();
  });

  it("o envio leva o arquivo e os campos extras no formulário", () => {
    const arquivo = new File(["%PDF"], "in.pdf", { type: "application/pdf" });
    const form = formularioUpload(arquivo, { ficha: '{"id":"x"}' });
    expect(form.get("arquivo")).toBeInstanceOf(File);
    expect(form.get("ficha")).toBe('{"id":"x"}');
  });
});
