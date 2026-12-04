import { expect, test } from "@playwright/test";
import { DOC_DEMO, mensagensDemonstracao, simularApi } from "./fixtures";

// Capturas para a revisão de design (.impeccable/review). Fora do `npm run e2e`.
const PASTA = "../.impeccable/review";
test.use({ deviceScaleFactor: 2 });

for (const [nome, largura, altura] of [["desktop", 1440, 900], ["mobile", 390, 844]] as const) {
  test(`@capturas conversa ${nome}`, async ({ page }) => {
    await page.setViewportSize({ width: largura, height: altura });
    await simularApi(page, { mensagens: mensagensDemonstracao(), documentos: [DOC_DEMO] });
    await page.goto("/c/5");
    await expect(page.getByRole("table")).toBeVisible();
    if (largura >= 1100) {
      await page.getByRole("link", { name: "art. 125" }).first().click();
      await expect(page.getByText("o contratado será obrigado a aceitar", { exact: false })).toBeVisible();
    }
    await page.evaluate(() => document.fonts.ready);
    await page.mouse.move(0, 0);
    await page.screenshot({ path: `${PASTA}/${nome}.png` });
  });
}

test("@capturas painel e folha no celular", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await simularApi(page, { mensagens: mensagensDemonstracao(), documentos: [DOC_DEMO] });
  await page.goto("/c/5");
  await page.getByRole("link", { name: "14" }).first().click();
  await expect(page.getByRole("complementary").getByText("TERMO ADITIVO Nº 02/2026", { exact: false })).toBeVisible();
  await page.waitForTimeout(300);
  await page.screenshot({ path: `${PASTA}/mobile-painel.png` });
});

test("@capturas login", async ({ page }) => {
  await simularApi(page, { logado: false });
  await page.goto("/login");
  await page.getByLabel("E-mail").fill("servidor@seinfra.br");
  await page.getByLabel("Senha", { exact: true }).fill("errada");
  await page.getByRole("button", { name: "Entrar" }).click();
  await expect(page.getByText("E-mail ou senha incorretos.")).toBeVisible();
  await page.screenshot({ path: `${PASTA}/login.png` });
});

test("@capturas acervo", async ({ page }) => {
  await simularApi(page);
  await page.goto("/acervo");
  await expect(page.getByRole("region", { name: "TCM-PA" })).toBeVisible();
  await page.screenshot({ path: `${PASTA}/acervo.png` });
  await page.goto("/acervo/lei-14133-2021?art=125");
  await expect(page.getByText("o contratado será obrigado a aceitar", { exact: false })).toBeVisible();
  await page.screenshot({ path: `${PASTA}/acervo-norma.png` });
});

test("@capturas escuro", async ({ page }) => {
  await page.emulateMedia({ colorScheme: "dark" });
  await simularApi(page, { mensagens: mensagensDemonstracao(), documentos: [DOC_DEMO] });
  await page.goto("/c/5");
  await page.getByRole("link", { name: "art. 125" }).first().click();
  await expect(page.getByText("o contratado será obrigado a aceitar", { exact: false })).toBeVisible();
  await page.screenshot({ path: `${PASTA}/desktop-escuro.png` });
});
