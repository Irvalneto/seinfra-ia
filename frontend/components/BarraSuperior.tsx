"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useSessao } from "@/lib/sessao";
import s from "./area.module.css";

export function BarraSuperior() {
  const caminho = usePathname();
  const { usuario, sair } = useSessao();
  const naConsulta = !caminho.startsWith("/acervo");
  return (
    <header className={s.barra}>
      <Link href="/" className={s.casa}>Controle Interno<span className={s.sufixo}> · SEINFRA</span></Link>
      <nav className={s.navegacao} aria-label="Seções">
        <Link href="/" aria-current={naConsulta ? "page" : undefined}>Consulta</Link>
        <Link href="/acervo" aria-current={naConsulta ? undefined : "page"}>Acervo</Link>
      </nav>
      <div className={s.usuario}>
        {usuario && <span>{usuario.nome}</span>}
        <button type="button" className={s.sair} onClick={sair}>Sair</button>
      </div>
    </header>
  );
}
