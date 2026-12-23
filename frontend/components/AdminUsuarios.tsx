"use client";

import { Fragment, useCallback, useEffect, useState } from "react";
import { api, ErroApi } from "@/lib/api";
import { formatarData } from "@/lib/datas";
import { useSessao } from "@/lib/sessao";
import s from "./admin.module.css";

type UsuarioAdmin = { id: number; email: string; nome: string; admin: boolean; ativo: boolean; criado_em: string };
type Aberto = { id: number; tipo: "senha" | "desativar" } | null;
type Aviso = { id: number; tipo: "erro" | "ok"; texto: string } | null;

const PROPRIA = "Você não pode alterar a sua própria conta aqui.";
const mensagem = (e: unknown, padrao: string) => (e instanceof ErroApi ? e.message : padrao);

export function AdminUsuarios({ eu }: { eu?: number }) {
  const { usuario } = useSessao();
  const meuId = eu ?? usuario?.id;
  const [lista, setLista] = useState<UsuarioAdmin[] | null>(null);
  const [erroLista, setErroLista] = useState("");
  const [aberto, setAberto] = useState<Aberto>(null);
  const [aviso, setAviso] = useState<Aviso>(null);
  const [senhaNova, setSenhaNova] = useState("");

  const carregar = useCallback(() => {
    api.get<UsuarioAdmin[]>("/api/admin/usuarios").then(setLista, (e) => setErroLista(mensagem(e, "Não foi possível carregar os usuários.")));
  }, []);
  useEffect(carregar, [carregar]);

  async function alterar(u: UsuarioAdmin, campos: { admin?: boolean; ativo?: boolean }) {
    setAviso(null);
    try {
      const novo = await api.patch<UsuarioAdmin>(`/api/admin/usuarios/${u.id}`, campos);
      setLista((l) => l?.map((x) => (x.id === u.id ? { ...x, ...novo } : x)) ?? l);
      setAberto(null);
    } catch (e) {
      setAviso({ id: u.id, tipo: "erro", texto: mensagem(e, "Não foi possível alterar o usuário.") });
    }
  }

  async function salvarSenha(u: UsuarioAdmin, e: React.FormEvent) {
    e.preventDefault();
    setAviso(null);
    try {
      await api.post(`/api/admin/usuarios/${u.id}/senha`, { senha: senhaNova });
      setAberto(null);
      setSenhaNova("");
      setAviso({ id: u.id, tipo: "ok", texto: `Senha de ${u.nome} trocada. As sessões abertas dessa pessoa foram encerradas.` });
    } catch (e) {
      setAviso({ id: u.id, tipo: "erro", texto: mensagem(e, "Não foi possível trocar a senha.") });
    }
  }

  function abrir(id: number, tipo: "senha" | "desativar") {
    setAviso(null);
    setSenhaNova("");
    setAberto((a) => (a?.id === id && a.tipo === tipo ? null : { id, tipo }));
  }

  return (
    <>
      <div className={s.cabecalho}>
        <div>
          <h1 className={s.titulo}>Usuários</h1>
          <p className={s.apoio}>Quem acessa o sistema. Ninguém lê as conversas de outra pessoa, nem o administrador.</p>
        </div>
      </div>
      {erroLista && <p role="alert" className={s.erro}>{erroLista}</p>}
      {lista && (
        <div className={s.tabelaRolagem}>
          <table className={s.tabela}>
            <thead>
              <tr><th>Nome</th><th>E-mail</th><th>Papel</th><th>Situação</th><th>Criado em</th><th><span className={s.oculto}>Ações</span></th></tr>
            </thead>
            <tbody>
              {lista.map((u) => {
                const minha = u.id === meuId;
                const titulo = minha ? PROPRIA : undefined;
                return (
                  <Fragment key={u.id}>
                    <tr>
                      <td className={s.quebra}>{u.nome}</td>
                      <td className={`${s.quebra} ${s.meta}`}>{u.email}</td>
                      <td>{u.admin ? "Administrador" : "Usuário"}</td>
                      <td><span className={s.situacao} data-tom={u.ativo ? undefined : "erro"}>{u.ativo ? "Ativo" : "Desativado"}</span></td>
                      <td className={s.meta}>{formatarData(u.criado_em)}</td>
                      <td className={s.colAcoes}>
                        <div className={s.acoes}>
                          <button type="button" className={s.texto} disabled={minha} title={titulo}
                            onClick={() => abrir(u.id, "senha")}>Trocar senha</button>
                          <button type="button" className={s.texto} disabled={minha} title={titulo}
                            onClick={() => alterar(u, { admin: !u.admin })}>{u.admin ? "Tirar de administrador" : "Tornar administrador"}</button>
                          {u.ativo ? (
                            <button type="button" className={s.texto} disabled={minha} title={titulo}
                              onClick={() => abrir(u.id, "desativar")}>Desativar</button>
                          ) : (
                            <button type="button" className={s.texto} disabled={minha} title={titulo}
                              onClick={() => alterar(u, { ativo: true })}>Reativar</button>
                          )}
                        </div>
                      </td>
                    </tr>
                    {(aberto?.id === u.id || aviso?.id === u.id) && (
                      <tr>
                        <td colSpan={6}>
                          {aberto?.id === u.id && aberto.tipo === "desativar" && (
                            <div className={s.confirmar} role="group" aria-label="Confirmar desativação">
                              <p>Desativar {u.nome}? A pessoa sai na hora e não consegue mais entrar.</p>
                              <div className={s.acoes}>
                                <button type="button" className={s.perigo} aria-label="Confirmar desativação"
                                  onClick={() => alterar(u, { ativo: false })}>Desativar</button>
                                <button type="button" className={s.contorno} onClick={() => setAberto(null)}>Cancelar</button>
                              </div>
                            </div>
                          )}
                          {aberto?.id === u.id && aberto.tipo === "senha" && (
                            <form className={s.confirmar} onSubmit={(e) => salvarSenha(u, e)}>
                              <div className={s.campo}>
                                <label htmlFor={`senha-${u.id}`}>Senha nova de {u.nome}</label>
                                <input id={`senha-${u.id}`} type="password" autoComplete="new-password" value={senhaNova}
                                  onChange={(e) => setSenhaNova(e.target.value)} />
                                <span className={s.dica}>Pelo menos 10 caracteres. Passe a senha à pessoa por um canal seguro.</span>
                              </div>
                              <div className={s.acoes} style={{ marginTop: 10 }}>
                                <button type="submit" className={s.primario}>Salvar senha</button>
                                <button type="button" className={s.contorno} onClick={() => setAberto(null)}>Cancelar</button>
                              </div>
                            </form>
                          )}
                          {aviso?.id === u.id && (
                            <p role={aviso.tipo === "erro" ? "alert" : "status"} className={aviso.tipo === "erro" ? s.erro : s.ok}>
                              {aviso.texto}
                            </p>
                          )}
                        </td>
                      </tr>
                    )}
                  </Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      <NovoUsuario aoCriar={(u) => setLista((l) => (l ? [...l, u] : [u]))} />
    </>
  );
}

function NovoUsuario({ aoCriar }: { aoCriar: (u: UsuarioAdmin) => void }) {
  const [nome, setNome] = useState("");
  const [email, setEmail] = useState("");
  const [senha, setSenha] = useState("");
  const [repetir, setRepetir] = useState("");
  const [admin, setAdmin] = useState(false);
  const [erro, setErro] = useState("");
  const [feito, setFeito] = useState("");
  const [enviando, setEnviando] = useState(false);

  async function criar(e: React.FormEvent) {
    e.preventDefault();
    setErro("");
    setFeito("");
    if (senha !== repetir) return setErro("As senhas não conferem.");
    setEnviando(true);
    try {
      const u = await api.post<UsuarioAdmin>("/api/admin/usuarios", { nome, email, senha, admin });
      aoCriar(u);
      setFeito(`${u.nome} pode entrar com o e-mail ${u.email}.`);
      setNome(""); setEmail(""); setSenha(""); setRepetir(""); setAdmin(false);
    } catch (e) {
      setErro(mensagem(e, "Não foi possível criar o usuário."));
    } finally {
      setEnviando(false);
    }
  }

  return (
    <section className={s.secao} aria-labelledby="novo-usuario">
      <h2 id="novo-usuario">Novo usuário</h2>
      <form className={s.formulario} onSubmit={criar} noValidate>
        <div className={s.grade}>
          <div className={s.campo}>
            <label htmlFor="novo-nome">Nome</label>
            <input id="novo-nome" type="text" autoComplete="off" value={nome} onChange={(e) => setNome(e.target.value)} />
          </div>
          <div className={s.campo}>
            <label htmlFor="novo-email">E-mail</label>
            <input id="novo-email" type="email" autoComplete="off" value={email} onChange={(e) => setEmail(e.target.value)} />
          </div>
          <div className={s.campo}>
            <label htmlFor="novo-senha">Senha inicial</label>
            <input id="novo-senha" type="password" autoComplete="new-password" value={senha} onChange={(e) => setSenha(e.target.value)} />
          </div>
          <div className={s.campo}>
            <label htmlFor="novo-repetir">Repita a senha</label>
            <input id="novo-repetir" type="password" autoComplete="new-password" value={repetir} onChange={(e) => setRepetir(e.target.value)} />
          </div>
        </div>
        <label className={s.marcar}>
          <input type="checkbox" checked={admin} onChange={(e) => setAdmin(e.target.checked)} />
          <span>Administrador (pode incluir normas e gerir usuários)</span>
        </label>
        <p className={s.dica}>A senha precisa ter pelo menos 10 caracteres. A pessoa pode trocá-la depois, pelo nome dela na barra.</p>
        {erro && <p role="alert" className={s.erro}>{erro}</p>}
        {feito && <p role="status" className={s.ok}>{feito}</p>}
        <div className={s.acoes}>
          <button type="submit" className={s.primario} disabled={enviando}>Criar usuário</button>
        </div>
      </form>
    </section>
  );
}
