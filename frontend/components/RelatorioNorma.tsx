"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { api, ErroApi } from "@/lib/api";
import { formatarData } from "@/lib/datas";
import { type DetalheNorma, INTERVALO_SONDAGEM, ROTULO_STATUS, SEM_ARTIGOS, sondar, TOM_STATUS } from "@/lib/normasEnviadas";
import s from "./admin.module.css";

const lista = (xs: (string | number)[]) => (xs.length ? xs.join(", ") : "nenhuma");

export function RelatorioNorma({ id }: { id: string }) {
  const router = useRouter();
  const [n, setN] = useState<DetalheNorma | null>(null);
  const [erro, setErro] = useState("");
  const [confirmando, setConfirmando] = useState(false);
  const [ocupado, setOcupado] = useState(false);
  const caminho = `/api/admin/normas/${encodeURIComponent(id)}`;

  // Erro de carga separado do erro das ações: some sozinho quando a próxima consulta dá certo
  const [erroCarga, setErroCarga] = useState("");
  const [rodada, setRodada] = useState(0);

  const carregar = useCallback(() => {
    api.get<DetalheNorma>(caminho).then(
      (x) => { setN(x); setErroCarga(""); },
      (e) => setErroCarga(e instanceof ErroApi ? e.message : "Não foi possível carregar a norma."))
      .finally(() => setRodada((r) => r + 1));
  }, [caminho]);
  useEffect(carregar, [carregar]);
  useEffect(() => {
    if (!n || !sondar([n.status])) return;
    const t = setTimeout(carregar, INTERVALO_SONDAGEM);
    return () => clearTimeout(t);
  }, [n, rodada, carregar]);

  async function aprovar() {
    setErro("");
    setOcupado(true);
    try {
      await api.post(`${caminho}/aprovar`);
      setN((x) => (x ? { ...x, status: "indexando", erro: null } : x));
    } catch (e) {
      setErro(e instanceof ErroApi ? e.message : "Não foi possível aprovar.");
    } finally {
      setOcupado(false);
    }
  }

  async function descartar() {
    setErro("");
    try {
      await api.delete(caminho);
      router.replace("/admin/normas");
    } catch (e) {
      setErro(e instanceof ErroApi ? e.message : "Não foi possível descartar.");
    }
  }

  if (!n) return erroCarga ? <p role="alert" className={s.erro}>{erroCarga}</p> : null;
  const r = n.relatorio;
  const semArtigos = !!r?.alertas.includes(SEM_ARTIGOS);
  const conferivel = n.status === "aguardando_aprovacao" || n.status === "erro_cota";
  const descartavel = n.status !== "aprovada" && n.status !== "indexando";

  return (
    <>
      <p className={s.meta} style={{ marginBottom: 8 }}><Link href="/admin/normas" className={s.texto}>← Normas enviadas</Link></p>
      <div className={s.cabecalho}>
        <div style={{ minWidth: 0 }}>
          <h1 className={s.titulo} style={{ overflowWrap: "anywhere" }}>{n.ficha.titulo}</h1>
          <p className={s.apoio}>
            {n.ficha.orgao} · <span style={{ overflowWrap: "anywhere" }}>{n.id}</span> · enviada em {formatarData(n.criado_em)}
            {" · "}<span className={s.situacao} data-tom={TOM_STATUS[n.status]}>{ROTULO_STATUS[n.status]}</span>
          </p>
        </div>
      </div>
      {n.erro && <p role="alert" className={s.erro}>{n.erro}</p>}
      {n.status === "erro_cota" && (
        <p className={s.dica}>A cota diária do Gemini acabou durante a inclusão. Nada entrou pela metade; tente de novo amanhã.</p>
      )}
      {r && (
        <section aria-labelledby="relatorio">
          <h2 id="relatorio" className={s.oculto}>Relatório de conversão</h2>
          <dl className={s.grade} style={{ margin: "16px 0" }}>
            <div><dt className={s.rotulo}>Artigos</dt><dd>{r.n_artigos}{r.ultimo_artigo ? ` (último: ${r.ultimo_artigo})` : ""}</dd></div>
            <div><dt className={s.rotulo}>Lacunas na numeração</dt><dd>{lista(r.lacunas)}</dd></div>
            <div><dt className={s.rotulo}>Páginas sem texto</dt><dd>{lista(r.paginas_sem_texto)}</dd></div>
            <div><dt className={s.rotulo}>Alertas</dt><dd>{r.alertas.length ? r.alertas.join("; ") : "nenhum"}</dd></div>
          </dl>
          {semArtigos && (
            <p className={s.erro}>A conversão não encontrou artigos. Descarte e envie de novo, talvez com a leitura de páginas escaneadas.</p>
          )}
        </section>
      )}
      <div className={s.acoes} style={{ margin: "16px 0" }}>
        {conferivel && (
          <button type="button" className={s.primario} disabled={semArtigos || ocupado} onClick={aprovar}
            title={semArtigos ? "A conversão não encontrou artigos." : undefined}>
            {n.status === "erro_cota" ? "Tentar de novo" : "Aprovar e incluir no acervo"}
          </button>
        )}
        {n.status === "aprovada" && <Link href={`/acervo/${encodeURIComponent(n.id)}`} className={s.contorno}>Abrir no acervo</Link>}
        {r && <a href={`${caminho}/markdown`} className={s.contorno} download>Baixar .md</a>}
        {descartavel && <button type="button" className={s.contorno} onClick={() => setConfirmando(true)}>Descartar</button>}
      </div>
      {confirmando && (
        <div className={s.confirmar} role="group" aria-label="Confirmar descarte">
          <p>Descartar esta norma? O PDF e o relatório são apagados; ela não entra no acervo.</p>
          <div className={s.acoes}>
            <button type="button" className={s.perigo} aria-label="Confirmar descarte" onClick={descartar}>Descartar</button>
            <button type="button" className={s.contorno} onClick={() => setConfirmando(false)}>Cancelar</button>
          </div>
        </div>
      )}
      {(erro || erroCarga) && <p role="alert" className={s.erro}>{erro || erroCarga}</p>}
      {n.dispositivos && n.dispositivos.length > 0 && (
        <section className={s.secao} aria-labelledby="dispositivos">
          <h2 id="dispositivos">Dispositivos detectados ({n.dispositivos.length})</h2>
          <p className={s.dica} style={{ marginBottom: 12 }}>Confira se a divisão saiu certa: cada linha é um trecho que a busca vai citar.</p>
          <ol className={s.dispositivos}>
            {n.dispositivos.map((d, i) => (
              <li key={i}><strong>{d.rotulo}</strong> <span className={s.meta}>{d.inicio}</span></li>
            ))}
          </ol>
        </section>
      )}
    </>
  );
}
