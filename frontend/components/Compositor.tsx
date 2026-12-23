"use client";

import { useEffect, useRef, useState } from "react";
import { guardarRascunho, lerRascunho } from "@/lib/sessao";
import type { Modo } from "@/lib/tipos";
import { Icone } from "./Icone";
import s from "./compositor.module.css";

type Familia = "consulta" | "analise" | "parecer";
const MINUTAS: { valor: Modo; nome: string }[] = [
  { valor: "parecer", nome: "Parecer" },
  { valor: "checklist", nome: "Checklist" },
  { valor: "nota_tecnica", nome: "Nota técnica" },
];
const FAMILIAS: { valor: Familia; nome: string }[] = [
  { valor: "consulta", nome: "Consulta" },
  { valor: "analise", nome: "Análise" },
  { valor: "parecer", nome: "Parecer" },
];
const MODOS: Modo[] = ["consulta", "analise", "parecer", "checklist", "nota_tecnica"];
const CHAVE_MODO = "seinfra:modo";

const familiaDe = (m: Modo): Familia => (m === "consulta" || m === "analise" ? m : "parecer");

function modoGuardado(): Modo {
  try {
    const m = localStorage.getItem(CHAVE_MODO) as Modo | null;
    return m && MODOS.includes(m) ? m : "consulta";
  } catch {
    return "consulta";
  }
}

type Props = {
  conversaId: number;
  onEnviar: (texto: string, modo: Modo) => void;
  aoParar: () => void;
  emAndamento: boolean;
  acaoAnexar?: React.ReactNode;
};

export function Compositor({ conversaId, onEnviar, aoParar, emAndamento, acaoAnexar }: Props) {
  const [texto, setTexto] = useState(() => lerRascunho(conversaId));
  const [modo, setModo] = useState<Modo>("consulta");
  const campo = useRef<HTMLTextAreaElement>(null);

  useEffect(() => setModo(modoGuardado()), []);
  useEffect(() => campo.current?.focus(), [conversaId]);

  function escolher(m: Modo) {
    setModo(m);
    try {
      localStorage.setItem(CHAVE_MODO, m);
    } catch {
      /* preferência só não fica lembrada */
    }
  }

  function digitar(v: string) {
    setTexto(v);
    guardarRascunho(conversaId, v);
  }

  function enviar() {
    const t = texto.trim();
    if (!t || emAndamento) return;
    onEnviar(t, modo);
    digitar("");
  }

  const familia = familiaDe(modo);
  return (
    <form className={s.compositor} onSubmit={(e) => { e.preventDefault(); enviar(); }}>
      <div className={s.modos}>
        <div role="radiogroup" aria-label="Modo da resposta" className={s.familias}>
          {FAMILIAS.map((f) => (
            <label key={f.valor} className={s.familia}>
              <input type="radio" name={`modo-${conversaId}`} value={f.valor} checked={familia === f.valor}
                onChange={() => escolher(f.valor === "parecer" ? "parecer" : f.valor)} />
              <span>{f.nome}</span>
            </label>
          ))}
        </div>
        {familia === "parecer" && (
          <label className={s.minuta}>
            <span className="so-leitor">Tipo de minuta</span>
            <select value={modo} onChange={(e) => escolher(e.target.value as Modo)} aria-label="Tipo de minuta">
              {MINUTAS.map((m) => <option key={m.valor} value={m.valor}>{m.nome}</option>)}
            </select>
          </label>
        )}
      </div>
      <div className={s.caixa}>
        <label htmlFor={`pergunta-${conversaId}`} className="so-leitor">Pergunta</label>
        <textarea id={`pergunta-${conversaId}`} ref={campo} rows={1} value={texto}
          placeholder={familia === "analise" ? "O que conferir no processo anexado?" : familia === "parecer" ? "Sobre o que é a minuta?" : "Pergunte sobre as normas"}
          onChange={(e) => digitar(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault();
              enviar();
            }
          }} />
        <div className={s.acoes}>
          {acaoAnexar}
          <span className={s.dica} aria-hidden="true">Enter envia · Shift+Enter quebra a linha</span>
          {emAndamento ? (
            <button type="button" className={s.parar} onClick={aoParar}>
              <Icone nome="parar" tamanho={16} /> Parar
            </button>
          ) : (
            <button type="submit" className={s.enviar} disabled={!texto.trim()}>
              <Icone nome="enviar" tamanho={16} /> Enviar
            </button>
          )}
        </div>
      </div>
    </form>
  );
}
