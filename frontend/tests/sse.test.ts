import { describe, expect, it } from "vitest";
import { FluxoInterrompido, lerEventos } from "@/lib/sse";
import type { EventoSSE } from "@/lib/tipos";

function fluxo(pedacos: (string | Uint8Array)[]): ReadableStream<Uint8Array> {
  const enc = new TextEncoder();
  return new ReadableStream({
    start(c) {
      for (const p of pedacos) c.enqueue(typeof p === "string" ? enc.encode(p) : p);
      c.close();
    },
  });
}

async function todos(s: ReadableStream<Uint8Array>) {
  const out: EventoSSE[] = [];
  try {
    for await (const e of lerEventos(s)) out.push(e);
  } catch (erro) {
    return { out, erro };
  }
  return { out, erro: null };
}

const FIM = 'event: fim\ndata: {"resposta":"","citacoes":[],"avisos":[],"documentos":[],"completa":true,"tipo":"fim"}\n\n';

describe("lerEventos", () => {
  it("junta um evento partido no meio de um caractere UTF-8", async () => {
    const bytes = new TextEncoder().encode('event: texto\ndata: {"texto":"não"}\n\n');
    const i = bytes.indexOf(0xc3) + 1; // entre os dois bytes do "ã"
    const { out } = await todos(fluxo([bytes.slice(0, 10), bytes.slice(10, i), bytes.slice(i), FIM]));
    expect(out[0]).toEqual({ tipo: "texto", texto: "não" });
  });

  it("entrega dois eventos que chegam no mesmo pedaço", async () => {
    const { out } = await todos(fluxo(['event: texto\ndata: {"texto":"a"}\n\nevent: aviso\ndata: {"texto":"cuidado"}\n\n' + FIM]));
    expect(out.map((e) => e.tipo)).toEqual(["texto", "aviso", "fim"]);
    expect(out[1]).toEqual({ tipo: "aviso", texto: "cuidado" });
  });

  it("concatena linhas data: com quebra de linha", async () => {
    const { out } = await todos(fluxo(['event: texto\ndata: {"texto":\ndata: "x"}\n\n', FIM]));
    expect(out[0]).toEqual({ tipo: "texto", texto: "x" });
  });

  it("ignora comentários e aceita CRLF", async () => {
    const { out } = await todos(fluxo([': ping\r\n\r\nevent: aviso\r\ndata: {"texto":"y"}\r\n\r\n', FIM]));
    expect(out[0]).toEqual({ tipo: "aviso", texto: "y" });
  });

  it("guarda o tipo do documento gerado sem confundir com o tipo do evento", async () => {
    const { out } = await todos(fluxo([
      'event: documento\ndata: {"id":7,"tipo":"parecer","titulo":"Parecer","url":"/api/documentos/7","avisos":["Minuta"]}\n\n', FIM]));
    expect(out[0]).toEqual({ tipo: "documento", documento: { id: 7, tipo: "parecer", titulo: "Parecer", url: "/api/documentos/7", avisos: ["Minuta"] } });
  });

  it("lança FluxoInterrompido quando acaba sem fim, depois de entregar o que chegou", async () => {
    const { out, erro } = await todos(fluxo(['event: texto\ndata: {"texto":"parcial"}\n\n']));
    expect(out).toEqual([{ tipo: "texto", texto: "parcial" }]);
    expect(erro).toBeInstanceOf(FluxoInterrompido);
  });
});
