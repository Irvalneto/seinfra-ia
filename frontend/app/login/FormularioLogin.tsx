"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { api, ErroApi } from "@/lib/api";
import { destinoSeguro } from "@/lib/sessao";
import s from "./login.module.css";

export function FormularioLogin() {
  const router = useRouter();
  const voltar = useSearchParams().get("voltar");
  const [email, setEmail] = useState("");
  const [senha, setSenha] = useState("");
  const [verSenha, setVerSenha] = useState(false);
  const [erro, setErro] = useState("");
  const [enviando, setEnviando] = useState(false);

  async function entrar(e: React.FormEvent) {
    e.preventDefault();
    setErro("");
    setEnviando(true);
    try {
      await api.post("/api/login", { email, senha });
      router.replace(destinoSeguro(voltar));
    } catch (falha) {
      setErro(falha instanceof ErroApi ? falha.message : "Não foi possível entrar. Tente de novo.");
      setEnviando(false);
    }
  }

  return (
    <form className={s.formulario} onSubmit={entrar} noValidate={false}>
      <div className={s.campo}>
        <label htmlFor="email">E-mail</label>
        <input id="email" type="email" autoComplete="username" required value={email}
          onChange={(e) => setEmail(e.target.value)} aria-describedby={erro ? "erro-login" : undefined} />
      </div>
      <div className={s.campo}>
        <label htmlFor="senha">Senha</label>
        <div className={s.senha}>
          <input id="senha" type={verSenha ? "text" : "password"} autoComplete="current-password" required
            value={senha} onChange={(e) => setSenha(e.target.value)} aria-describedby={erro ? "erro-login" : undefined} />
          <button type="button" className={s.mostrar} onClick={() => setVerSenha((v) => !v)}
            aria-label={verSenha ? "Ocultar senha" : "Mostrar senha"} aria-pressed={verSenha}>
            {verSenha ? "Ocultar" : "Mostrar"}
          </button>
        </div>
      </div>
      {erro && <p id="erro-login" role="alert" className={s.erro}>{erro}</p>}
      <button type="submit" className={s.entrar} disabled={enviando}>{enviando ? "Entrando…" : "Entrar"}</button>
    </form>
  );
}
