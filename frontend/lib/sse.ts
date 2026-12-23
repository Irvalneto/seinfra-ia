import type { EventoSSE } from "./tipos";

/** O fluxo terminou sem o evento `fim` (rede caiu, proxy cortou, servidor reiniciou). */
export class FluxoInterrompido extends Error {
  constructor() {
    super("A resposta foi interrompida.");
    this.name = "FluxoInterrompido";
  }
}

const TIPOS = new Set(["texto", "ferramenta", "citacoes", "aviso", "erro", "documento", "fim"]);

/** Lê `event:`/`data:` de um corpo SSE. O tipo vem da linha `event:`, nunca do JSON. */
export async function* lerEventos(corpo: ReadableStream<Uint8Array>): AsyncGenerator<EventoSSE> {
  const leitor = corpo.getReader();
  const dec = new TextDecoder("utf-8");
  let resto = "";
  let terminou = false;
  try {
    for (;;) {
      const { value, done } = await leitor.read();
      resto += done ? dec.decode() : dec.decode(value, { stream: true });
      resto = resto.replace(/\r\n?/g, "\n");
      let fim: number;
      while ((fim = resto.indexOf("\n\n")) >= 0) {
        const bloco = resto.slice(0, fim);
        resto = resto.slice(fim + 2);
        const ev = interpretar(bloco);
        if (!ev) continue;
        yield ev;
        if (ev.tipo === "fim") terminou = true;
      }
      if (done) break;
    }
  } finally {
    leitor.releaseLock();
  }
  if (!terminou) throw new FluxoInterrompido();
}

function interpretar(bloco: string): EventoSSE | null {
  let nome = "message";
  const dados: string[] = [];
  for (const linha of bloco.split("\n")) {
    if (!linha || linha.startsWith(":")) continue;
    const i = linha.indexOf(":");
    const campo = i < 0 ? linha : linha.slice(0, i);
    const valor = i < 0 ? "" : linha.slice(i + 1).replace(/^ /, "");
    if (campo === "event") nome = valor;
    else if (campo === "data") dados.push(valor);
  }
  if (!TIPOS.has(nome) || dados.length === 0) return null;
  const json = JSON.parse(dados.join("\n"));
  if (nome === "documento") return { tipo: "documento", documento: json };
  const { tipo: _ignorado, ...resto } = json;
  return { ...resto, tipo: nome } as EventoSSE;
}
