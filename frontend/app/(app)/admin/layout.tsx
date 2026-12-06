"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect } from "react";
import { useSessao } from "@/lib/sessao";
import s from "@/components/admin.module.css";

/** Só administradores: o servidor recusa as rotas /api/admin (403); aqui, quem não é admin volta ao início. */
export default function LayoutAdmin({ children }: { children: React.ReactNode }) {
  const { usuario } = useSessao();
  const router = useRouter();
  const caminho = usePathname();
  const negado = usuario !== null && !usuario.admin;

  useEffect(() => {
    if (negado) router.replace("/");
  }, [negado, router]);

  if (!usuario?.admin) return null;
  return (
    <main className={s.pagina}>
      <nav className={s.subnav} aria-label="Administração">
        <Link href="/admin/normas" aria-current={caminho.startsWith("/admin/normas") ? "page" : undefined}>Normas</Link>
        <Link href="/admin/usuarios" aria-current={caminho.startsWith("/admin/usuarios") ? "page" : undefined}>Usuários</Link>
      </nav>
      {children}
    </main>
  );
}
