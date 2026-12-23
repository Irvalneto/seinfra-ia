export type Modo = "consulta" | "analise" | "parecer" | "checklist" | "nota_tecnica";

export type CitacaoNorma = {
  norma_id: string;
  norma_titulo: string;
  rotulo: string;
  artigo: string;
  situacao: string;
  nota_vigencia: string;
  fonte_url: string;
};

export type CitacaoPagina = { documento_id: number; nome: string; pagina: number };

export type Citacao = CitacaoNorma | CitacaoPagina;

export const ehCitacaoNorma = (c: Citacao): c is CitacaoNorma => "norma_id" in c;

export type DocumentoGerado = { id: number; tipo: string; titulo: string; url: string; avisos: string[] };

export type Mensagem = {
  papel: "usuario" | "assistente";
  conteudo: string;
  citacoes: Citacao[];
  avisos: string[];
  modo: Modo | null;
  criada_em: string;
  documentos?: DocumentoGerado[];
};

export type ResumoConversa = { id: number; titulo: string; atualizada_em: string };
export type Conversa = ResumoConversa & { mensagens: Mensagem[] };

export type StatusDocumento = "recebido" | "processando" | "pronto" | "parcial" | "erro" | "expirado";

export type Peca = { peca: string; paginas: number[] | string; [k: string]: unknown };

export type DocumentoEnviado = {
  id: number;
  conversa_id: number;
  nome_original: string;
  tipo: "pdf" | "docx";
  tamanho_bytes: number;
  paginas_total: number;
  paginas_processadas: number;
  status: StatusDocumento;
  erro: string | null;
  criado_em: string;
  expira_em: string;
  sumario?: unknown;
};

export type Norma = {
  id: string;
  titulo: string;
  tipo: string;
  numero: string;
  ano: number;
  orgao: string;
  ementa: string;
  situacao: string;
  nota_vigencia: string;
};

export type ItemIndice = { rotulo: string; artigo: string; hierarquia: string[] };
export type NormaCompleta = Norma & { fonte_url: string; dispositivos: ItemIndice[] };

export type Dispositivo = {
  norma_id: string;
  norma_titulo: string;
  rotulo: string;
  artigo: string;
  parte: number;
  hierarquia: string[];
  texto: string;
  situacao: string;
  nota_vigencia: string;
  fonte_url: string;
};

export type PaginaProcesso = { documento_id: number; numero: number; texto: string; origem: string };

export type Usuario = { id: number; email: string; nome: string; [k: string]: unknown };

export type EventoSSE =
  | { tipo: "texto"; texto: string }
  | { tipo: "ferramenta"; nome: string; args: Record<string, unknown> }
  | { tipo: "citacoes"; itens: Citacao[] }
  | { tipo: "aviso"; texto: string }
  | { tipo: "erro"; mensagem: string; temporario: boolean }
  | { tipo: "documento"; documento: DocumentoGerado }
  | { tipo: "fim"; resposta: string; citacoes: Citacao[]; avisos: string[]; documentos: unknown[]; completa: boolean };
