"use client";

import { useCallback, useEffect, useState } from "react";
import { api, ErroApi } from "./api";
import type { DocumentoEnviado } from "./tipos";

export const INTERVALO_SONDAGEM = 3000;
const ACEITOS = /\.(pdf|docx)$/i;
const emCurso = (d: DocumentoEnviado) => d.status === "recebido" || d.status === "processando";

export type Peca = { peca: string; paginas: string; observacao?: string };

/** Processos anexados a uma conversa, com sondagem enquanto algum estiver em processamento. */
export function useProcessos(conversaId: number) {
  const [docs, setDocs] = useState<DocumentoEnviado[]>([]);
  const [erroEnvio, setErroEnvio] = useState("");
  const [erroAcao, setErroAcao] = useState("");
  const [enviando, setEnviando] = useState<{ nome: string; fracao: number } | null>(null);
  const [versao, setVersao] = useState(0);
  const [falhas, setFalhas] = useState(0);

  const recarregar = useCallback(() => setVersao((v) => v + 1), []);

  useEffect(() => {
    const ctl = new AbortController();
    api.get<DocumentoEnviado[]>(`/api/conversas/${conversaId}/documentos`, ctl.signal).then(setDocs, (e) => {
      // Uma sondagem que falha (rede, backend reiniciando) agenda a próxima em vez de parar o acompanhamento.
      if ((e as Error).name !== "AbortError") setFalhas((n) => n + 1);
    });
    return () => ctl.abort();
  }, [conversaId, versao]);

  const algumEmCurso = docs.some(emCurso);
  useEffect(() => {
    if (!algumEmCurso) return;
    const t = setTimeout(recarregar, INTERVALO_SONDAGEM);
    return () => clearTimeout(t);
  }, [algumEmCurso, docs, falhas, recarregar]);

  const enviar = useCallback(async (arquivo: File) => {
    setErroEnvio("");
    if (!ACEITOS.test(arquivo.name)) {
      setErroEnvio("Envie PDF ou DOCX.");
      return;
    }
    setEnviando({ nome: arquivo.name, fracao: 0 });
    try {
      const d = await api.upload<DocumentoEnviado>(`/api/conversas/${conversaId}/documentos`, arquivo,
        (fracao) => setEnviando({ nome: arquivo.name, fracao }));
      setDocs((ds) => [...ds.filter((x) => x.id !== d.id), d]);
      recarregar(); // cancela uma listagem antiga que voltaria sem o novo documento
    } catch (e) {
      setErroEnvio(e instanceof ErroApi ? e.message : "Não foi possível enviar o arquivo.");
    } finally {
      setEnviando(null);
    }
  }, [conversaId, recarregar]);

  const acao = useCallback(async (f: () => Promise<unknown>) => {
    setErroAcao("");
    try {
      await f();
    } catch (e) {
      setErroAcao(e instanceof ErroApi ? e.message : "Não foi possível concluir a ação.");
    }
    recarregar();
  }, [recarregar]);

  const remover = useCallback((id: number) => acao(async () => {
    await api.delete(`/api/documentos-enviados/${id}`);
    setDocs((ds) => ds.filter((d) => d.id !== id));
  }), [acao]);

  const reprocessar = useCallback((id: number) => acao(async () => {
    await api.post(`/api/documentos-enviados/${id}/reprocessar`);
    setDocs((ds) => ds.map((d) => (d.id === id ? { ...d, status: "processando" } : d)));
  }), [acao]);

  const pecas = useCallback(async (id: number): Promise<Peca[]> => {
    const d = await api.get<DocumentoEnviado & { sumario: Peca[] | null }>(`/api/documentos-enviados/${id}`);
    return Array.isArray(d.sumario) ? d.sumario : [];
  }, []);

  return { docs, enviar, enviando, erroEnvio, erroAcao, remover, reprocessar, pecas };
}

export type Processos = ReturnType<typeof useProcessos>;
