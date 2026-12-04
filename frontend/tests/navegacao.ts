import { vi } from "vitest";

/** Estado do roteador simulado do Next, compartilhado pelos testes. */
export const nav = {
  replace: vi.fn(),
  push: vi.fn(),
  refresh: vi.fn(),
  caminho: "/",
  busca: new URLSearchParams(),
};

export function reiniciarNav(caminho = "/", busca = "") {
  nav.replace.mockReset();
  nav.push.mockReset();
  nav.caminho = caminho;
  nav.busca = new URLSearchParams(busca);
}
