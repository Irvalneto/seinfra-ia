"use client";

import { use, useState } from "react";
import { Conversas } from "@/components/Conversas";
import { Icone } from "@/components/Icone";
import s from "@/components/area.module.css";

export default function PaginaConversa({ params }: { params: Promise<{ id: string }> }) {
  const id = Number(use(params).id);
  const [conversasAbertas, setConversasAbertas] = useState(false);

  return (
    <div className={s.area}>
      <div className={s.colunaConversas} data-aberto={conversasAbertas} id="coluna-conversas"
        onKeyDown={(e) => e.key === "Escape" && setConversasAbertas(false)}>
        <Conversas atual={id} aoAbrir={() => setConversasAbertas(false)} />
      </div>
      <main className={s.colunaLeitura}>
        <div style={{ padding: "12px 16px" }}>
          <button type="button" className={`${s.alternar} ${s.abrirConversas}`} aria-expanded={conversasAbertas}
            aria-controls="coluna-conversas" onClick={() => setConversasAbertas((v) => !v)}>
            <Icone nome="lista" tamanho={16} /> Conversas
          </button>
        </div>
      </main>
      <aside className={s.colunaPainel} aria-label="Dispositivo citado" />
    </div>
  );
}
