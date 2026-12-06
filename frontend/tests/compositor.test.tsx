import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { Compositor } from "@/components/Compositor";
import { guardarRascunho, lerRascunho } from "@/lib/sessao";

beforeEach(() => {
  sessionStorage.clear();
  localStorage.clear();
});

function montar(props: Partial<React.ComponentProps<typeof Compositor>> = {}) {
  const enviar = vi.fn();
  const parar = vi.fn();
  render(<Compositor conversaId={5} onEnviar={enviar} aoParar={parar} emAndamento={false} {...props} />);
  return { enviar, parar, u: userEvent.setup(), campo: screen.getByRole("textbox", { name: "Pergunta" }) };
}

describe("Compositor", () => {
  it("Enter envia o texto aparado com o modo atual", async () => {
    const { enviar, u, campo } = montar();
    await u.type(campo, "  Qual o limite do aditivo?  {Enter}");
    expect(enviar).toHaveBeenCalledWith("Qual o limite do aditivo?", "consulta");
    expect(campo).toHaveValue("");
  });

  it("Shift+Enter quebra a linha sem enviar", async () => {
    const { enviar, u, campo } = montar();
    await u.type(campo, "linha 1{Shift>}{Enter}{/Shift}linha 2");
    expect(enviar).not.toHaveBeenCalled();
    expect(campo).toHaveValue("linha 1\nlinha 2");
  });

  it("texto vazio não envia", async () => {
    const { enviar, u, campo } = montar();
    await u.type(campo, "   {Enter}");
    await u.click(screen.getByRole("button", { name: "Enviar" }));
    expect(enviar).not.toHaveBeenCalled();
  });

  it("muda o modo e lembra a escolha", async () => {
    const { enviar, u, campo } = montar();
    await u.click(screen.getByRole("radio", { name: "Análise" }));
    await u.type(campo, "Analise o processo{Enter}");
    expect(enviar).toHaveBeenCalledWith("Analise o processo", "analise");
    expect(localStorage.getItem("seinfra:modo")).toBe("analise");
  });

  it("Parecer oferece checklist e nota técnica", async () => {
    const { enviar, u, campo } = montar();
    await u.click(screen.getByRole("radio", { name: "Parecer" }));
    await u.selectOptions(screen.getByRole("combobox", { name: "Tipo de minuta" }), "nota_tecnica");
    await u.type(campo, "Redija{Enter}");
    expect(enviar).toHaveBeenCalledWith("Redija", "nota_tecnica");
  });

  it("durante a resposta o botão vira Parar e não envia", async () => {
    const { enviar, parar, u, campo } = montar({ emAndamento: true });
    await u.type(campo, "outra{Enter}");
    expect(enviar).not.toHaveBeenCalled();
    await u.click(screen.getByRole("button", { name: "Parar" }));
    expect(parar).toHaveBeenCalled();
  });

  it("guarda o rascunho ao digitar e restaura ao abrir", async () => {
    guardarRascunho(5, "Rascunho antigo");
    const { u, campo } = montar();
    expect(campo).toHaveValue("Rascunho antigo");
    await u.type(campo, " mais");
    expect(lerRascunho(5)).toBe("Rascunho antigo mais");
  });

  it("o foco vai para o campo ao abrir a conversa", () => {
    const { campo } = montar();
    expect(campo).toHaveFocus();
  });

  it("mostra a ação de anexar quando recebida", () => {
    montar({ acaoAnexar: <button type="button">Anexar processo</button> });
    expect(screen.getByRole("button", { name: "Anexar processo" })).toBeInTheDocument();
  });
});
