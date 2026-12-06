import { describe, expect, it } from "vitest";
import { marcarRemissoes, paraMarkdown } from "@/components/Remissoes";
import type { CitacaoNorma, CitacaoPagina } from "@/lib/tipos";

const norma = (norma_id: string, artigo: string, extra: Partial<CitacaoNorma> = {}): CitacaoNorma => ({
  norma_id, norma_titulo: `Norma ${norma_id}`, rotulo: `Art. ${artigo}`, artigo, situacao: "vigente",
  nota_vigencia: "", fonte_url: "https://x", ...extra,
});
const folha = (pagina: number, documento_id = 3): CitacaoPagina => ({ documento_id, nome: "processo.pdf", pagina });

const remissoes = (t: ReturnType<typeof marcarRemissoes>) => t.filter((x) => x.tipo === "remissao");

describe("marcarRemissoes", () => {
  it("liga a menção ao artigo citado", () => {
    const c = norma("lei-14133-2021", "125");
    const t = marcarRemissoes("Conforme o art. 125, o limite é 25%.", [c]);
    expect(t.map((x) => x.texto).join("")).toBe("Conforme o art. 125, o limite é 25%.");
    expect(remissoes(t)).toEqual([{ tipo: "remissao", texto: "art. 125", alvo: c }]);
  });

  it("aceita Art. Nº e arts. N e M", () => {
    const a = norma("in-22", "1"), b = norma("in-22", "5");
    const t = marcarRemissoes("O Art. 1º e os arts. 1 e 5 tratam disso.", [a, b]);
    expect(remissoes(t).map((x) => [x.texto, x.alvo])).toEqual([["Art. 1º", a], ["1", a], ["5", b]]);
  });

  it("artigo citado em duas normas vira a lista, nunca a norma errada", () => {
    const a = norma("in-22", "1"), b = norma("lei-14133-2021", "1");
    const t = marcarRemissoes("Veja o art. 1.", [a, b]);
    expect(remissoes(t)).toEqual([{ tipo: "remissao", texto: "art. 1", alvo: "lista" }]);
  });

  it("menção que nomeia outra norma não liga à norma citada", () => {
    const c = norma("lei-14133-2021", "1", { norma_titulo: "Lei nº 14.133, de 1º de abril de 2021" });
    const t = marcarRemissoes("O art. 1º da Lei 14.133 define o escopo. Já o art. 1º da Lei nº 4.320 trata do orçamento.", [c]);
    expect(remissoes(t)).toEqual([{ tipo: "remissao", texto: "art. 1º", alvo: c }]);
    expect(t.map((x) => x.texto).join("")).toContain("Já o art. 1º da Lei nº 4.320");
  });

  it("menção com a norma nomeada escolhe entre duas citações do mesmo artigo", () => {
    const a = norma("lei-4320-1964", "1", { norma_titulo: "Lei nº 4.320, de 17 de março de 1964" });
    const b = norma("lei-14133-2021", "1", { norma_titulo: "Lei nº 14.133, de 1º de abril de 2021" });
    const t = marcarRemissoes("Os arts. 1º e 2º da Lei nº 14.133/2021 tratam disso.", [a, b]);
    expect(remissoes(t)).toEqual([{ tipo: "remissao", texto: "1º", alvo: b }]);
  });

  it("norma nomeada por apelido que não dá para conferir abre a lista", () => {
    const c = norma("lei-14133-2021", "1", { norma_titulo: "Lei nº 14.133, de 1º de abril de 2021" });
    const t = marcarRemissoes("O art. 1º da LINDB trata da vigência.", [c]);
    expect(remissoes(t)).toEqual([{ tipo: "remissao", texto: "art. 1º", alvo: "lista" }]);
  });

  it("Constituição nomeada liga à citação da Constituição", () => {
    const cf = norma("cf-1988", "37", { norma_titulo: "Constituição da República Federativa do Brasil de 1988" });
    const t = marcarRemissoes("Pelo art. 37 da CF, a administração obedece à legalidade.", [cf]);
    expect(remissoes(t)).toEqual([{ tipo: "remissao", texto: "art. 37", alvo: cf }]);
  });

  it("norma nomeada só depois do fim da frase não conta", () => {
    const c = norma("lei-14133-2021", "125", { norma_titulo: "Lei nº 14.133, de 1º de abril de 2021" });
    const t = marcarRemissoes("Vale o art. 125. A Lei 8.666 não se aplica.", [c]);
    expect(remissoes(t)).toEqual([{ tipo: "remissao", texto: "art. 125", alvo: c }]);
  });

  it("artigo não citado fica como texto", () => {
    const t = marcarRemissoes("O art. 75 não foi lido.", [norma("x", "125")]);
    expect(remissoes(t)).toEqual([]);
  });

  it("liga as folhas citadas de fls. 3/6", () => {
    const p3 = folha(3), p6 = folha(6);
    const t = marcarRemissoes("Ver fls. 3/6 do processo.", [p3, p6]);
    expect(remissoes(t).map((x) => [x.texto, x.alvo])).toEqual([["3", p3], ["6", p6]]);
    expect(t.map((x) => x.texto).join("")).toBe("Ver fls. 3/6 do processo.");
  });

  it("mesma folha em dois processos vira a lista", () => {
    const t = marcarRemissoes("Na fl. 4 consta a ART.", [folha(4, 1), folha(4, 2)]);
    expect(remissoes(t)).toEqual([{ tipo: "remissao", texto: "fl. 4", alvo: "lista" }]);
  });
});

describe("paraMarkdown", () => {
  it("troca as remissões por links internos numerados", () => {
    const c = norma("lei", "125");
    const { markdown, alvos } = paraMarkdown("O **art. 125** diz.", [c]);
    expect(markdown).toBe("O **[art. 125](#remissao-0)** diz.");
    expect(alvos).toEqual([c]);
  });

  it("não mexe em código", () => {
    const { markdown } = paraMarkdown("`art. 125`", [norma("lei", "125")]);
    expect(markdown).toBe("`art. 125`");
  });
});
