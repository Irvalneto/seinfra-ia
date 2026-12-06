"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api, ErroApi, perguntar } from "./api";
import { guardarRascunho } from "./sessao";
import { FluxoInterrompido } from "./sse";
import type { Conversa, Mensagem, Modo } from "./tipos";

export const INTERROMPIDA_PELO_USUARIO = "Resposta interrompida por você.";

const ETAPAS: Record<string, string> = {
  buscar_normas: "Consultando o acervo…",
  ler_dispositivo: "Consultando o acervo…",
  listar_normas: "Consultando o acervo…",
  buscar_no_processo: "Lendo o processo…",
  ler_paginas: "Lendo o processo…",
  sumario_do_processo: "Lendo o processo…",
  gerar_documento: "Redigindo a minuta…",
};

export const rotuloEtapa = (ferramenta: string) => ETAPAS[ferramenta] ?? "Trabalhando…";

/** Estado de uma conversa e do fluxo da resposta em andamento. */
export function useConversa(id: number, aoTerminar?: () => void) {
  const [mensagens, setMensagens] = useState<Mensagem[]>([]);
  const [titulo, setTitulo] = useState("");
  const [carregada, setCarregada] = useState(false);
  const [erroCarga, setErroCarga] = useState("");
  const [emAndamento, setEmAndamento] = useState(false);
  const [etapa, setEtapa] = useState("");
  const [erro, setErro] = useState("");
  const controle = useRef<AbortController | null>(null);
  const ultima = useRef<{ texto: string; modo: Modo | null } | null>(null);
  const terminou = useRef(aoTerminar);
  terminou.current = aoTerminar;
  // Pergunta enviada antes de o histórico chegar espera por ele, senão seria sobrescrita.
  const carga = useRef<Promise<unknown>>(Promise.resolve());

  useEffect(() => {
    const ctl = new AbortController();
    setCarregada(false);
    setErroCarga("");
    carga.current = api.get<Conversa>(`/api/conversas/${id}`, ctl.signal).then(
      (c) => {
        setMensagens(c.mensagens);
        setTitulo(c.titulo);
        setCarregada(true);
      },
      (e) => {
        if ((e as Error).name === "AbortError") return;
        setErroCarga(e instanceof ErroApi ? e.message : "Não foi possível abrir a conversa.");
        setCarregada(true);
      },
    );
    return () => {
      ctl.abort();
      controle.current?.abort();
    };
  }, [id]);

  const naUltima = (f: (m: Mensagem) => Mensagem) =>
    setMensagens((ms) => (ms.length ? [...ms.slice(0, -1), f(ms[ms.length - 1])] : ms));

  const enviar = useCallback(async (texto: string, modo: Modo | null) => {
    ultima.current = { texto, modo };
    setErro("");
    setEtapa("");
    setEmAndamento(true);
    await carga.current;
    const agora = new Date().toISOString();
    setMensagens((ms) => [
      ...ms,
      { papel: "usuario", conteudo: texto, citacoes: [], avisos: [], modo, criada_em: agora },
      { papel: "assistente", conteudo: "", citacoes: [], avisos: [], modo, criada_em: agora, documentos: [] },
    ]);
    const ctl = new AbortController();
    controle.current = ctl;
    try {
      for await (const e of perguntar(id, texto, modo, ctl.signal)) {
        switch (e.tipo) {
          case "texto":
            setEtapa("");
            naUltima((m) => ({ ...m, conteudo: m.conteudo + e.texto }));
            break;
          case "ferramenta":
            setEtapa(rotuloEtapa(e.nome));
            break;
          case "citacoes":
            naUltima((m) => ({ ...m, citacoes: e.itens }));
            break;
          case "aviso":
            naUltima((m) => (m.avisos.includes(e.texto) ? m : { ...m, avisos: [...m.avisos, e.texto] }));
            break;
          case "erro":
            setErro(e.mensagem);
            break;
          case "documento":
            naUltima((m) => ({ ...m, documentos: [...(m.documentos ?? []), e.documento] }));
            break;
          case "fim":
            if (e.completa) naUltima((m) => ({ ...m, conteudo: e.resposta || m.conteudo, citacoes: e.citacoes, avisos: e.avisos }));
            else {
              // Avisos como "modelo reserva" podem vir só no fim de uma resposta incompleta.
              naUltima((m) => ({ ...m, avisos: [...m.avisos, ...e.avisos.filter((a) => !m.avisos.includes(a))] }));
              setErro((x) => x || "A resposta ficou incompleta. Tente de novo.");
            }
            break;
        }
      }
    } catch (x) {
      if ((x as Error).name === "AbortError") {
        naUltima((m) => ({ ...m, avisos: [...m.avisos, INTERROMPIDA_PELO_USUARIO] }));
      } else if (x instanceof FluxoInterrompido) {
        setErro("A resposta foi interrompida.");
      } else if (x instanceof ErroApi) {
        // Sessão expirada ao enviar: a pergunta volta ao rascunho e reaparece depois do login.
        if (x.status === 401) guardarRascunho(id, texto);
        setErro(x.message);
      } else {
        setErro("Não foi possível obter a resposta. Tente de novo.");
      }
    } finally {
      controle.current = null;
      setEmAndamento(false);
      setEtapa("");
      terminou.current?.();
    }
  }, [id]);

  const tentarDeNovo = useCallback(async () => {
    const u = ultima.current;
    if (!u) return;
    setMensagens((ms) => ms.slice(0, -2));
    await enviar(u.texto, u.modo);
  }, [enviar]);

  const parar = useCallback(() => controle.current?.abort(), []);

  return { mensagens, titulo, carregada, erroCarga, emAndamento, etapa, erro, enviar, tentarDeNovo, parar };
}
