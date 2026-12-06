import { lerEventos } from "./sse";
import type { EventoSSE, Modo } from "./tipos";

export class ErroApi extends Error {
  constructor(public status: number, mensagem: string) {
    super(mensagem);
    this.name = "ErroApi";
  }
}

let expirou: (() => void) | null = null;

/** Registra quem trata a sessão expirada (401 em qualquer chamada). */
export function aoExpirarSessao(f: (() => void) | null) {
  expirou = f;
}

const MENSAGEM_PADRAO: Record<number, string> = {
  401: "Faça login.",
  413: "O arquivo é grande demais.",
  500: "Erro no servidor. Tente de novo em instantes.",
  502: "O servidor não respondeu. Tente de novo em instantes.",
  503: "O servidor está indisponível. Tente de novo em instantes.",
};

function mensagemDe(status: number, corpo: unknown): string {
  const d = (corpo as { detail?: unknown } | null)?.detail;
  if (typeof d === "string" && d) return d;
  if (Array.isArray(d) && typeof d[0]?.msg === "string") return d[0].msg;
  return MENSAGEM_PADRAO[status] ?? `Erro ${status}.`;
}

async function falha(r: Response): Promise<never> {
  let corpo: unknown = null;
  try {
    corpo = await r.json();
  } catch {
    /* corpo não é JSON */
  }
  if (r.status === 401) expirou?.();
  throw new ErroApi(r.status, mensagemDe(r.status, corpo));
}

async function chamar<T>(metodo: string, caminho: string, corpo?: unknown, sinal?: AbortSignal): Promise<T> {
  let r: Response;
  try {
    r = await fetch(caminho, {
      method: metodo,
      credentials: "same-origin",
      headers: corpo === undefined ? undefined : { "Content-Type": "application/json" },
      body: corpo === undefined ? undefined : JSON.stringify(corpo),
      signal: sinal,
    });
  } catch (e) {
    if ((e as Error).name === "AbortError") throw e;
    throw new ErroApi(0, "Sem conexão com o servidor. Verifique a rede e tente de novo.");
  }
  if (!r.ok) return falha(r);
  if (r.status === 204) return undefined as T;
  return (await r.json()) as T;
}

/** O corpo multipart de um envio: o arquivo em "arquivo" e os campos extras (ex.: a ficha da norma em JSON). */
export function formularioUpload(arquivo: File, campos?: Record<string, string>): FormData {
  const form = new FormData();
  form.append("arquivo", arquivo);
  for (const [k, v] of Object.entries(campos ?? {})) form.append(k, v);
  return form;
}

export const api = {
  get: <T>(caminho: string, sinal?: AbortSignal) => chamar<T>("GET", caminho, undefined, sinal),
  post: <T>(caminho: string, corpo?: unknown) => chamar<T>("POST", caminho, corpo ?? {}),
  patch: <T>(caminho: string, corpo: unknown) => chamar<T>("PATCH", caminho, corpo),
  delete: (caminho: string) => chamar<void>("DELETE", caminho),
  upload<T>(caminho: string, arquivo: File, aoProgredir?: (fracao: number) => void,
    campos?: Record<string, string>): Promise<T> {
    return new Promise((ok, erro) => {
      const xhr = new XMLHttpRequest();
      xhr.open("POST", caminho);
      xhr.withCredentials = true;
      xhr.upload.onprogress = (e) => e.lengthComputable && aoProgredir?.(e.loaded / e.total);
      xhr.onerror = () => erro(new ErroApi(0, "Sem conexão com o servidor. Verifique a rede e tente de novo."));
      xhr.onload = () => {
        let corpo: unknown = null;
        try {
          corpo = JSON.parse(xhr.responseText);
        } catch {
          /* corpo não é JSON */
        }
        if (xhr.status >= 200 && xhr.status < 300) return ok(corpo as T);
        if (xhr.status === 401) expirou?.();
        erro(new ErroApi(xhr.status, mensagemDe(xhr.status, corpo)));
      };
      xhr.send(formularioUpload(arquivo, campos));
    });
  },
};

/** Envia a pergunta e devolve os eventos da resposta, na ordem em que chegam. */
export async function* perguntar(conversaId: number, texto: string, modo: Modo | null, sinal: AbortSignal): AsyncGenerator<EventoSSE> {
  let r: Response;
  try {
    r = await fetch(`/api/conversas/${conversaId}/mensagens`, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
      body: JSON.stringify({ texto, modo }),
      signal: sinal,
    });
  } catch (e) {
    if ((e as Error).name === "AbortError") throw e;
    throw new ErroApi(0, "Sem conexão com o servidor. Verifique a rede e tente de novo.");
  }
  if (!r.ok || !r.body) await falha(r);
  yield* lerEventos(r.body!);
}
