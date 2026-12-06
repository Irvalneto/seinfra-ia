"use client";

import { Icone } from "./Icone";
import s from "./processos.module.css";

type Props = { aoEscolher: (arquivo: File) => void; erro: string; enviando: { nome: string; fracao: number } | null };

export function Anexar({ aoEscolher, erro, enviando }: Props) {
  return (
    <div className={s.anexar}>
      <label className={s.botaoAnexar} data-ocupado={!!enviando || undefined}>
        <Icone nome="clipe" tamanho={16} />
        <span>Anexar processo</span>
        <input type="file" accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
          className="so-leitor" disabled={!!enviando}
          onChange={(e) => {
            const a = e.target.files?.[0];
            e.target.value = "";
            if (a) aoEscolher(a);
          }} />
      </label>
      {enviando && (
        <span className={s.enviando} aria-live="polite">
          Enviando {enviando.nome}… {Math.round(enviando.fracao * 100)}%
        </span>
      )}
      {erro && <span role="alert" className={s.erroEnvio}>{erro}</span>}
    </div>
  );
}
