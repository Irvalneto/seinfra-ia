export type StatusNorma = "convertendo" | "aguardando_aprovacao" | "erro" | "indexando" | "erro_cota" | "aprovada";

export const ROTULO_STATUS: Record<StatusNorma, string> = {
  convertendo: "Convertendo…",
  aguardando_aprovacao: "Aguardando sua conferência",
  erro: "Erro na conversão",
  indexando: "Entrando no acervo…",
  erro_cota: "Cota do Gemini esgotada",
  aprovada: "No acervo",
};

export const TOM_STATUS: Partial<Record<StatusNorma, "erro" | "pendente">> = {
  erro: "erro", erro_cota: "erro", aguardando_aprovacao: "pendente",
};

export const INTERVALO_SONDAGEM = 3000;

/** Enquanto houver norma em trabalho no servidor, a tela se atualiza sozinha. */
export const sondar = (status: string[]) => status.some((s) => s === "convertendo" || s === "indexando");

export const ORGAOS = ["União", "Pará", "TCM-PA", "Belém"] as const;
export const SITUACOES = ["vigente", "parcialmente revogada", "revogada"] as const;
export const SEM_ARTIGOS = "Nenhum artigo detectado";

export type ResumoNorma = { id: string; titulo: string; orgao: string; status: StatusNorma; erro: string | null;
  criado_em: string; atualizado_em: string };

export type Relatorio = { n_dispositivos: number; n_artigos: number; ultimo_artigo: number | null; lacunas: number[];
  paginas_sem_texto: number[]; alertas: string[] };

export type DetalheNorma = { id: string; ficha: Record<string, unknown> & { titulo: string; orgao: string };
  nome_original: string; status: StatusNorma; erro: string | null; relatorio: Relatorio | null;
  dispositivos: { rotulo: string; inicio: string }[] | null; criado_em: string; atualizado_em: string };

export type CamposFicha = { id: string; titulo: string; tipo: string; numero: string; ano: string; orgao: string;
  situacao: string; ementa: string; nota_vigencia: string; apelidos: string; ocr: boolean; duasColunas: boolean };

/** Os campos do formulário no formato que a API espera (FichaNorma). */
export function montarFicha(c: CamposFicha) {
  return {
    id: c.id.trim(), titulo: c.titulo.trim(), tipo: c.tipo.trim(), numero: c.numero.trim(), ano: Number(c.ano),
    orgao: c.orgao, situacao: c.situacao, ementa: c.ementa.trim(), nota_vigencia: c.nota_vigencia.trim(),
    apelidos: c.apelidos.split(",").map((a) => a.trim()).filter(Boolean), ocr: c.ocr, colunas: c.duasColunas ? "auto" : 1,
  };
}
