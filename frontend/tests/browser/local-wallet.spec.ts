import { test, expect } from "@playwright/test";
import { createPrivateKey, sign } from "node:crypto";
import { Connection, Keypair } from "@solana/web3.js";

test("live local wallet creates, funds, claims, and completes a project", async ({ page }) => {
  test.skip(
    !process.env.POLLAR_E2E_STORAGE_STATE,
    "Funding a project requires a signed-in Pollar payment session.",
  );
  test.setTimeout(180000);
  const connection = new Connection("http://127.0.0.1:18899", "confirmed");
  expect(await connection.getGenesisHash()).not.toBe("EtWTRABZaYq6iMfeYKouRu166VU2xqa1");
  expect(await connection.getGenesisHash()).not.toBe("5eykt4UsFv8P8NJdTREpY1vzqKqZKvdp");
  const wallet = Keypair.generate();
  const signature = await connection.requestAirdrop(wallet.publicKey, 1_000_000_000);
  const block = await connection.getLatestBlockhash();
  expect((await connection.confirmTransaction({ signature, ...block }, "confirmed")).value.err).toBeNull();
  // The disposable signing key stays in Node. The page sees only a Phantom-compatible provider.
  const key = createPrivateKey({
    key: Buffer.concat([Buffer.from("302e020100300506032b657004220420", "hex"), Buffer.from(wallet.secretKey.slice(0, 32))]),
    format: "der", type: "pkcs8",
  });
  await page.exposeFunction("localTestSign", (bytes: number[]) => Array.from(sign(null, Buffer.from(bytes), key)));
  await page.addInitScript(({ publicBytes }) => {
    type TestWindow = Window & {
      localTestSign: (bytes: number[]) => Promise<number[]>;
      isPhantomInstalled: boolean;
      phantom: { solana: typeof provider };
    };
    const events = new Map<string, Set<(...args: unknown[]) => void>>();
    const provider = {
      isPhantom: true,
      isConnected: false,
      publicKey: { toBytes: () => Uint8Array.from(publicBytes) },
      on(name: string, fn: (...args: unknown[]) => void) {
        if (!events.has(name)) events.set(name, new Set());
        events.get(name)!.add(fn); return this;
      },
      off(name: string, fn: (...args: unknown[]) => void) { events.get(name)?.delete(fn); return this; },
      removeListener(name: string, fn: (...args: unknown[]) => void) { return this.off(name, fn); },
      async connect() { this.isConnected = true; },
      async disconnect() { this.isConnected = false; events.get("disconnect")?.forEach(fn => fn()); },
      async signMessage(message: Uint8Array) {
        return { signature: Uint8Array.from(await (window as unknown as TestWindow).localTestSign(Array.from(message))) };
      },
      async signTransaction(tx: import("@solana/web3.js").Transaction) {
        const message = tx.serializeMessage();
        const signature = await (window as unknown as TestWindow).localTestSign(Array.from(message));
        const BufferClass = message.constructor as typeof import("buffer").Buffer;
        tx.addSignature(tx.feePayer!, BufferClass.from(signature));
        return tx;
      },
    };
    (window as unknown as TestWindow).isPhantomInstalled = true;
    (window as unknown as TestWindow).phantom = { solana: provider };
  }, { publicBytes: Array.from(wallet.publicKey.toBytes()) });
  const errors: string[] = [];
  page.on("pageerror", error => errors.push(error.message));
  await page.goto("/create");
  await page.getByRole("button", { name: "Create account", exact: true }).click();
  await page.getByLabel("Username").fill("Browser Builder");
  await page.getByLabel("Email").fill(`browser-${Date.now()}@example.com`);
  await page.getByLabel("Password").fill("browser-test-password-42");
  await page.getByRole("dialog").getByRole("button", { name: "Create account", exact: true }).click();
  await page.getByRole("button", { name: "Select Wallet" }).click();
  await page.getByRole("button", { name: /Phantom/ }).click();
  await page.goto("/profile");
  await expect(page.getByLabel("Username")).toBeVisible({ timeout: 30000 });
  await page.getByLabel("Username").fill("Browser Builder");
  await page.getByLabel("Your story").fill("Building projects with a local wallet.");
  await page.getByRole("button", { name: "Save profile", exact: true }).click();
  await expect(page.getByText("Your profile has been updated.")).toBeVisible();
  await page.goto("/create");
  const name = "Browser-" + wallet.publicKey.toBase58().slice(0, 10);
  await page.getByLabel("Project name", { exact: false }).fill(name);
  await page.getByLabel("Tell the story").fill("A real local wallet transaction test.");
  await page.getByLabel("Funding goal").fill("0.001");
  await page.getByLabel("Milestone 1 title").fill("Deliver the local prototype");
  await page.getByRole("button", { name: "Create project", exact: true }).click();
  await expect(page.getByRole("heading", { name, exact: true })).toBeVisible({ timeout: 60000 });
  await page.getByLabel("Contribution in SOL").fill("0.001");
  await page.getByRole("button", { name: "Back this project" }).click();
  await expect(page.getByRole("heading", { name: "Funding goal reached." })).toBeVisible({ timeout: 45000 });
  const claimed = page.waitForResponse(response => response.url().endsWith("/confirm") && response.request().method() === "POST");
  await page.getByRole("button", { name: "Claim earned equity" }).click();
  expect((await (await claimed).json()).amount).toBe("1500000");
  await page.getByRole("button", { name: "Complete milestone", exact: true }).click();
  await expect(page.locator(".milestone.finished")).toHaveCount(1, { timeout: 45000 });
  await page.screenshot({ path: "../.tmp/local-wallet-project.png", fullPage: true });
  await page.goto("/dashboard");
  await expect(page.locator(".project-card").filter({ hasText: name })).toBeVisible({ timeout: 30000 });
  expect(errors).toEqual([]);
});
