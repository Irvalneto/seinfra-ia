"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { api, ErroApi } from "@/lib/api";
import { usePainel } from "@/lib/painel";
import { ehCitacaoNorma, type Citacao, type CitacaoNorma, type CitacaoPagina, type Dispositivo, type PaginaProcesso } from "@/lib/tipos";
import { Icone } from "./Icone";
import { TextoDispositivo } from "./TextoDispositivo";
import { Nota } from "./Nota";
import s from "./painel.module.css";
import a from "./area.module.css";

const ORIGEM: Record<string, string> = {
  texto: "texto digital", ocr_gemini: "OCR", ocr_tesseract: "OCR", ocr_claude: "OCR", ocr_omniroute: "OCR",
  pendente_ocr: "OCR pendente: página ainda sem texto", vazia: "página sem texto",
};

type Carga<T> = { estado: "carregando" } | { estado: "ok"; dados: T } | { estado: "erro"; mensagem: string };

function useCarga<T>(caminho: string | null): Carga<T> {
  const [carga, setCarga] = useState<Carga<T>>({ estado: "carregando" });
  useEffect(() => {
    if (!caminho) return;
    const ctl = new AbortController();
    setCarga({ estado: "carregando" });
    api.get<T>(caminho, ctl.signal).then(
      (dados) => setCarga({ estado: "ok", dados }),
      (e) => (e as Error).name !== "AbortError" &&
        setCarga({ estado: "erro", mensagem: e instanceof ErroApi ? e.message : "Não foi possível carregar." }),
    );
    return () => ctl.abort();
  }, [caminho]);
  return carga;
}

/** Coluna à direita (gaveta em telas estreitas) com o dispositivo ou a folha citada. */
export function Painel({ recentes = [] }: { recentes?: Citacao[] }) {
  const { alvo, citacoes, aberto, abrir, fechar } = usePainel();
  const titulo = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    if (aberto && alvo) titulo.current?.focus();
  }, [aberto, alvo]);

  let conteudo: React.ReactNode;
  if (alvo === null || alvo === "lista") {
    const lista = alvo === "lista" ? citacoes : recentes;
    conteudo = lista.length === 0
      ? <p className={s.vazio}>Clique numa remissão da resposta (art. ou fls.) para ler aqui o texto citado.</p>
      : <ListaCitacoes titulo={titulo} lista={lista} ambigua={alvo === "lista"} aoEscolher={(c) => abrir(c, citacoes.length ? citacoes : lista)} />;
  } else if (ehCitacaoNorma(alvo)) {
    conteudo = <DispositivoCitado key={`${alvo.norma_id}:${alvo.artigo}`} citacao={alvo} titulo={titulo} />;
  } else {
    conteudo = <FolhaCitada key={`${alvo.documento_id}:${alvo.pagina}`} citacao={alvo} titulo={titulo} />;
  }

  return (
    <aside className={a.colunaPainel} aria-label="Dispositivo citado" data-aberto={aberto} data-painel
      onKeyDown={(e) => { if (e.key === "Escape" && aberto) { e.stopPropagation(); fechar(); } }}>
      <div className={s.cabeca}>
        <p>Texto citado</p>
        {alvo !== null && alvo !== "lista" && citacoes.length > 1 && (
          <button type="button" className={s.voltar} onClick={() => abrir("lista", citacoes)}>Todas as remissões</button>
        )}
        <button type="button" className={s.fechar} onClick={fechar} aria-label="Fechar o painel">
          <Icone nome="fechar" tamanho={16} />
        </button>
      </div>
      <div className={s.corpo}>{conteudo}</div>
    </aside>
  );
}

function ListaCitacoes({ lista, ambigua, aoEscolher, titulo }: {
  lista: Citacao[]; ambigua: boolean; aoEscolher: (c: Citacao) => void; titulo: React.Ref<HTMLHeadingElement>;
}) {
  return (
    <>
      <h2 ref={titulo} tabIndex={-1} className={s.tituloLista}>{ambigua ? "Qual destas?" : "Remissões da última resposta"}</h2>
      {ambigua && <p className={s.explica}>A menção bate com mais de uma citação. Escolha a que quer ler.</p>}
      <ul className={s.lista}>
        {lista.map((c) => (
          <li key={ehCitacaoNorma(c) ? `${c.norma_id}:${c.artigo}` : `${c.documento_id}:${c.pagina}`}>
            <button type="button" onClick={() => aoEscolher(c)}>
              <span className={s.rotulo}>{ehCitacaoNorma(c) ? c.rotulo : `fls. ${c.pagina}`}</span>
              <span className={s.de}>{ehCitacaoNorma(c) ? c.norma_titulo : c.nome}</span>
            </button>
          </li>
        ))}
      </ul>
    </>
  );
}

function DispositivoCitado({ citacao, titulo }: { citacao: CitacaoNorma; titulo: React.Ref<HTMLHeadingElement> }) {
  const carga = useCarga<Dispositivo[]>(`/api/normas/${encodeURIComponent(citacao.norma_id)}/dispositivos/${encodeURIComponent(citacao.artigo)}`);
  const partes = carga.estado === "ok" ? carga.dados : [];
  const base = partes[0] ?? citacao;
  const revogada = base.situacao === "revogada";
  const trilha = partes[0]?.hierarquia?.filter(Boolean).join(" › ");
  return (
    <article>
      <h2 ref={titulo} tabIndex={-1} className={s.titulo}>
        {revogada ? <s>{base.rotulo}</s> : base.rotulo}
      </h2>
      <p className={s.norma}>{base.norma_titulo}</p>
      <p className={s.situacao} data-situacao={base.situacao}>{base.situacao}</p>
      {base.nota_vigencia && <p className={s.vigencia}>{base.nota_vigencia}</p>}
      {trilha && <p className={s.trilha}>{trilha}</p>}
      {carga.estado === "carregando" && <p className={s.carregando}>Carregando o texto…</p>}
      {carga.estado === "erro" && <Nota tom="erro">{carga.mensagem}</Nota>}
      {partes.length > 0 && (
        <div className={`texto ${s.textoNorma}`}>
          {partes.map((p) => <TextoDispositivo key={p.parte} texto={p.texto} />)}
        </div>
      )}
      <p className={s.acoes}>
        <Link href={`/acervo/${encodeURIComponent(citacao.norma_id)}?art=${encodeURIComponent(citacao.artigo)}`}>Abrir no acervo</Link>
        <a href={base.fonte_url} target="_blank" rel="noopener noreferrer">
          Ver na fonte <Icone nome="externo" tamanho={14} />
        </a>
      </p>
    </article>
  );
}

function FolhaCitada({ citacao, titulo }: { citacao: CitacaoPagina; titulo: React.Ref<HTMLHeadingElement> }) {
  const carga = useCarga<PaginaProcesso>(`/api/documentos-enviados/${citacao.documento_id}/paginas/${citacao.pagina}`);
  return (
    <article>
      <h2 ref={titulo} tabIndex={-1} className={s.titulo}>fls. {citacao.pagina}</h2>
      <p className={s.norma}>{citacao.nome}</p>
      {carga.estado === "ok" && <p className={s.origem}>Texto da página: {ORIGEM[carga.dados.origem] ?? carga.dados.origem}</p>}
      {carga.estado === "carregando" && <p className={s.carregando}>Carregando a página…</p>}
      {carga.estado === "erro" && <Nota tom="erro">{carga.mensagem}</Nota>}
      {carga.estado === "ok" && <div className={`texto ${s.textoFolha}`}>{carga.dados.texto || "Página sem texto."}</div>}
    </article>
  );
}
