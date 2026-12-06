"use client";

import { useMemo } from "react";
import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import { formatarData } from "@/lib/datas";
import { ehCitacaoNorma, type Citacao, type DocumentoGerado, type Mensagem, type Modo } from "@/lib/tipos";
import { Icone } from "./Icone";
import { Nota } from "./Nota";
import { paraMarkdown, type Alvo } from "./Remissoes";
import s from "./resposta.module.css";

export type AbrirNoPainel = (alvo: Alvo, citacoes: Citacao[]) => void;

const NOME_MODO: Record<Modo, string> = {
  consulta: "Consulta", analise: "Análise", parecer: "Parecer", checklist: "Checklist", nota_tecnica: "Nota técnica",
};

export function Pergunta({ mensagem }: { mensagem: Mensagem }) {
  const hora = new Date(mensagem.criada_em);
  const quando = isNaN(hora.getTime()) ? "" : `${formatarData(mensagem.criada_em)}, ${hora.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" })}`;
  return (
    <header className={s.pergunta}>
      <h2>{mensagem.conteudo}</h2>
      <p className={s.meta}>
        {mensagem.modo ? NOME_MODO[mensagem.modo] : "Consulta"}
        {quando && <> · <time dateTime={mensagem.criada_em}>{quando}</time></>}
      </p>
    </header>
  );
}

type Props = {
  mensagem: Mensagem;
  documentos?: DocumentoGerado[];
  emAndamento?: boolean;
  etapa?: string;
  aoAbrir?: AbrirNoPainel;
};

export function Resposta({ mensagem, documentos = mensagem.documentos ?? [], emAndamento = false, etapa = "", aoAbrir }: Props) {
  const { citacoes, avisos } = mensagem;
  const { markdown, alvos } = useMemo(() => paraMarkdown(mensagem.conteudo, citacoes), [mensagem.conteudo, citacoes]);

  const componentes = useMemo<Components>(() => ({
    a({ href, children }) {
      const m = href?.match(/^#remissao-(\d+)$/);
      if (m) {
        const alvo = alvos[Number(m[1])];
        // "#remissao-N" escrito pelo próprio modelo, sem alvo nosso: fica como texto.
        if (alvo === undefined) return <>{children}</>;
        return (
          <a href={href} className={s.remissao} data-lista={alvo === "lista" || undefined}
            onClick={(e) => { e.preventDefault(); aoAbrir?.(alvo, citacoes); }}>
            {children}
          </a>
        );
      }
      return <a href={href} target="_blank" rel="noopener noreferrer">{children}</a>;
    },
    table({ children }) {
      return <div className={s.tabela} data-rolagem="horizontal" tabIndex={0}><table>{children}</table></div>;
    },
  }), [alvos, aoAbrir, citacoes]);

  return (
    <article className={s.resposta} aria-busy={emAndamento}>
      {avisos.map((a) => <Nota key={a}>{a}</Nota>)}
      {emAndamento && (
        <p className={s.etapa} aria-live="polite">{etapa || (mensagem.conteudo ? "" : "Preparando a resposta…")}</p>
      )}
      {mensagem.conteudo && (
        <div className={`texto ${s.corpo}`}>
          {/* Sem imagens: um processo enviado pode induzir o modelo a escrever ![](https://…?dados) e o navegador buscaria sozinho. */}
          <ReactMarkdown remarkPlugins={[remarkGfm]} components={componentes} disallowedElements={["img"]}>{markdown}</ReactMarkdown>
        </div>
      )}
      {documentos.length > 0 && (
        <ul className={s.minutas}>
          {documentos.map((d) => (
            <li key={d.id}>
              <p>
                <span className={s.rotuloMinuta}>Minuta:</span> <strong>{d.titulo}</strong>{" — "}
                <a href={d.url} download><Icone nome="baixar" tamanho={16} /> baixar DOCX</a>
              </p>
              {d.avisos.map((a) => <p key={a} className={s.avisoMinuta}>{a}</p>)}
            </li>
          ))}
        </ul>
      )}
      {citacoes.length > 0 && !emAndamento && (
        <section className={s.citacoes} aria-label="Remissões">
          <h3>Remissões</h3>
          <ul>
            {citacoes.map((c) => {
              const chave = ehCitacaoNorma(c) ? `${c.norma_id}:${c.artigo}` : `${c.documento_id}:${c.pagina}`;
              return (
                <li key={chave}>
                  <button type="button" className={s.citacao} onClick={() => aoAbrir?.(c, citacoes)}>
                    {ehCitacaoNorma(c) ? (
                      <>
                        <span className={s.rotulo}>{c.situacao === "revogada" ? <s>{c.rotulo}</s> : c.rotulo}</span>
                        <span className={s.titulo}>{c.norma_titulo}</span>
                        {c.situacao === "revogada" && <span className={s.revogada}>revogada</span>}
                      </>
                    ) : (
                      <>
                        <span className={s.rotulo}>fls. {c.pagina}</span>
                        <span className={s.titulo}>{c.nome}</span>
                      </>
                    )}
                  </button>
                </li>
              );
            })}
          </ul>
        </section>
      )}
    </article>
  );
}
