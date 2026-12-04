"use client";

import { use, useState } from "react";
import { Conversas } from "@/components/Conversas";
import { Icone } from "@/components/Icone";
import { Leitura } from "@/components/Leitura";
import s from "@/components/area.module.css";
import l from "@/components/leitura.module.css";
import { useConversa } from "@/lib/conversa";

export default function PaginaConversa({ params }: { params: Promise<{ id: string }> }) {
  const id = Number(use(params).id);
  const [conversasAbertas, setConversasAbertas] = useState(false);
  const [versaoLista, setVersaoLista] = useState(0);
  const conversa = useConversa(id, () => setVersaoLista((v) => v + 1));

  return (
    <div className={s.area}>
      <div className={s.colunaConversas} data-aberto={conversasAbertas} id="coluna-conversas"
        onKeyDown={(e) => e.key === "Escape" && setConversasAbertas(false)}>
        <Conversas atual={id} versao={versaoLista} aoAbrir={() => setConversasAbertas(false)} />
      </div>
      <main className={s.colunaLeitura}>
        <div className={l.topo}>
          <button type="button" className={`${s.alternar} ${s.abrirConversas}`} aria-expanded={conversasAbertas}
            aria-controls="coluna-conversas" onClick={() => setConversasAbertas((v) => !v)}>
            <Icone nome="lista" tamanho={16} /> Conversas
          </button>
        </div>
        <div className={l.rolagem}>
          <Leitura conversa={conversa} />
        </div>
      </main>
      <aside className={s.colunaPainel} aria-label="Dispositivo citado" />
    </div>
  );
}
