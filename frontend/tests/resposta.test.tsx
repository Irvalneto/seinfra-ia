import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { Resposta } from "@/components/Resposta";
import type { CitacaoNorma, Mensagem } from "@/lib/tipos";

const c125: CitacaoNorma = {
  norma_id: "lei-14133-2021", norma_titulo: "Lei nº 14.133/2021", rotulo: "Art. 125", artigo: "125",
  situacao: "vigente", nota_vigencia: "", fonte_url: "https://x",
};
const c65: CitacaoNorma = {
  norma_id: "lei-8666-1993", norma_titulo: "Lei nº 8.666/1993", rotulo: "Art. 65", artigo: "65",
  situacao: "revogada", nota_vigencia: "Revogada pela Lei 14.133/2021.", fonte_url: "https://y",
};

const msg = (m: Partial<Mensagem>): Mensagem => ({
  papel: "assistente", conteudo: "", citacoes: [], avisos: [], modo: "consulta", criada_em: "2026-12-04T10:00:00-03:00", ...m,
});

describe("Resposta", () => {
  it("mostra os avisos como notas antes do corpo", () => {
    render(<Resposta mensagem={msg({ conteudo: "Corpo da resposta.", avisos: ["Citação não verificada no acervo: art. 9."] })} />);
    const nota = screen.getByRole("note");
    expect(nota).toHaveTextContent("Citação não verificada no acervo: art. 9.");
    const corpo = screen.getByText("Corpo da resposta.");
    expect(nota.compareDocumentPosition(corpo) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("mostra o aviso de modelo reserva", () => {
    render(<Resposta mensagem={msg({ conteudo: "x", avisos: ["Resposta gerada pelo modelo reserva."] })} />);
    expect(screen.getByRole("note")).toHaveTextContent("modelo reserva");
  });

  it("tabela larga rola dentro do próprio bloco", () => {
    const tabela = "| a | b |\n|---|---|\n| 1 | 2 |";
    render(<Resposta mensagem={msg({ conteudo: tabela })} />);
    const t = screen.getByRole("table");
    expect(t.parentElement).toHaveAttribute("data-rolagem", "horizontal");
  });

  it("remissão abre o dispositivo no painel", async () => {
    const abrir = vi.fn();
    render(<Resposta mensagem={msg({ conteudo: "Conforme o art. 125.", citacoes: [c125] })} aoAbrir={abrir} />);
    await userEvent.click(screen.getByRole("link", { name: "art. 125" }));
    expect(abrir).toHaveBeenCalledWith(c125, [c125]);
  });

  it("imagem no markdown do modelo não é carregada", () => {
    const { container } = render(<Resposta mensagem={msg({ conteudo: "Veja ![resumo](https://atacante.example/x?q=segredo) aqui." })} />);
    expect(container.querySelector("img")).toBeNull();
    expect(container.innerHTML).not.toContain("atacante.example");
  });

  it("link #remissao-N escrito pelo próprio modelo vira texto e não derruba a página", () => {
    const aoAbrir = vi.fn();
    render(<Resposta mensagem={msg({ conteudo: "Veja [isto](#remissao-99) agora." })} aoAbrir={aoAbrir} />);
    expect(screen.queryByRole("link", { name: "isto" })).toBeNull();
    expect(screen.getByText(/Veja isto agora/)).toBeInTheDocument();
  });

  it("lista as citações; norma revogada diz revogada por escrito", () => {
    render(<Resposta mensagem={msg({ conteudo: "Texto.", citacoes: [c125, c65] })} />);
    const revogada = screen.getByRole("button", { name: /Art\. 65.*revogada/ });
    expect(revogada.querySelector("s")).toHaveTextContent("Art. 65");
    expect(screen.getByRole("button", { name: /Art\. 125.*Lei nº 14\.133/ })).toBeInTheDocument();
  });

  it("minuta gerada aparece com link de download e o aviso de minuta", () => {
    render(<Resposta mensagem={msg({ conteudo: "Segue a minuta." })}
      documentos={[{ id: 7, tipo: "parecer", titulo: "Parecer sobre aditivo", url: "/api/documentos/7", avisos: ["Minuta para revisão humana."] }]} />);
    expect(screen.getByRole("link", { name: /baixar DOCX/ })).toHaveAttribute("href", "/api/documentos/7");
    expect(screen.getByText("Parecer sobre aditivo")).toBeInTheDocument();
    expect(screen.getByText("Minuta para revisão humana.")).toBeInTheDocument();
  });
});
