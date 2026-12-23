import type { Metadata } from "next";
import { Suspense } from "react";
import { FormularioLogin } from "./FormularioLogin";
import s from "./login.module.css";

export const metadata: Metadata = { title: "Entrar" };

export default function Login() {
  return (
    <main className={s.pagina}>
      <div className={s.folha}>
        <p className={s.casa}>Controle Interno · SEINFRA</p>
        <h1 className={s.titulo}>Entrar</h1>
        <p className={s.apoio}>Consulta às normas e análise de processos de obras e serviços de engenharia.</p>
        <Suspense>
          <FormularioLogin />
        </Suspense>
        <p className={s.rodape}>Acesso restrito. Se esqueceu a senha, peça a redefinição ao administrador do sistema.</p>
      </div>
    </main>
  );
}
