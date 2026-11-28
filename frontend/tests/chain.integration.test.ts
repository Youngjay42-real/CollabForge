import test from "node:test";
import assert from "node:assert/strict";
import { randomBytes } from "node:crypto";
import {
  BorshAccountsCoder,
  BorshInstructionCoder,
  BN,
  type Idl,
} from "@coral-xyz/anchor";
import {
  ComputeBudgetProgram,
  Connection,
  Keypair,
  PublicKey,
  SystemProgram,
  Transaction,
  TransactionInstruction,
  sendAndConfirmTransaction,
} from "@solana/web3.js";
import {
  getAccount,
  getMint,
  getAssociatedTokenAddressSync,
  TOKEN_PROGRAM_ID,
  ASSOCIATED_TOKEN_PROGRAM_ID,
} from "@solana/spl-token";
import idl from "../src/lib/idl.json";
import { buildInitialize, PROGRAM_ID } from "../src/lib/chain";

test(
  "escrow, permissions, exact payouts, and replay-safe equity on local validator",
  { timeout: 180000 },
  async () => {
    const connection = new Connection(
      process.env.ANCHOR_PROVIDER_URL || "http://127.0.0.1:18899",
      "confirmed",
    );
    const genesis = await connection.getGenesisHash();
    assert.notEqual(
      genesis,
      "EtWTRABZaYq6iMfeYKouRu166VU2xqa1",
      "Integration tests are local-only",
    );
    assert.notEqual(
      genesis,
      "5eykt4UsFv8P8NJdTREpY1vzqKqZKvdp",
      "Integration tests are local-only",
    );
    const payer = Keypair.generate(),
      creator = Keypair.generate(),
      first = Keypair.generate(),
      second = Keypair.generate(),
      verifier = Keypair.generate();
    for (const k of [payer, creator, first, second, verifier]) {
      const sig = await connection.requestAirdrop(k.publicKey, 1_000_000_000);
      const block = await connection.getLatestBlockhash();
      assert.equal(
        (
          await connection.confirmTransaction(
            { signature: sig, ...block },
            "confirmed",
          )
        ).value.err,
        null,
      );
    }
    const name = "cf-" + randomBytes(8).toString("hex"),
      built = buildInitialize(
        creator.publicKey,
        name,
        10n,
        3,
        Math.floor(Date.now() / 1000) + 86400,
      ),
      project = built.project,
      mint = built.mint;
    const coder = new BorshInstructionCoder(idl as unknown as Idl),
      accounts = new BorshAccountsCoder(idl as unknown as Idl);
    const key = (pubkey: PublicKey, isSigner = false, isWritable = false) => ({
      pubkey,
      isSigner,
      isWritable,
    });
    const instruction = (
      name: string,
      keys: ReturnType<typeof key>[],
      data: Record<string, unknown> = {},
    ) =>
      new TransactionInstruction({
        programId: PROGRAM_ID,
        keys,
        data: coder.encode(name, data),
      });
    let transactionNonce = 0;
    const send = (ix: TransactionInstruction, signers: Keypair[]) =>
      sendAndConfirmTransaction(
        connection,
        new Transaction().add(
          ComputeBudgetProgram.setComputeUnitLimit({
            units: 250000 + transactionNonce++,
          }),
          ix,
        ),
        [payer, ...signers],
        { commitment: "confirmed" },
      );
    const contribution = (k: Keypair) =>
      PublicKey.findProgramAddressSync(
        [
          Buffer.from("contribution"),
          project.toBuffer(),
          k.publicKey.toBuffer(),
        ],
        PROGRAM_ID,
      )[0];
    const deposit = (k: Keypair, amount: number) =>
      instruction(
        "contribute",
        [
          key(k.publicKey, true, true),
          key(project, false, true),
          key(contribution(k), false, true),
          key(SystemProgram.programId),
        ],
        { amount: new BN(amount) },
      );
    const complete = (k: Keypair, index: number) =>
      instruction(
        "complete_milestone",
        [
          key(k.publicKey, true),
          key(project, false, true),
          key(creator.publicKey, false, true),
        ],
        { index },
      );
    const claim = (k: Keypair) =>
      instruction("claim_equity", [
        key(k.publicKey, true, true),
        key(project),
        key(contribution(k), false, true),
        key(mint, false, true),
        key(getAssociatedTokenAddressSync(mint, k.publicKey), false, true),
        key(TOKEN_PROGRAM_ID),
        key(ASSOCIATED_TOKEN_PROGRAM_ID),
        key(SystemProgram.programId),
      ]);
    const fetchAccount = async (type: string, address: PublicKey) => {
      const info = await connection.getAccountInfo(address);
      assert.ok(info);
      return accounts.decode(type, info.data) as Record<
        string,
        BN | number | PublicKey[]
      >;
    };
    const rejects = async (
      ix: TransactionInstruction,
      signers: Keypair[],
      name: string,
      code: number,
    ) => {
      await assert.rejects(
        () => send(ix, signers),
        (e: unknown) => {
          const error = e as { logs?: string[] };
          assert.match(
            String(e) + (error.logs || []).join("\n"),
            new RegExp(name + "|0x" + code.toString(16)),
          );
          return true;
        },
      );
    };
    await send(built.instruction, [creator]);
    const info = await connection.getAccountInfo(project);
    assert.ok(info);
    const rent = await connection.getMinimumBalanceForRentExemption(
      info.data.length,
    );
    assert.equal(info.lamports, rent);
    const initialMint = await getMint(connection, mint);
    assert.equal(initialMint.decimals, 9);
    assert.ok(initialMint.mintAuthority?.equals(project));
    assert.ok(initialMint.freezeAuthority?.equals(project));
    await rejects(complete(creator, 0), [creator], "FundingIncomplete", 6009);
    await send(deposit(first, 6), [first]);
    assert.equal(
      String(
        (await fetchAccount("Contribution", contribution(first))).equity_earned,
      ),
      "9",
    );
    await rejects(claim(first), [first], "FundingIncomplete", 6009);
    await send(deposit(second, 4), [second]);
    assert.equal(
      String(
        (await fetchAccount("Contribution", contribution(second)))
          .equity_earned,
      ),
      "4",
    );
    await rejects(deposit(second, 1), [second], "FundingClosed", 6004);
    await send(claim(first), [first]);
    assert.equal(
      (
        await getAccount(
          connection,
          getAssociatedTokenAddressSync(mint, first.publicKey),
        )
      ).amount,
      9n,
    );
    await rejects(claim(first), [first], "NothingToClaim", 6012);
    await rejects(complete(creator, 1), [creator], "OutOfOrder", 6010);
    await rejects(complete(verifier, 0), [verifier], "Unauthorized", 6008);
    await send(
      instruction(
        "set_verifiers",
        [key(creator.publicKey, true), key(project, false, true)],
        { verifiers: [verifier.publicKey] },
      ),
      [creator],
    );
    for (const [index, payout] of [3, 3, 4].entries()) {
      const before = await connection.getBalance(creator.publicKey),
        escrow = await connection.getBalance(project);
      await send(complete(verifier, index), [verifier]);
      assert.equal(
        await connection.getBalance(creator.publicKey),
        before + payout,
      );
      assert.equal(await connection.getBalance(project), escrow - payout);
    }
    assert.equal(await connection.getBalance(project), rent);
    await rejects(complete(verifier, 2), [verifier], "InvalidMilestones", 6002);
    await send(claim(second), [second]);
    assert.equal((await getMint(connection, mint)).supply, 13n);
    assert.equal(
      String((await fetchAccount("Project", project)).total_released),
      "10",
    );

    const refundBuilt = buildInitialize(
        creator.publicKey,
        "refund-" + randomBytes(6).toString("hex"),
        10n,
        1,
        Math.floor(Date.now() / 1000) + 86400,
      ),
      refundProject = refundBuilt.project,
      refundContribution = PublicKey.findProgramAddressSync(
        [
          Buffer.from("contribution"),
          refundProject.toBuffer(),
          first.publicKey.toBuffer(),
        ],
        PROGRAM_ID,
      )[0];
    await send(refundBuilt.instruction, [creator]);
    await send(
      instruction(
        "contribute",
        [
          key(first.publicKey, true, true),
          key(refundProject, false, true),
          key(refundContribution, false, true),
          key(SystemProgram.programId),
        ],
        { amount: new BN(4) },
      ),
      [first],
    );
    await send(
      instruction("cancel_project", [
        key(creator.publicKey, true),
        key(refundProject, false, true),
      ]),
      [creator],
    );
    const beforeRefund = await connection.getBalance(first.publicKey);
    await send(
      instruction("refund_contribution", [
        key(first.publicKey, true, true),
        key(refundProject, false, true),
        key(refundContribution, false, true),
      ]),
      [first],
    );
    assert.equal(await connection.getBalance(first.publicKey), beforeRefund + 4);
    assert.equal(
      String((await fetchAccount("Project", refundProject)).total_funded),
      "0",
    );
    assert.equal(
      String((await fetchAccount("Contribution", refundContribution)).amount),
      "0",
    );
    await rejects(
      instruction("refund_contribution", [
        key(first.publicKey, true, true),
        key(refundProject, false, true),
        key(refundContribution, false, true),
      ]),
      [first],
      "RefundUnavailable",
      6020,
    );
    console.log("Local integration project:", project.toBase58());
  },
);
