import {
  Connection,
  PublicKey,
  SystemProgram,
  SYSVAR_RENT_PUBKEY,
  Transaction,
  TransactionInstruction,
} from "@solana/web3.js";
import { Buffer } from "buffer";
import idlJson from "./idl.json";
import type { Intent, Project } from "./domain";
export const NETWORK = process.env.NEXT_PUBLIC_SOLANA_NETWORK || "devnet";
export const RPC_URL =
  process.env.NEXT_PUBLIC_RPC_URL || "https://api.devnet.solana.com";
export const PROGRAM_ID = new PublicKey(
  process.env.NEXT_PUBLIC_PROGRAM_ID || idlJson.address,
);
const TOKEN_PROGRAM_ID = new PublicKey(
  "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA",
);
const ASSOCIATED_TOKEN_PROGRAM_ID = new PublicKey(
  "ATokenGPvbdGVxr1b2hvZbsiqW5xWH25efTNsLJA8knL",
);
function getAssociatedTokenAddressSync(
  mint: PublicKey,
  wallet: PublicKey,
): PublicKey {
  return PublicKey.findProgramAddressSync(
    [wallet.toBuffer(), TOKEN_PROGRAM_ID.toBuffer(), mint.toBuffer()],
    ASSOCIATED_TOKEN_PROGRAM_ID,
  )[0];
}
function discriminator(name: string): Buffer {
  const instruction = idlJson.instructions.find((i) => i.name === name);
  if (!instruction) throw new Error("Unknown IDL instruction.");
  return Buffer.from(instruction.discriminator);
}
export function deriveProject(creator: PublicKey, name: string): PublicKey {
  const bytes = Buffer.from(name);
  if (!name.trim() || bytes.length > 32)
    throw new Error("Project names must fit within 32 UTF-8 bytes.");
  return PublicKey.findProgramAddressSync(
    [Buffer.from("project"), creator.toBuffer(), bytes],
    PROGRAM_ID,
  )[0];
}
export function deriveEquityMint(project: PublicKey): PublicKey {
  return PublicKey.findProgramAddressSync(
    [Buffer.from("equity_mint"), project.toBuffer()],
    PROGRAM_ID,
  )[0];
}
export function buildInitialize(
  creator: PublicKey,
  name: string,
  goal: bigint,
  count: number,
  fundingDeadline: number,
) {
  if (
    goal > 9_223_372_036_854_775_807n ||
    goal < BigInt(count) ||
    count < 1 ||
    count > 10
  )
    throw new Error("Invalid funding goal or milestone count.");
  const now = Math.floor(Date.now() / 1000);
  if (
    !Number.isSafeInteger(fundingDeadline) ||
    fundingDeadline <= now ||
    fundingDeadline > now + 365 * 86400
  )
    throw new Error("Choose a funding deadline within the next year.");
  const project = deriveProject(creator, name),
    mint = deriveEquityMint(project);
  const nameBytes = Buffer.from(name),
    length = Buffer.alloc(4),
    funding = Buffer.alloc(8),
    deadline = Buffer.alloc(8);
  length.writeUInt32LE(nameBytes.length);
  funding.writeBigUInt64LE(goal);
  deadline.writeBigInt64LE(BigInt(fundingDeadline));
  return {
    project,
    mint,
    instruction: new TransactionInstruction({
      programId: PROGRAM_ID,
      keys: [
        { pubkey: creator, isSigner: true, isWritable: true },
        { pubkey: project, isSigner: false, isWritable: true },
        { pubkey: mint, isSigner: false, isWritable: true },
        { pubkey: TOKEN_PROGRAM_ID, isSigner: false, isWritable: false },
        { pubkey: SystemProgram.programId, isSigner: false, isWritable: false },
        { pubkey: SYSVAR_RENT_PUBKEY, isSigner: false, isWritable: false },
      ],
      data: Buffer.concat([
        discriminator("initialize_project"),
        length,
        nameBytes,
        funding,
        Buffer.from([count]),
        deadline,
      ]),
    }),
  };
}
export type Operation =
  | "contribute"
  | "complete_milestone"
  | "claim_equity"
  | "set_verifiers"
  | "cancel_project"
  | "expire_project"
  | "refund_contribution";
