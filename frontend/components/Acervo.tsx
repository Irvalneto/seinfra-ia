"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { api, ErroApi } from "@/lib/api";
import type { Dispositivo, Norma, NormaCompleta } from "@/lib/tipos";
import { Icone } from "./Icone";
import { TextoDispositivo } from "./TextoDispositivo";
import { Nota } from "./Nota";
import s from "./acervo.module.css";

const ORDEM_ORGAOS = ["TCM-PA", "União", "Pará", "Belém"];

const normalizar = (t: string) =>
  t.normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase().replace(/(\d)\.(?=\d)/g, "$1").replace(/[º°]/g, "o");

function Situacao({ situacao }: { situacao: string }) {
  return <span className={s.situacao} data-situacao={situacao}>{situacao}</span>;
}

export function ListaNormas() {
  const [normas, setNormas] = useState<Norma[] | null>(null);
  const [erro, setErro] = useState("");
  const [filtro, setFiltro] = useState("");

  useEffect(() => {
    api.get<Norma[]>("/api/normas").then(setNormas, (e) => setErro(e instanceof ErroApi ? e.message : "Não foi possível carregar o acervo."));
  }, []);

  const grupos = useMemo(() => {
    const f = normalizar(filtro.trim());
    const visiveis = (normas ?? []).filter((n) => !f || normalizar(`${n.titulo} ${n.ementa} ${n.numero} ${n.tipo}`).includes(f));
    const orgaos = [...new Set(visiveis.map((n) => n.orgao))].sort(
      (a, b) => (ORDEM_ORGAOS.indexOf(a) + 1 || 99) - (ORDEM_ORGAOS.indexOf(b) + 1 || 99));
    return orgaos.map((o) => [o, visiveis.filter((n) => n.orgao === o)] as const);
  }, [normas, filtro]);

  return (
    <div className={s.lista}>
      <header className={s.cabecaLista}>
        <h1>Acervo</h1>
        <p>As normas que a IA consulta. Cada resposta só cita o que está aqui.</p>
        <label className={s.filtro}>
          <span className="so-leitor">Filtrar normas</span>
          <input type="search" placeholder="Filtrar por título, número ou assunto" value={filtro}
            onChange={(e) => setFiltro(e.target.value)} aria-label="Filtrar normas" />
        </label>
      </header>
      {erro && <Nota tom="erro">{erro}</Nota>}
      {normas === null && !erro && <p className={s.estado}>Carregando o acervo…</p>}
      {normas && grupos.length === 0 && <p className={s.estado}>Nenhuma norma corresponde a “{filtro}”.</p>}
      {grupos.map(([orgao, itens]) => (
        <section key={orgao} aria-label={orgao} className={s.grupo}>
          <h2>{orgao}</h2>
          <ul>
            {itens.map((n) => (
              <li key={n.id}>
                <Link href={`/acervo/${n.id}`} className={s.normaLink}>
                  {n.situacao === "revogada" ? <s>{n.titulo}</s> : n.titulo}
                </Link>
                {n.situacao !== "vigente" && <Situacao situacao={n.situacao} />}
                <p className={s.ementa}>{n.ementa}</p>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}

export function LeitorNorma({ normaId }: { normaId: string }) {
  const router = useRouter();
  const pedido = useSearchParams().get("art");
  const [norma, setNorma] = useState<NormaCompleta | null>(null);
  const [erro, setErro] = useState("");
  const [art, setArt] = useState<string | null>(pedido);
  const [texto, setTexto] = useState<{ art: string; partes: Dispositivo[] } | null>(null);
  const [erroTexto, setErroTexto] = useState("");

  useEffect(() => {
    api.get<NormaCompleta>(`/api/normas/${encodeURIComponent(normaId)}`).then(
      (n) => {
        setNorma(n);
        setArt((a) => a ?? n.dispositivos[0]?.artigo ?? null);
      },
      (e) => setErro(e instanceof ErroApi ? e.message : "Não foi possível carregar a norma."),
    );
  }, [normaId]);

  useEffect(() => {
    if (!art) return;
    const ctl = new AbortController();
    setErroTexto("");
    api.get<Dispositivo[]>(`/api/normas/${encodeURIComponent(normaId)}/dispositivos/${encodeURIComponent(art)}`, ctl.signal).then(
      (partes) => setTexto({ art, partes }),
      (e) => (e as Error).name !== "AbortError" && setErroTexto(e instanceof ErroApi ? e.message : "Não foi possível carregar o artigo."),
    );
    return () => ctl.abort();
  }, [normaId, art]);

  if (erro) {
    return (
      <div className={s.leitor}>
        <Nota tom="erro">{erro}</Nota>
        <p className={s.volta}><Link href="/acervo"><Icone nome="voltar" tamanho={16} />Voltar ao acervo</Link></p>
      </div>
    );
  }
  if (!norma) return <p className={s.estado}>Carregando a norma…</p>;

  const atual = norma.dispositivos.find((d) => d.artigo === art);
  return (
    <div className={s.leitor}>
      <p className={s.volta}><Link href="/acervo"><Icone nome="voltar" tamanho={16} />Voltar ao acervo</Link></p>
      <header className={s.cabecaNorma}>
        <h1>{norma.titulo}</h1>
        <p className={s.ementaNorma}>{norma.ementa}</p>
        <p className={s.vigenciaLinha}>
          <span>{norma.orgao} · {norma.tipo}</span>
          <Situacao situacao={norma.situacao} />
          {norma.nota_vigencia && <span>{norma.nota_vigencia}</span>}
          <a href={norma.fonte_url} target="_blank" rel="noopener noreferrer">Ver na fonte <Icone nome="externo" tamanho={14} /></a>
        </p>
      </header>
      <div className={s.corpoNorma}>
        <nav aria-label="Artigos" className={s.indice}>
          <ol>
            {norma.dispositivos.map((d) => (
              <li key={d.artigo}>
                <Link href={`/acervo/${norma.id}?art=${encodeURIComponent(d.artigo)}`} aria-current={d.artigo === art ? "true" : undefined}
                  onClick={(e) => {
                    e.preventDefault();
                    setArt(d.artigo);
                    router.replace(`/acervo/${norma.id}?art=${encodeURIComponent(d.artigo)}`, { scroll: false });
                  }}>
                  {d.rotulo}
                </Link>
              </li>
            ))}
          </ol>
        </nav>
        <article className={s.artigo} aria-live="polite">
          {atual && atual.hierarquia.length > 0 && <p className={s.trilha}>{atual.hierarquia.join(" › ")}</p>}
          {erroTexto && <Nota tom="erro">{erroTexto}</Nota>}
          {texto?.art === art && (
            <div className="texto">
              {texto.partes.map((p) => <TextoDispositivo key={p.parte} texto={p.texto} />)}
            </div>
          )}
          {!art && <p className={s.estado}>Esta norma não tem artigos indexados.</p>}
        </article>
      </div>
    </div>
  );
}
