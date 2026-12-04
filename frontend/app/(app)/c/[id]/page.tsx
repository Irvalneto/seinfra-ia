"use client";

import { use, useState } from "react";
import { Compositor } from "@/components/Compositor";
import { Conversas } from "@/components/Conversas";
import { Icone } from "@/components/Icone";
import { Leitura } from "@/components/Leitura";
import { Painel } from "@/components/Painel";
import s from "@/components/area.module.css";
import l from "@/components/leitura.module.css";
import { useConversa } from "@/lib/conversa";
import { PainelProvider, usePainel } from "@/lib/painel";

export default function PaginaConversa({ params }: { params: Promise<{ id: string }> }) {
  const id = Number(use(params).id);
  return (
    <PainelProvider key={id}>
      <AreaConversa id={id} />
    </PainelProvider>
  );
}

function AreaConversa({ id }: { id: number }) {
  const [conversasAbertas, setConversasAbertas] = useState(false);
  const [versaoLista, setVersaoLista] = useState(0);
  const conversa = useConversa(id, () => setVersaoLista((v) => v + 1));
  const painel = usePainel();
  const recentes = conversa.mensagens.findLast((m) => m.papel === "assistente")?.citacoes ?? [];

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
          <button type="button" className={`${s.alternar} ${s.abrirPainel}`} style={{ marginLeft: "auto" }}
            aria-expanded={painel.aberto} onClick={() => (painel.aberto ? painel.fechar() : painel.abrir(painel.alvo ?? "lista", painel.alvo ? painel.citacoes : recentes))}>
            <Icone nome="livro" tamanho={16} /> Texto citado
          </button>
        </div>
        <div className={l.rolagem}>
          <Leitura conversa={conversa} aoAbrir={painel.abrir} />
        </div>
        <Compositor conversaId={id} onEnviar={conversa.enviar} aoParar={conversa.parar} emAndamento={conversa.emAndamento} />
      </main>
      <Painel recentes={recentes} />
    </div>
  );
}