export function instructionFromIntent(
  intent: Intent,
  operation: Operation,
  wallet: PublicKey,
  p: Project,
  amount?: bigint,
  index?: number,
): TransactionInstruction {
  if (new Date(intent.expires_at).getTime() <= Date.now())
    throw new Error("Transaction request expired. Retry.");
  const source = intent.instruction;
  if (source.program_id !== PROGRAM_ID.toBase58())
    throw new Error("Unexpected program in transaction.");
  const project = new PublicKey(p.onchain_address),
    mint = deriveEquityMint(project),
    contribution = PublicKey.findProgramAddressSync(
      [Buffer.from("contribution"), project.toBuffer(), wallet.toBuffer()],
      PROGRAM_ID,
    )[0];
  const expected =
    operation === "contribute"
      ? [wallet, project, contribution, SystemProgram.programId]
      : operation === "complete_milestone"
        ? [wallet, project, new PublicKey(p.creator_wallet)]
        : operation === "set_verifiers" ||
            operation === "cancel_project" ||
            operation === "expire_project"
          ? [wallet, project]
          : operation === "refund_contribution"
            ? [wallet, project, contribution]
          : [
              wallet,
              project,
              contribution,
              mint,
              getAssociatedTokenAddressSync(mint, wallet),
              TOKEN_PROGRAM_ID,
              ASSOCIATED_TOKEN_PROGRAM_ID,
              SystemProgram.programId,
            ];
  const keys = source.accounts.map((a) => ({
    pubkey: new PublicKey(a.pubkey),
    isSigner: a.is_signer,
    isWritable: a.is_writable,
  }));
  if (
    keys.length !== expected.length ||
    keys.some(
      (a, i) => !a.pubkey.equals(expected[i]) || a.isSigner !== (i === 0),
    )
  )
    throw new Error("Unexpected transaction accounts.");
  const data = Buffer.from(source.data_base64, "base64");
  if (!data.subarray(0, 8).equals(discriminator(operation)))
    throw new Error("Unexpected transaction operation.");
  if (
    operation === "contribute" &&
    (data.length !== 16 || data.readBigUInt64LE(8) !== amount)
  )
    throw new Error("Contribution amount mismatch.");
  if (
    operation === "complete_milestone" &&
    (data.length !== 9 || data[8] !== index)
  )
    throw new Error("Milestone index mismatch.");
  if (operation === "claim_equity" && data.length !== 8)
    throw new Error("Unexpected claim arguments.");
  if (
    operation === "set_verifiers" &&
    (data.length < 12 ||
      data.readUInt32LE(8) > 5 ||
      data.length !== 12 + 32 * data.readUInt32LE(8))
  )
    throw new Error("Invalid verifier arguments.");
  if (
    ["cancel_project", "expire_project", "refund_contribution"].includes(
      operation,
    ) &&
    data.length !== 8
  )
    throw new Error("Unexpected action arguments.");
  return new TransactionInstruction({ programId: PROGRAM_ID, keys, data });
}
export async function sendAndConfirm(
  connection: Connection,
  wallet: PublicKey,
  sign: <T extends Transaction>(tx: T) => Promise<T>,
  ix: TransactionInstruction,
  onSubmitted: (signature: string) => void,
): Promise<string> {
  if (!["devnet", "localnet"].includes(NETWORK))
    throw new Error("Only devnet and localnet are supported.");
  const genesis = await connection.getGenesisHash();
  if (
    genesis === "5eykt4UsFv8P8NJdTREpY1vzqKqZKvdp" ||
    (NETWORK === "devnet" && genesis !== "EtWTRABZaYq6iMfeYKouRu166VU2xqa1")
  )
    throw new Error("The RPC endpoint is on the wrong Solana network.");
  if (!(await connection.getAccountInfo(PROGRAM_ID))?.executable)
    throw new Error(
      "The program is not deployed at this address on the selected network.",
    );
  const blockhash = await connection.getLatestBlockhash("confirmed"),
    transaction = new Transaction({ feePayer: wallet, ...blockhash }).add(ix);
  const simulation = await connection.simulateTransaction(transaction);
  if (simulation.value.err)
    throw new Error(
      simulation.value.logs?.find((l) => l.includes("Error Message:")) ||
        "Transaction simulation failed: " +
          JSON.stringify(simulation.value.err),
    );
  const signed = await sign(transaction),
    signature = await connection.sendRawTransaction(signed.serialize(), {
      skipPreflight: false,
      maxRetries: 3,
    });
  onSubmitted(signature);
  const result = await connection.confirmTransaction(
    { ...blockhash, signature },
    "confirmed",
  );
  if (result.value.err)
    throw new Error(
      "Transaction failed on chain. Review its signature before retrying.",
    );
  return signature;
}
export function explorerUrl(
  value: string,
  type: "address" | "tx" = "address",
): string {
  return `https://explorer.solana.com/${type}/${value}?cluster=${NETWORK === "localnet" ? "custom&customUrl=" + encodeURIComponent(RPC_URL) : "devnet"}`;
}
