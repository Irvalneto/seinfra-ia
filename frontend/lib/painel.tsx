"use client";

import { createContext, useCallback, useContext, useMemo, useRef, useState } from "react";
import type { Alvo } from "@/components/Remissoes";
import type { Citacao } from "./tipos";

type Painel = {
  alvo: Alvo | null;
  citacoes: Citacao[];
  aberto: boolean;
  abrir: (alvo: Alvo, citacoes: Citacao[]) => void;
  fechar: () => void;
};

const Contexto = createContext<Painel>({ alvo: null, citacoes: [], aberto: false, abrir: () => {}, fechar: () => {} });

export const usePainel = () => useContext(Contexto);

export function PainelProvider({ children }: { children: React.ReactNode }) {
  const [alvo, setAlvo] = useState<Alvo | null>(null);
  const [citacoes, setCitacoes] = useState<Citacao[]>([]);
  const [aberto, setAberto] = useState(false);
  const origem = useRef<HTMLElement | null>(null);

  const abrir = useCallback((a: Alvo, cs: Citacao[]) => {
    const ativo = document.activeElement;
    if (ativo instanceof HTMLElement && !ativo.closest("[data-painel]")) origem.current = ativo;
    setAlvo(a);
    setCitacoes(cs);
    setAberto(true);
  }, []);

  const fechar = useCallback(() => {
    setAberto(false);
    origem.current?.focus();
  }, []);

  const valor = useMemo(() => ({ alvo, citacoes, aberto, abrir, fechar }), [alvo, citacoes, aberto, abrir, fechar]);
  return <Contexto.Provider value={valor}>{children}</Contexto.Provider>;
}
