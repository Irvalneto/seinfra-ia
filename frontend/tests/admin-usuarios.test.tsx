import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { reiniciarNav } from "./navegacao";
import { AdminUsuarios } from "@/components/AdminUsuarios";

type Chamada = { url: string; metodo: string; corpo: unknown };

function resposta(status: number, corpo?: unknown) {
  return new Response(corpo === undefined ? null : JSON.stringify(corpo),
    { status, headers: { "Content-Type": "application/json" } });
}

const ANA = { id: 1, email: "ana@seinfra.br", nome: "Ana", admin: true, ativo: true, criado_em: "2026-12-01T10:00:00Z" };
const BRUNO = { id: 2, email: "bruno@seinfra.br", nome: "Bruno", admin: false, ativo: true, criado_em: "2026-12-02T10:00:00Z" };
const CARLA = { id: 3, email: "carla@seinfra.br", nome: "Carla", admin: false, ativo: false, criado_em: "2026-12-03T10:00:00Z" };

function servidor(respostas: Record<string, () => Response>) {
  const chamadas: Chamada[] = [];
  let lista = [ANA, BRUNO, CARLA];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const metodo = init?.method ?? "GET";
    const corpo = init?.body ? JSON.parse(init.body as string) : undefined;
    chamadas.push({ url, metodo, corpo });
    const chave = `${metodo} ${url}`;
    if (respostas[chave]) return respostas[chave]();
    if (chave === "GET /api/me") return resposta(200, ANA);
    if (chave === "GET /api/admin/usuarios") return resposta(200, lista);
    if (chave === "POST /api/admin/usuarios") {
      const novo = { ...(corpo as object), id: 4, ativo: true, criado_em: "2026-12-06T10:00:00Z" } as typeof ANA;
      lista = [...lista, novo];
      return resposta(201, novo);
    }
    if (metodo === "PATCH") return resposta(200, { ...BRUNO, ...(corpo as object) });
    return resposta(404, { detail: "?" });
  }));
  return chamadas;
}

const linha = (nome: string) => screen.getByRole("row", { name: new RegExp(nome) });

beforeEach(() => reiniciarNav("/admin/usuarios"));
afterEach(() => vi.unstubAllGlobals());

describe("tela de usuários", () => {
  it("lista papel e situação", async () => {
    servidor({});
    render(<AdminUsuarios eu={1} />);
    expect(await screen.findByRole("cell", { name: "Bruno" })).toBeInTheDocument();
    expect(within(linha("Ana")).getByText("Administrador")).toBeInTheDocument();
    expect(within(linha("Bruno")).getByText("Usuário")).toBeInTheDocument();
    expect(within(linha("Carla")).getByText("Desativado")).toBeInTheDocument();
    expect(within(linha("Carla")).getByRole("button", { name: "Reativar" })).toBeInTheDocument();
  });

  it("desabilita as ações da própria conta", async () => {
    servidor({});
    render(<AdminUsuarios eu={1} />);
    await screen.findByRole("cell", { name: "Ana" });
    const minha = linha("Ana");
    for (const b of within(minha).getAllByRole("button")) {
      expect(b).toBeDisabled();
      expect(b).toHaveAttribute("title", "Você não pode alterar a sua própria conta aqui.");
    }
  });

  it("desativar pede confirmação e envia ativo=false", async () => {
    const chamadas = servidor({});
    const u = userEvent.setup();
    render(<AdminUsuarios eu={1} />);
    await screen.findByRole("cell", { name: "Bruno" });
    await u.click(within(linha("Bruno")).getByRole("button", { name: "Desativar" }));
    expect(screen.getByText(/Desativar Bruno\? A pessoa sai na hora e não consegue mais entrar\./)).toBeInTheDocument();
    expect(chamadas.some((c) => c.metodo === "PATCH")).toBe(false);
    await u.click(screen.getByRole("button", { name: "Confirmar desativação" }));
    await vi.waitFor(() => expect(chamadas).toContainEqual(
      { url: "/api/admin/usuarios/2", metodo: "PATCH", corpo: { ativo: false } }));
  });

  it("mostra o 409 junto da ação", async () => {
    servidor({ "PATCH /api/admin/usuarios/2": () => resposta(409, { detail: "O sistema precisa de pelo menos um administrador ativo." }) });
    const u = userEvent.setup();
    render(<AdminUsuarios eu={1} />);
    await screen.findByRole("cell", { name: "Bruno" });
    await u.click(within(linha("Bruno")).getByRole("button", { name: "Tornar administrador" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("O sistema precisa de pelo menos um administrador ativo.");
  });

  it("trocar a senha de outra pessoa manda a senha nova", async () => {
    const chamadas = servidor({ "POST /api/admin/usuarios/2/senha": () => resposta(204) });
    const u = userEvent.setup();
    render(<AdminUsuarios eu={1} />);
    await screen.findByRole("cell", { name: "Bruno" });
    await u.click(within(linha("Bruno")).getByRole("button", { name: "Trocar senha" }));
    await u.type(screen.getByLabelText("Senha nova de Bruno"), "senha-nova-bruno");
    await u.click(screen.getByRole("button", { name: "Salvar senha" }));
    await vi.waitFor(() => expect(chamadas).toContainEqual(
      { url: "/api/admin/usuarios/2/senha", metodo: "POST", corpo: { senha: "senha-nova-bruno" } }));
    expect(await screen.findByRole("status")).toHaveTextContent("Senha de Bruno trocada.");
  });

  it("novo usuário: senhas diferentes não enviam; certas criam e aparecem na lista", async () => {
    const chamadas = servidor({});
    const u = userEvent.setup();
    render(<AdminUsuarios eu={1} />);
    await screen.findByRole("cell", { name: "Bruno" });
    await u.type(screen.getByLabelText("Nome"), "Diana");
    await u.type(screen.getByLabelText("E-mail"), "diana@seinfra.br");
    await u.type(screen.getByLabelText("Senha inicial"), "senha-da-diana");
    await u.type(screen.getByLabelText("Repita a senha"), "senha-diferente");
    await u.click(screen.getByRole("button", { name: "Criar usuário" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("As senhas não conferem.");
    expect(chamadas.some((c) => c.metodo === "POST")).toBe(false);
    await u.clear(screen.getByLabelText("Repita a senha"));
    await u.type(screen.getByLabelText("Repita a senha"), "senha-da-diana");
    await u.click(screen.getByRole("checkbox", { name: /administrador/i }));
    await u.click(screen.getByRole("button", { name: "Criar usuário" }));
    await vi.waitFor(() => expect(chamadas).toContainEqual({
      url: "/api/admin/usuarios", metodo: "POST",
      corpo: { nome: "Diana", email: "diana@seinfra.br", senha: "senha-da-diana", admin: true } }));
    expect(await screen.findByRole("cell", { name: "Diana" })).toBeInTheDocument();
  });
});
