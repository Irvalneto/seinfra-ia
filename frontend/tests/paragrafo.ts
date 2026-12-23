import type { Matcher } from "@testing-library/react";

/** Encontra o parágrafo de norma pelo texto inteiro, mesmo com o rótulo em <strong>. */
export const paragrafo = (texto: string): Matcher => (_, el) =>
  el?.tagName === "P" && el.textContent === texto;
