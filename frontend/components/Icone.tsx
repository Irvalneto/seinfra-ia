/** Ícones desenhados num só traço (1.5px, cantos arredondados), 20×20. */
const CAMINHOS = {
  mais: "M10 4.5v11M4.5 10h11",
  lixeira: "M4.5 6h11M8 6V4.5h4V6M6 6l.7 9.5h6.6L14 6",
  clipe: "M14.5 9.5l-4.8 4.8a3 3 0 01-4.2-4.2l5.3-5.3a2 2 0 012.8 2.8l-5.2 5.2a1 1 0 01-1.4-1.4l4.6-4.6",
  fechar: "M5.5 5.5l9 9M14.5 5.5l-9 9",
  lista: "M4 6h12M4 10h12M4 14h12",
  enviar: "M10 15.5v-11M5.5 9L10 4.5 14.5 9",
  parar: "M6.5 6.5h7v7h-7z",
  externo: "M11.5 4.5h4v4M15.5 4.5L9.5 10.5M13.5 11.5v4h-9v-9h4",
  baixar: "M10 4.5v8M6.5 9.5L10 13l3.5-3.5M4.5 15.5h11",
  alerta: "M10 4l6.5 11.5h-13zM10 9v3M10 13.8v.2",
  voltar: "M15.5 10h-11M9 5.5L4.5 10 9 14.5",
  livro: "M4.5 5c2-1 4-1 5.5.5 1.5-1.5 3.5-1.5 5.5-.5v10c-2-1-4-1-5.5.5-1.5-1.5-3.5-1.5-5.5-.5zM10 5.5v10",
} as const;

export type NomeIcone = keyof typeof CAMINHOS;

export function Icone({ nome, tamanho = 18 }: { nome: NomeIcone; tamanho?: number }) {
  return (
    <svg width={tamanho} height={tamanho} viewBox="0 0 20 20" fill="none" stroke="currentColor"
      strokeWidth={1.5} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
      <path d={CAMINHOS[nome]} />
    </svg>
  );
}
