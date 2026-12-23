import { describe, expect, it } from "vitest";
import { separarRotulo } from "@/lib/dispositivo";

describe("separarRotulo", () => {
  it.each([
    ["Art. 125. Nas alterações unilaterais…", "Art. 125.", " Nas alterações unilaterais…"],
    ["Art. 6º Para os fins desta Lei", "Art. 6º", " Para os fins desta Lei"],
    ["Art. 1-A. Texto", "Art. 1-A.", " Texto"],
    ["§ 1º Continuação.", "§ 1º", " Continuação."],
    ["Parágrafo único. O disposto", "Parágrafo único.", " O disposto"],
    ["I - alínea solta", "", "I - alínea solta"],
  ])("%s", (texto, rotulo, resto) => {
    expect(separarRotulo(texto)).toEqual({ rotulo, resto });
  });
});
