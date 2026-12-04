import { ehCitacaoNorma, type Citacao, type CitacaoNorma, type CitacaoPagina } from "@/lib/tipos";

export type Alvo = CitacaoNorma | CitacaoPagina | "lista";
export type Trecho = { tipo: "texto"; texto: string } | { tipo: "remissao"; texto: string; alvo: Alvo };

// Mesmas formas que o backend aceita (agente.py e busca/referencias.py).
const NUM_ART = String.raw`\d+(?:[º°]|o(?![\p{L}\d]))?(?:-[A-Za-z](?![\p{L}\d]))?`;
const SEP_ART = String.raw`\s*,\s*|\s+(?:e|a)\s+`;
const RE_ART = new RegExp(String.raw`(?<![\p{L}\d])(arts?\.|artigos?)(\s*)(${NUM_ART}(?:(?:${SEP_ART})${NUM_ART})*)`, "giu");
const SEP_FL = String.raw`\s*(?:,|\/|-|–)\s*|\s+(?:e|a|à|até)\s+`;
const RE_FL = new RegExp(String.raw`(?<![\p{L}\d])(fls?\.?|folhas?|p[áa]gs?\.?|p[áa]ginas?|p\.)(\s*)(\d+(?:(?:${SEP_FL})\d+)*)`, "giu");
const RE_NUM_ART = new RegExp(NUM_ART, "gu");

const normalizarArtigo = (a: string) => a.toLowerCase().replace(/[º°]|o$/u, "").replace(/[^a-z0-9]/g, "");

function alvoArtigo(numero: string, citacoes: Citacao[]): Alvo | null {
  const n = normalizarArtigo(numero);
  const achadas = citacoes.filter((c): c is CitacaoNorma => ehCitacaoNorma(c) && normalizarArtigo(c.artigo) === n);
  if (achadas.length === 0) return null;
  return new Set(achadas.map((c) => c.norma_id)).size === 1 ? achadas[0] : "lista";
}

function alvoFolha(numero: string, citacoes: Citacao[]): Alvo | null {
  const n = Number(numero);
  const achadas = citacoes.filter((c): c is CitacaoPagina => !ehCitacaoNorma(c) && c.pagina === n);
  if (achadas.length === 0) return null;
  return new Set(achadas.map((c) => c.documento_id)).size === 1 ? achadas[0] : "lista";
}

type Achado = { inicio: number; fim: number; trechos: Trecho[] };

function achados(texto: string, re: RegExp, reNum: RegExp, alvo: (n: string) => Alvo | null): Achado[] {
  const out: Achado[] = [];
  for (const m of texto.matchAll(re)) {
    const inicio = m.index!;
    const lista = m[3];
    const numeros = [...lista.matchAll(reNum)];
    if (numeros.length === 1) {
      const a = alvo(numeros[0][0]);
      if (a) out.push({ inicio, fim: inicio + m[0].length, trechos: [{ tipo: "remissao", texto: m[0], alvo: a }] });
      continue;
    }
    const trechos: Trecho[] = [{ tipo: "texto", texto: m[1] + m[2] }];
    let pos = 0;
    let algum = false;
    for (const n of numeros) {
      if (n.index! > pos) trechos.push({ tipo: "texto", texto: lista.slice(pos, n.index) });
      const a = alvo(n[0]);
      trechos.push(a ? { tipo: "remissao", texto: n[0], alvo: a } : { tipo: "texto", texto: n[0] });
      algum ||= !!a;
      pos = n.index! + n[0].length;
    }
    if (pos < lista.length) trechos.push({ tipo: "texto", texto: lista.slice(pos) });
    if (algum) out.push({ inicio, fim: inicio + m[0].length, trechos });
  }
  return out;
}

/** Separa o texto em trechos simples e remissões às citações verificadas da resposta. */
export function marcarRemissoes(texto: string, citacoes: Citacao[]): Trecho[] {
  if (citacoes.length === 0) return [{ tipo: "texto", texto }];
  const todos = [
    ...achados(texto, RE_ART, RE_NUM_ART, (n) => alvoArtigo(n, citacoes)),
    ...achados(texto, RE_FL, /\d+/g, (n) => alvoFolha(n, citacoes)),
  ].sort((a, b) => a.inicio - b.inicio);
  const out: Trecho[] = [];
  let pos = 0;
  for (const a of todos) {
    if (a.inicio < pos) continue;
    if (a.inicio > pos) out.push({ tipo: "texto", texto: texto.slice(pos, a.inicio) });
    out.push(...a.trechos);
    pos = a.fim;
  }
  if (pos < texto.length) out.push({ tipo: "texto", texto: texto.slice(pos) });
  return juntar(out);
}

function juntar(trechos: Trecho[]): Trecho[] {
  const out: Trecho[] = [];
  for (const t of trechos) {
    const ult = out.at(-1);
    if (t.tipo === "texto" && ult?.tipo === "texto") ult.texto += t.texto;
    else out.push({ ...t });
  }
  return out;
}

// Código e links já escritos ficam como estão.
const PROTEGIDO = /(```[\s\S]*?(?:```|$)|`[^`\n]*`|!?\[[^\]\n]*\]\([^)\n]*\))/;

/** Markdown com as remissões como links `#remissao-N`; `alvos[N]` diz para onde cada uma aponta. */
export function paraMarkdown(markdown: string, citacoes: Citacao[]): { markdown: string; alvos: Alvo[] } {
  const alvos: Alvo[] = [];
  const partes = markdown.split(PROTEGIDO);
  const saida = partes.map((parte, i) => {
    if (i % 2 === 1) return parte;
    return marcarRemissoes(parte, citacoes)
      .map((t) => {
        if (t.tipo === "texto") return t.texto;
        alvos.push(t.alvo);
        return `[${t.texto}](#remissao-${alvos.length - 1})`;
      })
      .join("");
  });
  return { markdown: saida.join(""), alvos };
}
