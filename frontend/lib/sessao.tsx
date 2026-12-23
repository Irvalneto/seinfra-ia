"use client";

import { usePathname, useRouter } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { api, aoExpirarSessao } from "./api";
import type { Usuario } from "./tipos";

type Sessao = { usuario: Usuario | null; sair: () => void };

const Contexto = createContext<Sessao>({ usuario: null, sair: () => {} });

export function useSessao() {
  return useContext(Contexto);
}

const BASE_INTERNA = "http://interno.invalid";

/**
 * Destino seguro depois do login: só caminhos internos. Interpreta o endereço como o
 * navegador faria (que descarta tab/CR/LF e troca "\\" por "/") e exige a mesma origem.
 */
export function destinoSeguro(voltar: string | null): string {
  if (!voltar || !voltar.startsWith("/")) return "/";
  try {
    const u = new URL(voltar, BASE_INTERNA);
    return u.origin === BASE_INTERNA ? u.pathname + u.search + u.hash : "/";
  } catch {
    return "/";
  }
}

export function SessaoProvider({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const caminho = usePathname();
  const [usuario, setUsuario] = useState<Usuario | null>(null);
  const caminhoAtual = useRef(caminho);
  caminhoAtual.current = caminho;

  useEffect(() => {
    aoExpirarSessao(() => {
      const aqui = caminhoAtual.current + (typeof window !== "undefined" ? window.location.search : "");
      router.replace(`/login?voltar=${encodeURIComponent(aqui)}`);
    });
    return () => aoExpirarSessao(null);
  }, [router]);

  useEffect(() => {
    api.get<Usuario>("/api/me").then(setUsuario, () => {});
  }, []);

  const sair = useCallback(() => {
    aoExpirarSessao(null);
    api.post("/api/logout").catch(() => {}).finally(() => router.replace("/login"));
  }, [router]);

  return <Contexto.Provider value={{ usuario, sair }}>{children}</Contexto.Provider>;
}

const chave = (conversaId: number) => `seinfra:rascunho:${conversaId}`;

/** Só o texto da pergunta em edição, nesta aba; nada do processo. */
export function guardarRascunho(conversaId: number, texto: string) {
  try {
    if (texto) sessionStorage.setItem(chave(conversaId), texto);
    else sessionStorage.removeItem(chave(conversaId));
  } catch {
    /* armazenamento indisponível: o rascunho só não sobrevive ao login */
  }
}

export function lerRascunho(conversaId: number): string {
  try {
    return sessionStorage.getItem(chave(conversaId)) ?? "";
  } catch {
    return "";
  }
}
