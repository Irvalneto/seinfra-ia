import { expect, test } from "@playwright/test";
import { simularApi } from "./fixtures";

test("o administrador envia uma norma, confere o relatório e aprova", async ({ page }) => {
  await simularApi(page, { admin: true });
  await page.goto("/");
  await page.getByRole("link", { name: "Administração" }).click();
  await expect(page.getByRole("heading", { name: "Normas enviadas" })).toBeVisible();
  await expect(page.getByText("Nenhuma norma enviada ainda.")).toBeVisible();

  await page.getByLabel("Título").fill("Instrução Normativa nº 9/2026/TCMPA");
  await page.getByLabel("Tipo").fill("Instrução Normativa");
  await page.getByLabel("Número").fill("9");
  await page.getByLabel("Ano").fill("2026");
  await expect(page.getByLabel("Identificador")).toHaveValue("instrucao-normativa-9-2026");
  await page.getByLabel("Órgão").selectOption("TCM-PA");
  await page.getByLabel("PDF da norma").setInputFiles({ name: "in.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.7 teste") });
  await page.getByRole("button", { name: "Enviar para conversão" }).click();

  const linha = page.getByRole("row", { name: /Instrução Normativa nº 9\/2026\/TCMPA/ });
  await expect(linha.getByText("Convertendo…")).toBeVisible();
  await expect(linha.getByText("Aguardando sua conferência")).toBeVisible({ timeout: 10_000 });
  await linha.getByRole("link").click();

  await expect(page.getByText("Art. 1º")).toBeVisible();
  await page.getByRole("button", { name: "Aprovar e incluir no acervo" }).click();
  await expect(page.getByText("No acervo", { exact: true })).toBeVisible({ timeout: 15_000 });
  await expect(page.getByRole("link", { name: "Abrir no acervo" })).toBeVisible();
  await page.screenshot({ path: "test-results/admin-relatorio-1440.png", fullPage: true });

  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({ path: "test-results/admin-relatorio-390.png", fullPage: true });
  const { rolagem, janela } = await page.evaluate(() => ({ rolagem: document.documentElement.scrollWidth, janela: window.innerWidth }));
  expect(rolagem).toBeLessThanOrEqual(janela);
});

test("o usuário comum não vê a administração e volta ao início se abrir o endereço", async ({ page }) => {
  await simularApi(page, { admin: false });
  await page.goto("/admin/normas");
  await expect(page).toHaveURL(/\/$/);
  await expect(page.getByRole("link", { name: "Administração" })).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Normas enviadas" })).toHaveCount(0);
});

for (const tela of ["/admin/normas", "/admin/usuarios"]) {
  test(`sem rolagem horizontal a 390px em ${tela}`, async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await simularApi(page, { admin: true });
    await page.goto(tela);
    await expect(page.getByRole("navigation", { name: "Administração" })).toBeVisible();
    if (tela.endsWith("usuarios")) await expect(page.getByRole("cell", { name: "Estagiário" })).toBeVisible();
    const { rolagem, janela } = await page.evaluate(() => ({ rolagem: document.documentElement.scrollWidth, janela: window.innerWidth }));
    expect(rolagem).toBeLessThanOrEqual(janela);
    await page.screenshot({ path: `test-results/admin-${tela.split("/").pop()}-390.png`, fullPage: true });
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.screenshot({ path: `test-results/admin-${tela.split("/").pop()}-1440.png`, fullPage: true });
  });
}
