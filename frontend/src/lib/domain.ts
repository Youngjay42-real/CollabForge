export const DEMO = process.env.NEXT_PUBLIC_DEMO_MODE === "true";
export const LAMPORTS = 1_000_000_000n;
export interface Milestone {
  title: string;
  description: string;
  index?: number;
  completed?: boolean;
  verifier_wallet?: string | null;
}
export interface Project {
  id: string;
  onchain_address: string;
  creator_wallet: string;
  name: string;
  description: string;
  funding_goal: string;
  total_funded: string;
  total_released?: string;
  milestone_count: number;
  milestones_completed: number;
  funding_deadline: string;
  cancelled: boolean;
  status: string;
  equity_mint: string;
  created_at: string;
  milestones: Milestone[];
  verifiers?: string[];
  contributor_count?: number;
  last_synced_slot?: number;
  members?: ProjectMember[];
}
export interface ProjectMember {
  id: string;
  wallet_address: string;
  role: "creator" | "maintainer" | "contributor";
  joined_at: string;
}
export interface Invitation {
  id: string;
  project_id: string;
  project_name: string;
  inviter_wallet: string;
  role: "maintainer" | "contributor";
  status: string;
  created_at: string;
}
export interface Contribution {
  id: string;
  project_id: string;
  project_name?: string;
  contributor_wallet: string;
  amount: string;
  multiplier: number;
  equity_earned: string;
  claimed: boolean;
  refunded: boolean;
  refund_signature?: string | null;
  tx_signature: string;
}
export interface User {
  id: string;
  wallet_address: string | null;
  email?: string | null;
  username?: string | null;
  bio?: string | null;
  avatar_url?: string | null;
  reputation_score: number;
}
export interface ProjectDraft {
  id: string;
  name: string;
  description: string;
  funding_goal_sol: string;
  funding_deadline: string;
  milestones: Milestone[];
  created_at: string;
  updated_at: string;
  user_id?: string;
}
export interface Dashboard {
  user: User;
  projects: Project[];
  drafts?: ProjectDraft[];
  contributions: Contribution[];
  invitations: Invitation[];
  totals: { contributed: string; equity_earned: string };
}
export interface ProjectList {
  items: Project[];
  total: number;
  page: number;
  page_size: number;
}
export interface InstructionData {
  program_id: string;
  accounts: { pubkey: string; is_signer: boolean; is_writable: boolean }[];
  data_base64: string;
}
export interface Intent {
  intent_id: string;
  expires_at: string;
  instruction: InstructionData;
  estimated_equity?: string;
  estimated_multiplier_percent?: number;
  estimated_refund?: string;
}
export function parseSol(input: string): bigint {
  const value = input.trim();
  if (!/^\d+(?:\.\d{1,9})?$/.test(value))
    throw new Error(
      "Enter a positive SOL amount with up to nine decimal places.",
    );
  const [whole, fraction = ""] = value.split(".");
  const n = BigInt(whole) * LAMPORTS + BigInt(fraction.padEnd(9, "0"));
  if (n <= 0n || n > 18_446_744_073_709_551_615n)
    throw new Error("Amount is outside the supported range.");
  return n;
}
export function formatSol(input: string | bigint, precision = 4): string {
  const n = BigInt(input),
    whole = n / LAMPORTS,
    fraction = (n % LAMPORTS)
      .toString()
      .padStart(9, "0")
      .slice(0, precision)
      .replace(/0+$/, "");
  if (n > 0n && whole === 0n && !fraction)
    return "<0." + "0".repeat(precision - 1) + "1";
  return whole.toLocaleString("en-US") + (fraction ? "." + fraction : "");
}
export function fundingPercent(
  p: Pick<Project, "total_funded" | "funding_goal">,
): number {
  const g = BigInt(p.funding_goal);
  if (!g) return 0;
  const n = (BigInt(p.total_funded) * 100n) / g;
  return Number(n > 100n ? 100n : n);
}
export function multiplier(
  p: Pick<Project, "total_funded" | "funding_goal">,
): number {
  return BigInt(p.total_funded) * 2n < BigInt(p.funding_goal) ? 150 : 100;
}
export function equityFor(n: bigint, percent = 150): bigint {
  return (n * BigInt(percent)) / 100n;
}
export function shortAddress(s: string): string {
  return s.length > 12 ? s.slice(0, 4) + "…" + s.slice(-4) : s;
}
export function phase(p: Project): string {
  return p.cancelled
    ? "cancelled"
    : p.milestones_completed >= p.milestone_count
    ? "complete"
    : BigInt(p.total_funded) >= BigInt(p.funding_goal)
      ? "building"
      : "open";
}
export function errorMessage(e: unknown): string {
  const code =
    e && typeof e === "object" && "code" in e && typeof (e as { code: unknown }).code === "string"
      ? (e as { code: string }).code
      : e instanceof Error && /^[A-Z][A-Z0-9_]+$/.test(e.message)
        ? e.message
        : null;
  if (code === "SDK_WALLET_PROVISIONING_DISABLED") {
    return "Pollar wallet creation is set to Never. In the Pollar dashboard open Wallets → Settings and set Wallet creation to On demand (or At login), then try again.";
  }
  if (code === "SDK_WALLET_REQUIRED") {
    return "Create a Pollar Solana wallet before continuing.";
  }
  return e instanceof Error ? e.message : "Something went wrong. Please retry.";
}
const samples = [
  [
    "Pixel Atlas",
    "An open library of design resources, made by creatives for creatives. Useful tools, thoughtful templates, and a fresh perspective.",
    "80",
    "28.4",
    0,
  ],
  [
    "Open Climate Lab",
    "Small experiments. A cooler planet. Help local communities turn environmental data into meaningful, measurable action.",
    "120",
    "89.2",
    0,
  ],
  [
    "Sound Collective",
    "A better stage for independent artists. Build a community space to collaborate, release music, and connect with listeners.",
    "65",
    "22.8",
    0,
  ],
  [
    "MakerOS",
    "Less busywork. More making. A lightweight workspace that keeps small teams, big ideas, and shared decisions moving.",
    "50",
    "50",
    2,
  ],
  [
    "Community Ledger",
    "Transparent funding for neighborhood projects. Document every milestone and celebrate the progress you make together.",
    "35",
    "35",
    3,
  ],
  [
    "Local Loop",
    "Make good things happen close to home. Connect local makers, shared resources, and people ready to build something real.",
    "90",
    "37.5",
    0,
  ],
] as const;
export const DEMO_PROJECTS: Project[] = samples.map(
  ([name, description, goal, funded, completed], i) => ({
    id: "demo-" + (i + 1),
    onchain_address: "demo",
    creator_wallet: "9xQeWvG816bUx9EPfEZJfDh3v7Q3Jx3wEwUfnWCWo9C",
    name,
    description,
    funding_goal: parseSol(goal).toString(),
    total_funded: parseSol(funded).toString(),
    milestone_count: 3,
    milestones_completed: completed,
    funding_deadline: "2027-01-31T23:59:59Z",
    cancelled: false,
    status: completed === 3 ? "completed" : "funding",
    equity_mint: "demo",
    created_at: `2026-11-${20 - i}T09:00:00Z`,
    contributor_count: [12, 28, 9, 18, 14, 11][i],
    members: [],
    milestones: [
      {
        title: "Lay the foundation",
        description: "Validate the idea and publish a shared project plan.",
      },
      {
        title: "Build the first release",
        description: "Create a working version and test it with collaborators.",
      },
      {
        title: "Launch together",
        description: "Ship the public release and document what we learned.",
      },
    ].map((m, j) => ({ ...m, completed: j < completed })),
  }),
);
