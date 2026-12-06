"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";
import { useSessao } from "@/lib/sessao";
import { TrocarSenha } from "./TrocarSenha";
import s from "./area.module.css";

export function BarraSuperior() {
  const caminho = usePathname();
  const { usuario, sair } = useSessao();
  const [trocando, setTrocando] = useState(false);
  const secao = caminho.startsWith("/acervo") ? "acervo" : caminho.startsWith("/admin") ? "admin" : "consulta";
  const atual = (nome: string) => (secao === nome ? "page" : undefined);
  return (
    <header className={s.barra}>
      <Link href="/" className={s.casa}>Controle Interno<span className={s.sufixo}> · SEINFRA</span></Link>
      <nav className={s.navegacao} aria-label="Seções">
        <Link href="/" aria-current={atual("consulta")}>Consulta</Link>
        <Link href="/acervo" aria-current={atual("acervo")}>Acervo</Link>
        {usuario?.admin && <Link href="/admin/normas" aria-current={atual("admin")}>Administração</Link>}
      </nav>
      <div className={s.usuario}>
        {usuario && (
          <button type="button" className={s.conta} aria-expanded={trocando} title="Trocar minha senha"
            onClick={() => setTrocando((v) => !v)}>
            <span>{usuario.nome}</span><span className={s.contaCurta}>Conta</span>
          </button>
        )}
        <button type="button" className={s.sair} onClick={sair}>Sair</button>
      </div>
      {trocando && <TrocarSenha aoFechar={() => setTrocando(false)} />}
    </header>
  );
}
