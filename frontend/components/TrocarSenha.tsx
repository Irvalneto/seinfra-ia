"use client";

import { useState } from "react";
import { api, ErroApi } from "@/lib/api";
import s from "./admin.module.css";

/** Troca da própria senha: pede a atual; as outras sessões da pessoa são encerradas pelo servidor. */
export function TrocarSenha({ aoFechar }: { aoFechar: () => void }) {
  const [atual, setAtual] = useState("");
  const [nova, setNova] = useState("");
  const [repetir, setRepetir] = useState("");
  const [erro, setErro] = useState("");
  const [feito, setFeito] = useState(false);
  const [enviando, setEnviando] = useState(false);

  async function enviar(e: React.FormEvent) {
    e.preventDefault();
    setErro("");
    if (nova !== repetir) return setErro("As senhas novas não conferem.");
    setEnviando(true);
    try {
      await api.post("/api/me/senha", { atual, nova });
      setFeito(true);
      setAtual(""); setNova(""); setRepetir("");
    } catch (e) {
      setErro(e instanceof ErroApi ? e.message : "Não foi possível trocar a senha.");
    } finally {
      setEnviando(false);
    }
  }

  return (
    <div className={s.trocarSenha} role="dialog" aria-label="Trocar minha senha">
      <h2>Trocar minha senha</h2>
      <form className={s.formulario} onSubmit={enviar} noValidate>
        <div className={s.campo}>
          <label htmlFor="senha-atual">Senha atual</label>
          <input id="senha-atual" type="password" autoComplete="current-password" value={atual}
            onChange={(e) => setAtual(e.target.value)} required />
        </div>
        <div className={s.campo}>
          <label htmlFor="senha-nova">Senha nova</label>
          <input id="senha-nova" type="password" autoComplete="new-password" value={nova}
            onChange={(e) => setNova(e.target.value)} required />
          <span className={s.dica}>Pelo menos 10 caracteres. Você continua conectado aqui; nos outros aparelhos, sai.</span>
        </div>
        <div className={s.campo}>
          <label htmlFor="senha-repetir">Repita a senha nova</label>
          <input id="senha-repetir" type="password" autoComplete="new-password" value={repetir}
            onChange={(e) => setRepetir(e.target.value)} required />
        </div>
        {erro && <p role="alert" className={s.erro}>{erro}</p>}
        {feito && <p role="status" className={s.ok}>Senha trocada.</p>}
        <div className={s.acoes}>
          <button type="submit" className={s.primario} disabled={enviando}>Trocar senha</button>
          <button type="button" className={s.contorno} onClick={aoFechar}>Fechar</button>
        </div>
      </form>
    </div>
  );
}
