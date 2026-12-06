import { describe, expect, it } from "vitest";
import { destinoSeguro } from "@/lib/sessao";

describe("destinoSeguro", () => {
  it("aceita caminho interno com busca e âncora", () => {
    expect(destinoSeguro("/c/5?x=1#fim")).toBe("/c/5?x=1#fim");
  });
  it.each(["//evil.com", "/\\evil.com", "/\t/evil.com", "/\n/evil.com", "/\r/evil.com", "https://evil.com", "javascript:alert(1)", ""])(
    "recusa %j", (v) => {
      expect(destinoSeguro(v)).toBe("/");
    });
  it("sem voltar vai para a raiz", () => {
    expect(destinoSeguro(null)).toBe("/");
  });
});
