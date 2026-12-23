import { expect, test } from "@playwright/test";

// Contra o backend real (uvicorn + Gemini). Fora do `npm run e2e`; rode com `npm run e2e:vivo`.
test("@vivo pergunta real cita o art. 125", async ({ page }) => {
  test.setTimeout(180_000);
  const email = process.env.SEINFRA_E2E_EMAIL, senha = process.env.SEINFRA_E2E_SENHA;
  test.skip(!email || !senha, "defina SEINFRA_E2E_EMAIL e SEINFRA_E2E_SENHA");
  await page.goto("/login");
  await page.getByLabel("E-mail").fill(email!);
  await page.getByLabel("Senha", { exact: true }).fill(senha!);
  await page.getByRole("button", { name: "Entrar" }).click();
  await page.getByRole("button", { name: "Nova consulta" }).click();
  await expect(page.getByRole("heading", { name: "Consulta ao acervo" })).toBeVisible({ timeout: 30_000 });
  const campo = page.getByRole("textbox", { name: "Pergunta" });
  await campo.fill("Qual o limite de acréscimo em contrato de obra por aditivo?");
  await campo.press("Enter");
  const resposta = page.locator("main article").last();
  await expect(resposta.getByRole("button", { name: /Art\. 125/ })).toBeVisible({ timeout: 150_000 });
});
