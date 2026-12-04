"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";

/** Abre a conversa mais recente ou começa uma nova. */
export default function Inicio() {
  const router = useRouter();
  useEffect(() => {
    let ativo = true;
    (async () => {
      const r = await fetch("/api/conversas");
      if (r.status === 401) return router.replace("/login?voltar=%2F");
      const lista: { id: number }[] = r.ok ? await r.json() : [];
      const id = lista[0]?.id ?? (await (await fetch("/api/conversas", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: "{}",
      })).json()).id;
      if (ativo) router.replace(`/c/${id}`);
    })();
    return () => { ativo = false; };
  }, [router]);
  return <p className="ui" style={{ padding: 24, color: "var(--tinta-2)" }}>Abrindo…</p>;
}
