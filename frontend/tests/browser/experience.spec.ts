import { test, expect } from "@playwright/test";

test("dark theme persists, hero responds to dragging, and sections reveal", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await page.setViewportSize({ width: 1440, height: 1000 });
  const errors: string[] = [];
  page.on("pageerror", error => errors.push(error.message));
  await page.goto("/");
  await expect(page.getByRole("heading", { name: /Great ideas/ })).toBeVisible();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  const hero = page.locator(".interactive-hero");
  await expect(hero).toHaveClass(/is-revealed/);
  const card = page.locator(".idea-card");
  const box = (await card.boundingBox())!;
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width / 2 + 45, box.y + box.height / 2 + 25, { steps: 8 });
  await expect(card).toHaveClass(/is-dragging/);
  await expect.poll(() => card.evaluate(el => parseFloat((el as HTMLElement).style.getPropertyValue("--drag-x")))).toBeGreaterThan(30);
  await page.mouse.up();
  await expect(card).not.toHaveClass(/is-dragging/);
  await expect.poll(() => card.evaluate(el => (el as HTMLElement).style.getPropertyValue("--drag-x"))).toBe("0px");
  const callout = page.locator(".bottom-callout");
  await expect(callout).not.toHaveClass(/is-revealed/);
  await callout.scrollIntoViewIfNeeded();
  await expect(callout).toHaveClass(/is-revealed/);
  await page.getByRole("button", { name: "Switch to light mode" }).click();
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  await page.getByRole("button", { name: "Switch to dark mode" }).click();
  for (const item of await page.locator(".project-card, .bottom-callout").all()) {
    await item.scrollIntoViewIfNeeded();
    await expect(item).toHaveCSS("opacity", "1");
  }
  await page.getByRole("heading", { name: /Great ideas/ }).scrollIntoViewIfNeeded();
  await page.mouse.move(10, 10);
  await page.screenshot({ path: "../.tmp/dark-explore.png", fullPage: true });
  await page.goto("/create");
  await expect(page.locator(".form-panel")).toHaveCSS("background-color", "rgb(21, 30, 48)");
  expect(errors).toEqual([]);
});

test("mobile dark layout and reduced-motion settings remain usable", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/");
  await expect(page.getByRole("heading", { name: /Great ideas/ })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await expect(page.locator(".hero-content")).toHaveCSS("opacity", "1");
  await expect(page.locator(".idea-card")).toHaveCSS("translate", "none");
  await page.getByRole("button", { name: "Switch to light mode" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  await page.getByRole("button", { name: "Switch to dark mode" }).click();
  await page.screenshot({ path: "../.tmp/dark-mobile.png", fullPage: true });
});
