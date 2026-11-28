import { test, expect } from "@playwright/test";

test("project creation stays gated until Pollar account onboarding is configured", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByRole("link", { name: "Start a project" }).click();
  await expect(
    page.getByRole("heading", { name: "Account setup is not ready." }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Select Wallet" }),
  ).toHaveCount(0);
});
