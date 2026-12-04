import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { contraste } from "@/lib/contraste";

const css = readFileSync(join(process.cwd(), "app/globals.css"), "utf8");

function tokens(bloco: string): Record<string, string> {
  const t: Record<string, string> = {};
  for (const m of bloco.matchAll(/--([a-z0-9-]+):\s*(#[0-9a-fA-F]{6})/g)) t[m[1]] = m[2];
  return t;
}

const claro = tokens(css.slice(css.indexOf(":root {"), css.indexOf("}", css.indexOf(":root {"))));
const inicioEscuro = css.indexOf("prefers-color-scheme: dark");
const escuro = tokens(css.slice(inicioEscuro, css.indexOf("}", css.indexOf(":root", inicioEscuro))));

const PARES: [string, string][] = [
  ["tinta", "papel"], ["tinta-2", "papel"], ["remissao", "papel"],
  ["remissao", "nota-fundo"], ["tinta", "nota-fundo"], ["erro", "papel"], ["ok", "papel"],
];

describe("contraste", () => {
  it("calcula o par preto/branco como 21:1", () => {
    expect(contraste("#000000", "#FFFFFF")).toBeCloseTo(21, 1);
  });

  for (const [nome, t] of [["claro", claro], ["escuro", escuro]] as const) {
    it.each(PARES)(`tema ${nome}: %s sobre %s passa de 4,5:1`, (a, b) => {
      expect(t[a], `token --${a}`).toBeDefined();
      expect(t[b], `token --${b}`).toBeDefined();
      expect(contraste(t[a], t[b])).toBeGreaterThanOrEqual(4.5);
    });
  }
});
