"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { api, ErroApi } from "@/lib/api";
import { formatarData } from "@/lib/datas";
import { INTERVALO_SONDAGEM, ROTULO_STATUS, type ResumoNorma, sondar, TOM_STATUS } from "@/lib/normasEnviadas";
import { NovaNorma } from "./NovaNorma";
import s from "./admin.module.css";

export function AdminNormas() {
  const [lista, setLista] = useState<ResumoNorma[] | null>(null);
  const [erro, setErro] = useState("");
  // Conta cada consulta terminada, com ou sem sucesso: uma falha de rede também reagenda a próxima
  const [rodada, setRodada] = useState(0);

  const carregar = useCallback(() => {
    api.get<ResumoNorma[]>("/api/admin/normas").then(
      (x) => { setLista(x); setErro(""); },
      (e) => setErro(e instanceof ErroApi ? e.message : "Não foi possível carregar as normas enviadas."))
      .finally(() => setRodada((r) => r + 1));
  }, []);
  useEffect(carregar, [carregar]);
  useEffect(() => {
    if (!lista || !sondar(lista.map((n) => n.status))) return;
    const t = setTimeout(carregar, INTERVALO_SONDAGEM);
    return () => clearTimeout(t);
  }, [lista, rodada, carregar]);

  return (
    <>
      <div className={s.cabecalho}>
        <div>
          <h1 className={s.titulo}>Normas enviadas</h1>
          <p className={s.apoio}>Normas incluídas pela administração. As do repositório não aparecem aqui.</p>
        </div>
      </div>
      {erro && <p role="alert" className={s.erro}>{erro}</p>}
      {lista && lista.length === 0 && <p className={s.dica}>Nenhuma norma enviada ainda.</p>}
      {lista && lista.length > 0 && (
        <div className={s.tabelaRolagem}>
          <table className={s.tabela}>
            <thead><tr><th>Norma</th><th>Órgão</th><th>Situação</th><th>Atualizada em</th></tr></thead>
            <tbody>
              {lista.map((n) => (
                <tr key={n.id}>
                  <td className={s.quebra}><Link href={`/admin/normas/${encodeURIComponent(n.id)}`} className={s.link}>{n.titulo}</Link></td>
                  <td>{n.orgao}</td>
                  <td><span className={s.situacao} data-tom={TOM_STATUS[n.status]}>{ROTULO_STATUS[n.status]}</span></td>
                  <td className={s.meta}>{formatarData(n.atualizado_em)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <NovaNorma aoEnviar={(n) => setLista((l) => [n, ...(l ?? []).filter((x) => x.id !== n.id)])} />
    </>
  );
}
