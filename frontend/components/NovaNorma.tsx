"use client";

import { useEffect, useState } from "react";
import { api, ErroApi } from "@/lib/api";
import { type CamposFicha, montarFicha, ORGAOS, type ResumoNorma, SITUACOES } from "@/lib/normasEnviadas";
import s from "./admin.module.css";

const VAZIO: CamposFicha = { id: "", titulo: "", tipo: "", numero: "", ano: "", orgao: "", situacao: "vigente",
  ementa: "", nota_vigencia: "", apelidos: "", ocr: false, duasColunas: false };

export function NovaNorma({ aoEnviar }: { aoEnviar: (n: ResumoNorma) => void }) {
  const [c, setC] = useState<CamposFicha>(VAZIO);
  const [idEditado, setIdEditado] = useState(false);
  const [arquivo, setArquivo] = useState<File | null>(null);
  const [progresso, setProgresso] = useState<number | null>(null);
  const [erro, setErro] = useState("");
  const muda = (k: keyof CamposFicha) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) =>
    setC((x) => ({ ...x, [k]: e.target.type === "checkbox" ? (e.target as HTMLInputElement).checked : e.target.value }));

  useEffect(() => {
    if (idEditado || !c.tipo.trim() || !c.numero.trim() || !/^\d{4}$/.test(c.ano)) return;
    const ctl = new AbortController();
    const q = new URLSearchParams({ tipo: c.tipo, numero: c.numero, ano: c.ano });
    api.get<{ id: string }>(`/api/admin/normas/sugerir-id?${q}`, ctl.signal)
      .then((r) => setC((x) => ({ ...x, id: r.id })), () => {});
    return () => ctl.abort();
  }, [c.tipo, c.numero, c.ano, idEditado]);

  async function enviar(e: React.FormEvent) {
    e.preventDefault();
    setErro("");
    if (!arquivo) return setErro("Escolha o PDF da norma.");
    if (!c.id || !c.titulo || !c.tipo || !c.numero || !c.ano || !c.orgao)
      return setErro("Preencha título, tipo, número, ano, órgão e identificador.");
    setProgresso(0);
    try {
      const n = await api.upload<ResumoNorma>("/api/admin/normas", arquivo, setProgresso,
        { ficha: JSON.stringify(montarFicha(c)) });
      aoEnviar({ ...n, titulo: c.titulo, orgao: c.orgao });
      setC(VAZIO);
      setIdEditado(false);
      setArquivo(null);
      (e.target as HTMLFormElement).reset();
    } catch (e) {
      setErro(e instanceof ErroApi ? e.message : "Não foi possível enviar a norma.");
    } finally {
      setProgresso(null);
    }
  }

  return (
    <section className={s.secao} aria-labelledby="nova-norma">
      <h2 id="nova-norma">Incluir norma</h2>
      <p className={s.dica} style={{ marginBottom: 16 }}>
        Envie o PDF e preencha a ficha. O sistema converte o texto e monta um relatório; a norma só entra no acervo
        depois que você conferir e aprovar.
      </p>
      <form className={s.formulario} onSubmit={enviar} noValidate>
        <div className={s.campo}>
          <label htmlFor="n-titulo">Título</label>
          <input id="n-titulo" type="text" value={c.titulo} onChange={muda("titulo")} placeholder="Instrução Normativa nº 9/2026/TCMPA" />
        </div>
        <div className={s.grade}>
          <div className={s.campo}>
            <label htmlFor="n-tipo">Tipo</label>
            <input id="n-tipo" type="text" value={c.tipo} onChange={muda("tipo")} placeholder="Instrução Normativa" />
          </div>
          <div className={s.campo}>
            <label htmlFor="n-numero">Número</label>
            <input id="n-numero" type="text" value={c.numero} onChange={muda("numero")} />
          </div>
          <div className={s.campo}>
            <label htmlFor="n-ano">Ano</label>
            <input id="n-ano" type="text" inputMode="numeric" maxLength={4} value={c.ano} onChange={muda("ano")} />
          </div>
          <div className={s.campo}>
            <label htmlFor="n-orgao">Órgão</label>
            <select id="n-orgao" value={c.orgao} onChange={muda("orgao")}>
              <option value="" disabled>Escolha</option>
              {ORGAOS.map((o) => <option key={o} value={o}>{o}</option>)}
            </select>
          </div>
          <div className={s.campo}>
            <label htmlFor="n-situacao">Situação</label>
            <select id="n-situacao" value={c.situacao} onChange={muda("situacao")}>
              {SITUACOES.map((o) => <option key={o} value={o}>{o[0].toUpperCase() + o.slice(1)}</option>)}
            </select>
          </div>
          <div className={s.campo}>
            <label htmlFor="n-id">Identificador</label>
            <input id="n-id" type="text" value={c.id} spellCheck={false}
              onChange={(e) => { setIdEditado(true); muda("id")(e); }} />
            <span className={s.dica}>Letras minúsculas, números e hífens. Aparece nos links das citações.</span>
          </div>
        </div>
        <div className={s.campo}>
          <label htmlFor="n-ementa">Ementa (opcional)</label>
          <textarea id="n-ementa" value={c.ementa} onChange={muda("ementa")} />
        </div>
        <div className={s.grade}>
          <div className={s.campo}>
            <label htmlFor="n-nota">Nota de vigência (opcional)</label>
            <input id="n-nota" type="text" value={c.nota_vigencia} onChange={muda("nota_vigencia")} />
          </div>
          <div className={s.campo}>
            <label htmlFor="n-apelidos">Apelidos (separados por vírgula)</label>
            <input id="n-apelidos" type="text" value={c.apelidos} onChange={muda("apelidos")} placeholder="IN 9, IN do GEO-Obras" />
          </div>
        </div>
        <div className={s.campo}>
          <label htmlFor="n-pdf">PDF da norma</label>
          <input id="n-pdf" type="file" accept="application/pdf,.pdf" onChange={(e) => setArquivo(e.target.files?.[0] ?? null)} />
        </div>
        <label className={s.marcar}>
          <input type="checkbox" checked={c.ocr} onChange={muda("ocr")} />
          <span>Ler páginas escaneadas (OCR). Use quando o PDF for imagem; a conversão demora mais.</span>
        </label>
        <label className={s.marcar}>
          <input type="checkbox" checked={c.duasColunas} onChange={muda("duasColunas")} />
          <span>Diário oficial em duas colunas</span>
        </label>
        {erro && <p role="alert" className={s.erro}>{erro}</p>}
        {progresso !== null && <p role="status" className={s.dica}>Enviando… {Math.round(progresso * 100)}%</p>}
        <div className={s.acoes}>
          <button type="submit" className={s.primario} disabled={progresso !== null}>Enviar para conversão</button>
        </div>
      </form>
    </section>
  );
}
