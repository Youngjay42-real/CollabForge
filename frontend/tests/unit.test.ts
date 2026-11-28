import test from "node:test";
import assert from "node:assert/strict";
import { Keypair } from "@solana/web3.js";
import { BorshInstructionCoder, type Idl } from "@coral-xyz/anchor";
import {
  equityFor,
  formatSol,
  fundingPercent,
  multiplier,
  parseSol,
} from "../src/lib/domain";
import { buildInitialize, deriveProject } from "../src/lib/chain";
import idl from "../src/lib/idl.json";
test("SOL input is exact beyond the floating-point safe range", () => {
  assert.equal(parseSol("9007199.254740993"), 9007199254740993n);
  assert.equal(parseSol("0.000000001"), 1n);
  assert.equal(formatSol(9007199254740993n, 9), "9,007,199.254740993");
});
test("invalid payment inputs are rejected", () => {
  for (const s of [
    "0",
    "-1",
    "NaN",
    "Infinity",
    "1e3",
    "1.0000000001",
    "",
    "18446744074",
  ])
    assert.throws(() => parseSol(s));
});
test("early rate uses pre-deposit funding and floors each deposit", () => {
  assert.equal(multiplier({ total_funded: "49", funding_goal: "100" }), 150);
  assert.equal(multiplier({ total_funded: "50", funding_goal: "100" }), 100);
  assert.equal(multiplier({ total_funded: "50", funding_goal: "101" }), 150);
  assert.equal(equityFor(3n, 150), 4n);
  assert.equal(equityFor(3n, 100), 3n);
});
test("progress is bounded", () => {
  assert.equal(fundingPercent({ funding_goal: "3", total_funded: "2" }), 66);
  assert.equal(fundingPercent({ funding_goal: "1", total_funded: "9" }), 100);
});
test("initialize instruction matches the IDL and UTF-8 PDA limits", () => {
  const wallet = Keypair.generate().publicKey;
  assert.throws(() => deriveProject(wallet, "é".repeat(17)));
  const deadline = Math.floor(Date.now() / 1000) + 86400;
  const built = buildInitialize(wallet, "Forge", 10n, 3, deadline);
  assert.equal(
    built.instruction.keys[1].pubkey.toBase58(),
    deriveProject(wallet, "Forge").toBase58(),
  );
  const decoded = new BorshInstructionCoder(idl as unknown as Idl).decode(
    built.instruction.data,
  );
  assert.equal(decoded?.name, "initialize_project");
  const args = decoded?.data as {
    name: string;
    funding_goal: { toString(): string };
    milestone_count: number;
    funding_deadline: { toString(): string };
  };
  assert.equal(args.funding_goal.toString(), "10");
  assert.equal(args.milestone_count, 3);
  assert.equal(args.funding_deadline.toString(), deadline.toString());
});
