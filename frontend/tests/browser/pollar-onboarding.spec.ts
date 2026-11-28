import { test, expect } from "@playwright/test";

test("project creation offers normal account registration without Pollar", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByRole("link", { name: "Start a project" }).click();
  await expect(
    page.getByRole("heading", { name: "Create your CollabForge account." }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Create account", exact: true }).click();
  await expect(
    page.getByRole("dialog", { name: "Create your account." }),
  ).toBeVisible();
  await expect(page.getByLabel("Email")).toBeVisible();
  await expect(page.getByText("Pollar is only used when you choose to make Solana payments.")).toBeVisible();
});
