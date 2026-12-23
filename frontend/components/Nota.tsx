import { Icone } from "./Icone";
import s from "./resposta.module.css";

/** Nota à margem: aviso que o texto nunca esconde (faixa âmbar, fio à esquerda, ícone e texto). */
export function Nota({ children, tom = "aviso" }: { children: React.ReactNode; tom?: "aviso" | "erro" }) {
  return (
    <div role="note" className={s.nota} data-tom={tom}>
      <Icone nome="alerta" tamanho={16} />
      <div>{children}</div>
    </div>
  );
}
