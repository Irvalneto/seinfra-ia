"use client";

import { useEffect, useRef } from "react";
import type { useConversa } from "@/lib/conversa";
import { Nota } from "./Nota";
import { Pergunta, Resposta, type AbrirNoPainel } from "./Resposta";
import s from "./leitura.module.css";

type Props = { conversa: ReturnType<typeof useConversa>; aoAbrir?: AbrirNoPainel };

/** Coluna de leitura: perguntas como linhas de título, respostas como texto compilado. */
export function Leitura({ conversa, aoAbrir }: Props) {
  const { mensagens, carregada, erroCarga, emAndamento, etapa, erro, tentarDeNovo } = conversa;
  const fim = useRef<HTMLDivElement>(null);
  const qtd = mensagens.length;

  useEffect(() => {
    if (qtd) fim.current?.scrollIntoView({ block: "end" });
  }, [qtd]);

  if (!carregada) return <p className={s.estado}>Abrindo a conversa…</p>;
  if (erroCarga) return <div className={s.leitura}><Nota tom="erro">{erroCarga}</Nota></div>;

  return (
    <div className={s.leitura}>
      {mensagens.length === 0 && (
        <div className={s.vazia}>
          <h1>Consulta ao acervo</h1>
          <p>Pergunte sobre licitações, contratos, medições, aditivos e pagamentos de obras. Cada resposta cita a norma e o artigo; o que não for verificado no acervo vem com aviso.</p>
          <p>Para analisar um processo, anexe o PDF ou DOCX e escolha o modo Análise.</p>
        </div>
      )}
      {mensagens.map((m, i) => {
        const ultima = i === mensagens.length - 1;
        return m.papel === "usuario"
          ? <Pergunta key={i} mensagem={m} />
          : <Resposta key={i} mensagem={m} aoAbrir={aoAbrir}
              emAndamento={ultima && emAndamento} etapa={ultima ? etapa : ""} />;
      })}
      {erro && !emAndamento && (
        <div className={s.falha}>
          <Nota tom="erro">
            <p>{erro}</p>
            <button type="button" className={s.tentar} onClick={tentarDeNovo}>Tentar de novo</button>
          </Nota>
        </div>
      )}
      <div ref={fim} />
    </div>
  );
}
