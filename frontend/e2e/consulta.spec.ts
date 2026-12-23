import { expect, test } from "@playwright/test";
import { C125, ev, fim, RESPOSTA_125, simularApi } from "./fixtures";

test("login, consulta com remissão aberta no painel", async ({ page }) => {
  await simularApi(page, {
    logado: false,
    respostas: [
      ev("ferramenta", { nome: "buscar_normas", args: {} }) + ev("texto", { texto: RESPOSTA_125.slice(0, 80) }) +
      ev("texto", { texto: RESPOSTA_125.slice(80) }) + ev("citacoes", { itens: [C125] }) +
      ev("aviso", { texto: "Resposta gerada pelo modelo reserva; o principal estava indisponível." }) +
      fim(RESPOSTA_125, [C125], ["Resposta gerada pelo modelo reserva; o principal estava indisponível."]),
    ],
  });
  await page.goto("/c/5");
  await expect(page).toHaveURL(/\/login\?voltar=%2Fc%2F5/);
  await page.getByLabel("E-mail").fill("servidor@seinfra.br");
  await page.getByLabel("Senha", { exact: true }).fill("errada");
  await page.getByRole("button", { name: "Entrar" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "E-mail ou senha" })).toHaveText("E-mail ou senha incorretos.");
  await page.getByLabel("Senha", { exact: true }).fill("senha-correta-1");
  await page.getByRole("button", { name: "Entrar" }).click();
  await expect(page).toHaveURL(/\/c\/5$/);

  const campo = page.getByRole("textbox", { name: "Pergunta" });
  await campo.fill("Qual o limite de acréscimo em contrato de obra por aditivo?");
  await campo.press("Enter");

  const nota = page.getByRole("note").filter({ hasText: "modelo reserva" });
  await expect(nota).toBeVisible();
  const corpo = page.getByText("o contratado é obrigado a aceitar", { exact: false });
  expect(await nota.evaluate((n, c) => !!(n.compareDocumentPosition(c!) & Node.DOCUMENT_POSITION_FOLLOWING), await corpo.elementHandle())).toBe(true);

  await page.getByRole("link", { name: "art. 125" }).click();
  const painel = page.getByRole("complementary", { name: "Dispositivo citado" });
  await expect(painel.getByText("o contratado será obrigado a aceitar", { exact: false })).toBeVisible();
  await expect(painel.getByText("vigente")).toBeVisible();
});

test("fluxo cortado mostra a interrupção e Tentar de novo completa", async ({ page }) => {
  const api = await simularApi(page, {
    respostas: [ev("texto", { texto: "Nas alterações unilaterais, o contratado" }), ev("texto", { texto: RESPOSTA_125 }) + fim(RESPOSTA_125, [C125])],
  });
  await page.goto("/c/5");
  const campo = page.getByRole("textbox", { name: "Pergunta" });
  await campo.fill("Qual o limite?");
  await campo.press("Enter");
  await expect(page.getByText("A resposta foi interrompida.")).toBeVisible();
  await expect(page.getByText("Nas alterações unilaterais, o contratado")).toBeVisible();
  await page.getByRole("button", { name: "Tentar de novo" }).click();
  await expect(page.getByRole("link", { name: "art. 125" })).toBeVisible();
  await expect(page.getByText("A resposta foi interrompida.")).toHaveCount(0);
  expect(api.posts).toHaveLength(2);
});
