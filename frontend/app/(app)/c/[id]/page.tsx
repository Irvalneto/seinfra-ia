"use client";

import { use, useState } from "react";
import { Anexar } from "@/components/Anexar";
import { Compositor } from "@/components/Compositor";
import { Conversas } from "@/components/Conversas";
import { Icone } from "@/components/Icone";
import { Leitura } from "@/components/Leitura";
import { Painel } from "@/components/Painel";
import { Processos } from "@/components/Processos";
import p from "@/components/processos.module.css";
import s from "@/components/area.module.css";
import l from "@/components/leitura.module.css";
import { useConversa } from "@/lib/conversa";
import { PainelProvider, usePainel } from "@/lib/painel";
import { useProcessos } from "@/lib/processos";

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
  const processos = useProcessos(id);
  const [arrastando, setArrastando] = useState(false);
  const recentes = conversa.mensagens.findLast((m) => m.papel === "assistente")?.citacoes ?? [];

  return (
    <div className={s.area}>
      <div className={s.colunaConversas} data-aberto={conversasAbertas} id="coluna-conversas"
        onKeyDown={(e) => e.key === "Escape" && setConversasAbertas(false)}>
        <Conversas atual={id} versao={versaoLista} aoAbrir={() => setConversasAbertas(false)} />
      </div>
      <main className={s.colunaLeitura} style={{ position: "relative" }}
        onDragOver={(e) => { if (e.dataTransfer.types.includes("Files")) { e.preventDefault(); setArrastando(true); } }}
        onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node)) setArrastando(false); }}
        onDrop={(e) => {
          e.preventDefault();
          setArrastando(false);
          const arquivo = e.dataTransfer.files[0];
          if (arquivo) processos.enviar(arquivo);
        }}>
        {arrastando && <div className={p.soltar}>Solte o PDF ou DOCX para anexar à conversa</div>}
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
        <Processos processos={processos} />
        <div className={l.rolagem}>
          <Leitura conversa={conversa} aoAbrir={painel.abrir} />
        </div>
        <Compositor conversaId={id} onEnviar={conversa.enviar} aoParar={conversa.parar} emAndamento={conversa.emAndamento}
          acaoAnexar={<Anexar aoEscolher={processos.enviar} erro={processos.erroEnvio} enviando={processos.enviando} />} />
      </main>
      <Painel recentes={recentes} />
    </div>
  );
}
