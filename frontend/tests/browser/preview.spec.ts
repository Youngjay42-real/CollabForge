import { test, expect } from "@playwright/test";
test("desktop exploration, demo safeguards, and all five pages", async ({
  page,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.setViewportSize({ width: 1440, height: 1080 });
  await page.goto("/");
  await expect(
    page.getByRole("heading", { name: /Great ideas/ }),
  ).toBeVisible();
  await expect(page.locator(".project-card")).toHaveCount(6);
  await page.getByRole("button", { name: "Open to back", exact: true }).click();
  await expect(page.locator(".project-card")).toHaveCount(4);
  await page.getByRole("button", { name: "All projects", exact: true }).click();
  await page
    .getByRole("textbox", { name: "Search loaded projects" })
    .fill("Pixel");
  await expect(page.locator(".project-card")).toHaveCount(1);
  await page.getByRole("textbox", { name: "Search loaded projects" }).fill("");
  await page.screenshot({ path: "../.tmp/demo-desktop.png", fullPage: true });
  await page
    .locator(".project-card")
    .filter({ hasText: "Pixel Atlas" })
    .click();
  await expect(
    page.getByRole("heading", { name: "Pixel Atlas", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Back this project" }),
  ).toBeDisabled();
  await expect(
    page.getByRole("button", { name: "Claim earned equity" }),
  ).toBeDisabled();
  await expect(page.getByText("Estimated equity (1.5×)")).toBeVisible();
  await page.goto("/create");
  await expect(
    page.getByRole("heading", { name: "Bring your idea to life." }),
  ).toBeVisible();
  await expect(page.getByLabel("Project name")).toBeDisabled();
  await page.goto("/dashboard");
  await expect(
    page.getByRole("heading", { name: "Look what you’re building." }),
  ).toBeVisible();
  await expect(page.locator(".project-card")).toHaveCount(2);
  await page.goto("/profile");
  await expect(
    page.getByRole("heading", { name: "A little about you." }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Save profile" }),
  ).toBeDisabled();
  expect(errors).toEqual([]);
});
test("mobile preview stays within the viewport without connecting a wallet", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await expect(
    page.getByRole("heading", { name: /Great ideas/ }),
  ).toBeVisible();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true);
  await page.screenshot({ path: "../.tmp/demo-mobile.png", fullPage: true });
  await expect(page.getByRole("button", { name: "Select Wallet" })).toHaveCount(
    0,
  );
});
