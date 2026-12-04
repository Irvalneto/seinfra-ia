"use client";

import { useState } from "react";
import { formatarData } from "@/lib/datas";
import { usePainel } from "@/lib/painel";
import type { Peca, Processos as Estado } from "@/lib/processos";
import type { DocumentoEnviado } from "@/lib/tipos";
import { Icone } from "./Icone";
import s from "./processos.module.css";

function situacao(d: DocumentoEnviado): string {
  switch (d.status) {
    case "recebido": return "Recebido — aguardando processamento";
    case "processando": return `Processando ${d.paginas_processadas} de ${d.paginas_total} páginas`;
    case "pronto": return `Pronto — ${d.paginas_total} ${d.paginas_total === 1 ? "página" : "páginas"}`;
    case "parcial": return `Parcial — ${d.erro || "algumas páginas ficaram sem texto."}`;
    case "erro": return `Erro — ${d.erro || "não foi possível processar o arquivo."}`;
    case "expirado": return `Expirado — apagado em ${formatarData(d.expira_em)}`;
  }
}

/** Faixa com os processos anexados à conversa, acima da leitura. */
export function Processos({ processos }: { processos: Estado }) {
  const { docs, erroAcao } = processos;
  if (docs.length === 0 && !erroAcao) return null;
  return (
    <section className={s.processos} aria-label="Processos anexados">
      {erroAcao && <p role="alert" className={s.erroEnvio}>{erroAcao}</p>}
      <ul>
        {docs.map((d) => <Item key={d.id} doc={d} processos={processos} />)}
      </ul>
    </section>
  );
}

function Item({ doc, processos }: { doc: DocumentoEnviado; processos: Estado }) {
  const { abrir } = usePainel();
  const [confirmar, setConfirmar] = useState(false);
  const [pecas, setPecas] = useState<Peca[] | null>(null);
  const [abertas, setAbertas] = useState(false);
  const [erroPecas, setErroPecas] = useState("");
  const emCurso = doc.status === "recebido" || doc.status === "processando";
  const lido = doc.status === "pronto" || doc.status === "parcial";

  async function verPecas() {
    if (abertas) return setAbertas(false);
    setAbertas(true);
    if (pecas) return;
    try {
      setPecas(await processos.pecas(doc.id));
    } catch {
      setErroPecas("Não foi possível carregar as peças.");
    }
  }

  const folha = (n: number) => (
    <button type="button" className={s.folha}
      onClick={() => abrir({ documento_id: doc.id, nome: doc.nome_original, pagina: n }, [])}>
      fls. {n}
    </button>
  );

  return (
    <li className={s.item} data-status={doc.status}>
      <div className={s.linha}>
        <p className={s.nome} title={doc.nome_original}>{doc.nome_original}</p>
        <p className={s.situacao}>{situacao(doc)}</p>
        <div className={s.acoesItem}>
          {lido && <button type="button" className={s.acao} aria-expanded={abertas} onClick={verPecas}>Ver peças</button>}
          {(doc.status === "parcial" || doc.status === "erro") && (
            <button type="button" className={s.acao} onClick={() => processos.reprocessar(doc.id)}>Reprocessar</button>
          )}
          <button type="button" className={s.remover} aria-label={`Remover ${doc.nome_original}`} onClick={() => setConfirmar(true)}>
            <Icone nome="lixeira" tamanho={16} />
          </button>
        </div>
      </div>
      {emCurso && (
        <div className={s.barra} role="progressbar" aria-label={`Processamento de ${doc.nome_original}`}
          aria-valuemin={0} aria-valuemax={doc.paginas_total} aria-valuenow={doc.paginas_processadas}>
          <span style={{ transform: `scaleX(${doc.paginas_total ? doc.paginas_processadas / doc.paginas_total : 0})` }} />
        </div>
      )}
      {confirmar && (
        <div className={s.confirmar} role="group" aria-label="Confirmar remoção">
          <p>Remover este processo da conversa? O arquivo e o texto extraído serão apagados.</p>
          <button type="button" className={s.perigo} onClick={() => processos.remover(doc.id)}>Remover</button>
          <button type="button" className={s.acao} onClick={() => setConfirmar(false)}>Cancelar</button>
        </div>
      )}
      {abertas && (
        <div className={s.pecas}>
          {erroPecas && <p className={s.erroEnvio}>{erroPecas}</p>}
          {pecas === null && !erroPecas && <p className={s.vazio}>Carregando as peças…</p>}
          {pecas?.length === 0 && <p className={s.vazio}>O sumário das peças não está disponível.</p>}
          {pecas && pecas.length > 0 && (
            <ol>
              {pecas.map((p, i) => {
                const [ini, fim] = p.paginas.split("-").map(Number);
                return (
                  <li key={i}>
                    <span className={s.peca}>{p.peca}</span>
                    <span className={s.folhas}>{folha(ini)}{fim && fim !== ini && <> a {folha(fim)}</>}</span>
                  </li>
                );
              })}
            </ol>
          )}
        </div>
      )}
    </li>
  );
}
