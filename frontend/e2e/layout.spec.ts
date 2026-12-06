import { expect, test } from "@playwright/test";
import { mensagensExtremas, simularApi } from "./fixtures";

for (const largura of [390, 768, 1280, 1440]) {
  test(`sem rolagem horizontal com conteúdo extremo a ${largura}px`, async ({ page }) => {
    await page.setViewportSize({ width: largura, height: 900 });
    await simularApi(page, { mensagens: mensagensExtremas(), tituloNormaLongo: true });
    await page.goto("/c/5");
    await expect(page.getByRole("table")).toBeAttached();
    await page.getByRole("button", { name: /Art\. 7/ }).first().click();
    await expect(page.getByRole("complementary", { name: "Dispositivo citado" }).getByText("Texto do artigo.")).toBeVisible();
    const { rolagem, janela } = await page.evaluate(() => ({ rolagem: document.documentElement.scrollWidth, janela: window.innerWidth }));
    expect(rolagem).toBeLessThanOrEqual(janela);
    const tabela = page.locator("[data-rolagem=horizontal]");
    expect(await tabela.evaluate((t) => t.scrollWidth > t.clientWidth)).toBe(true);
  });
}

test("abaixo de 1100px o painel é gaveta", async ({ page }) => {
  await page.setViewportSize({ width: 1024, height: 800 });
  await simularApi(page, { mensagens: mensagensExtremas() });
  await page.goto("/c/5");
  const painel = page.getByRole("complementary", { name: "Dispositivo citado" });
  await expect(page.getByRole("table")).toBeAttached();
  await expect(painel).toBeHidden();
  await page.getByRole("link", { name: "art. 125" }).first().click();
  await expect(painel).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(painel).toBeHidden();
});

test("teclado alcança compositor e remissões com foco visível", async ({ page }) => {
  await simularApi(page, { mensagens: mensagensExtremas() });
  await page.goto("/c/5");
  await expect(page.getByRole("textbox", { name: "Pergunta" })).toBeFocused();
  const remissao = page.getByRole("link", { name: "art. 125" }).first();
  await remissao.focus();
  await page.keyboard.press("Tab");
  await page.keyboard.press("Shift+Tab");
  await expect(remissao).toBeFocused();
  expect(await remissao.evaluate((e) => getComputedStyle(e).outlineStyle)).not.toBe("none");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "Art. 125" })).toBeFocused();
});
