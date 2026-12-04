"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api, ErroApi } from "@/lib/api";
import { rotuloDia } from "@/lib/datas";
import type { ResumoConversa } from "@/lib/tipos";
import { Icone } from "./Icone";
import s from "./area.module.css";

type Props = { atual: number | null; versao?: number; aoAbrir?: () => void };

export function Conversas({ atual, versao = 0, aoAbrir }: Props) {
  const router = useRouter();
  const [lista, setLista] = useState<ResumoConversa[] | null>(null);
  const [confirmando, setConfirmando] = useState<number | null>(null);
  const [erro, setErro] = useState("");
  const [criando, setCriando] = useState(false);

  useEffect(() => {
    api.get<ResumoConversa[]>("/api/conversas").then(setLista, (e) => {
      if (!(e instanceof ErroApi && e.status === 401)) setErro("Não foi possível carregar as conversas.");
    });
  }, [versao]);

  async function nova() {
    setCriando(true);
    try {
      const c = await api.post<ResumoConversa>("/api/conversas", {});
      setLista((l) => [c, ...(l ?? [])]);
      aoAbrir?.();
      router.push(`/c/${c.id}`);
    } catch (e) {
      setErro(e instanceof ErroApi ? e.message : "Não foi possível criar a conversa.");
    } finally {
      setCriando(false);
    }
  }

  async function apagar(id: number) {
    try {
      await api.delete(`/api/conversas/${id}`);
      setLista((l) => (l ?? []).filter((c) => c.id !== id));
      setConfirmando(null);
      if (id === atual) router.replace("/");
    } catch (e) {
      setErro(e instanceof ErroApi ? e.message : "Não foi possível apagar a conversa.");
    }
  }

  const grupos: [string, ResumoConversa[]][] = [];
  for (const c of lista ?? []) {
    const r = rotuloDia(c.atualizada_em);
    if (grupos.at(-1)?.[0] === r) grupos.at(-1)![1].push(c);
    else grupos.push([r, [c]]);
  }

  return (
    <nav className={s.conversas} aria-label="Conversas">
      <button type="button" className={s.nova} onClick={nova} disabled={criando}>
        <Icone nome="mais" /> Nova consulta
      </button>
      {erro && <p role="alert" className={s.erroLista}>{erro}</p>}
      {lista && lista.length === 0 && <p className={s.vazio}>Nenhuma conversa ainda.</p>}
      {grupos.map(([rotulo, itens]) => (
        <div role="group" aria-label={rotulo} key={rotulo} className={s.grupo}>
          <p className={s.dia} aria-hidden="true">{rotulo}</p>
          <ul>
            {itens.map((c) => (
              <li key={c.id} className={s.item}>
                <div className={s.linha}>
                  <Link href={`/c/${c.id}`} title={c.titulo} aria-current={c.id === atual ? "page" : undefined}
                    className={s.link} onClick={aoAbrir}>
                    {c.titulo}
                  </Link>
                  <button type="button" className={s.apagar} aria-label={`Apagar a conversa ${c.titulo}`}
                    onClick={() => setConfirmando(c.id)}>
                    <Icone nome="lixeira" tamanho={16} />
                  </button>
                </div>
                {confirmando === c.id && (
                  <div className={s.confirmar} role="group" aria-label="Confirmar exclusão">
                    <p>Apagar esta conversa? <span>Os processos anexados também serão apagados.</span></p>
                    <div className={s.acoesConfirmar}>
                      <button type="button" className={s.perigo} onClick={() => apagar(c.id)}>Apagar</button>
                      <button type="button" className={s.discreto} onClick={() => setConfirmando(null)} autoFocus>Cancelar</button>
                    </div>
                  </div>
                )}
              </li>
            ))}
          </ul>
        </div>
      ))}
    </nav>
  );
}
