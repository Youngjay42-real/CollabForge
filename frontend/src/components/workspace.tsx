"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type ReactNode,
} from "react";
import { useConnection, useWallet } from "@solana/wallet-adapter-react";
import { PublicKey, type Transaction } from "@solana/web3.js";
import {
  Plus,
  Search,
  Layers,
  Leaf,
  Music2,
  Code2,
  HeartHandshake,
  Orbit,
  Check,
  Flag,
  Users,
  Zap,
  ExternalLink,
  ShieldCheck,
  X,
  Hexagon,
} from "lucide-react";
import bs58 from "bs58";
import { ThemeToggle, InteractiveHero, useScrollReveal } from "./experience";
import { api } from "@/lib/api";
import {
  buildInitialize,
  explorerUrl,
  instructionFromIntent,
  NETWORK,
  sendAndConfirm,
  type Operation,
} from "@/lib/chain";
import {
  DEMO,
  DEMO_PROJECTS,
  equityFor,
  errorMessage,
  formatSol,
  fundingPercent,
  multiplier,
  parseSol,
  phase,
  shortAddress,
  type Intent,
  type Project,
  type ProjectList,
  type User,
  type Dashboard,
  type Contribution,
  type Milestone,
  type ProjectDraft,
} from "@/lib/domain";
import { usePollarAccount } from "@/lib/pollar-account";
import { useAccount } from "@/lib/account";

type Notice = { kind: "success" | "error"; text: string; signature?: string };
type Auth = () => Promise<string>;
type Notify = (notice: Notice | null) => void;
type Recovery = {
  signature: string;
  intent_id?: string;
  payload?: Record<string, unknown>;
};
function useRecovery(key: string) {
  const [pending, setPending] = useState<Recovery | null>(null);
  useEffect(() => {
    try {
      setPending(JSON.parse(sessionStorage.getItem(key) || "null"));
    } catch {
      setPending(null);
    }
  }, [key]);
  const save = (value: Recovery | null) => {
    setPending(value);
    try {
      if (value) sessionStorage.setItem(key, JSON.stringify(value));
      else sessionStorage.removeItem(key);
    } catch {
      /* Recovery remains available in memory. */
    }
  };
  return [pending, save] as const;
}
const icons = [Layers, Leaf, Music2, Code2, HeartHandshake, Orbit];
function Mark({
  index = 0,
  large = false,
}: {
  index?: number;
  large?: boolean;
}) {
  const Icon = icons[index % icons.length];
  return (
    <span className={`project-mark tone-${index % 6} ${large ? "large" : ""}`}>
      <Icon size={large ? 36 : 26} />
    </span>
  );
}
function Empty({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="empty">
      <Layers size={30} />
      <h3>{title}</h3>
      <p>{children}</p>
    </div>
  );
}
function Loading() {
  return (
    <div
      className="project-grid"
      aria-label="Loading projects"
      aria-busy="true"
    >
      {[1, 2, 3].map((n) => (
        <div className="skeleton" key={n} />
      ))}
    </div>
  );
}
function Progress({ project }: { project: Project }) {
  const percent = fundingPercent(project);
  return (
    <div
      className="progress"
      role="progressbar"
      aria-label={`${project.name} funding`}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={percent}
    >
      <span style={{ width: percent + "%" }} />
    </div>
  );
}
function Status({ project }: { project: Project }) {
  const state = phase(project);
  return (
    <span className={`status ${state}`}>
      {state === "open"
        ? "Open to back"
        : state === "building"
          ? "In progress"
          : state === "cancelled"
            ? "Refunds open"
            : "Completed"}
    </span>
  );
}
function ProjectCard({ project, index }: { project: Project; index: number }) {
  return (
    <Link href={`/projects/${project.id}`} className="project-card">
      <div className="card-top">
        <Mark index={index} />
        <Status project={project} />
      </div>
      <h3>{project.name}</h3>
      <p className="card-description">{project.description}</p>
      <div className="creator">
        <span className={`avatar tone-${index % 6}`}>
          {project.name.slice(0, 1)}
        </span>
        <span>by {shortAddress(project.creator_wallet)}</span>
        {DEMO && <span className="sample-label">Sample</span>}
      </div>
      <div className="card-funding">
        <strong>
          {formatSol(project.total_funded)} <small>SOL raised</small>
        </strong>
        <span>{fundingPercent(project)}%</span>
      </div>
      <Progress project={project} />
      <div className="card-foot">
        <span>of {formatSol(project.funding_goal)} SOL</span>
        <span>
          <Flag size={14} />
          {project.milestones_completed}/{project.milestone_count} milestones
        </span>
      </div>
    </Link>
  );
}
function RecoveryPanel({
  pending,
  busy,
  onRetry,
  onClear,
}: {
  pending: Recovery;
  busy: boolean;
  onRetry: () => void;
  onClear: () => void;
}) {
  return (
    <div className="recovery" role="status">
      <strong>Transaction submitted</strong>
      <p>
        Retry recording this signature without sending another payment. If it
        failed on chain, inspect the transaction before clearing it.
      </p>
      <a
        href={explorerUrl(pending.signature, "tx")}
        target="_blank"
        rel="noreferrer"
      >
        View transaction <ExternalLink size={14} />
      </a>
      <div className="button-row">
        <button
          type="button"
          className="button secondary"
          disabled={busy}
          onClick={onRetry}
        >
          Retry confirmation
        </button>
        <button
          type="button"
          className="text-button"
          disabled={busy}
          onClick={onClear}
        >
          Clear after checking
        </button>
      </div>
    </div>
  );
}

function AccountDialog({ close }: { close: () => void }) {
  const account = useAccount();
  const [mode, setMode] = useState<"register" | "login">("register");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [username, setUsername] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      if (mode === "register") await account.register(email, password, username);
      else await account.login(email, password);
      close();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="account-modal-backdrop" role="presentation" onMouseDown={close}>
      <div className="panel account-modal" role="dialog" aria-modal="true" aria-labelledby="account-title" onMouseDown={(e) => e.stopPropagation()}>
        <button className="icon-button account-modal-close" aria-label="Close account form" onClick={close}><X size={20} /></button>
        <span className="eyebrow">YOUR COLLABFORGE ACCOUNT</span>
        <h2 id="account-title">{mode === "register" ? "Create your account." : "Welcome back."}</h2>
        <p>Create an account for the dashboard and projects. Funding uses Pollar — no Phantom connect required.</p>
        <form onSubmit={submit}>
          {mode === "register" && <label>Username<input required maxLength={80} value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" /></label>}
          <label>Email<input required type="email" maxLength={320} value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" /></label>
          <label>Password<input required type="password" minLength={8} maxLength={128} value={password} onChange={(e) => setPassword(e.target.value)} autoComplete={mode === "register" ? "new-password" : "current-password"} /></label>
          {error && <p className="field-error" role="alert">{error}</p>}
          <button className="button primary" disabled={busy}>{busy ? "Please wait…" : mode === "register" ? "Create account" : "Sign in"}</button>
        </form>
        <button className="text-link account-mode" type="button" onClick={() => { setMode(mode === "register" ? "login" : "register"); setError(""); }}>
          {mode === "register" ? "Already have an account? Sign in" : "Need an account? Create one"}
        </button>
      </div>
    </div>
  );
}

function AccountWalletStep({ onCreateAccount }: { onCreateAccount: () => void }) {
  return (
    <div className="panel account-gate" role="status">
      <span className="eyebrow">ONE STEP BEFORE YOU BUILD</span>
      <h2>Create your CollabForge account.</h2>
      <p>
        Sign up with email and password. Phantom and other browser wallets are optional —
        Pollar handles Solana payments for this demo.
      </p>
      <button type="button" className="button primary" onClick={onCreateAccount}>Create account</button>
    </div>
  );
}

function PaymentAccess() {
  const pollar = usePollarAccount();
  return (
    <div className="panel account-gate payment-gate" role="status">
      <span className="eyebrow">POLLAR PAYMENTS</span>
      <h2>Link Pollar to fund this project.</h2>
      <p>
        Pollar is the Solana payment layer for this hackathon demo. Browser wallets like
        Phantom are not required to back a project.
      </p>
      {!pollar.configured ? (
        <p className="field-error">Payments are temporarily unavailable because the Pollar key is not configured.</p>
      ) : (
        <button className="button primary" type="button" disabled={pollar.configStatus === "loading"} onClick={pollar.openLogin}>
          {pollar.configStatus === "loading" ? "Opening Pollar…" : "Link Pollar payments"}
        </button>
      )}
    </div>
  );
}

function PollarHeaderControl() {
  const pollar = usePollarAccount();
  if (!pollar.configured) return null;
  if (!pollar.ready) {
    return (
      <button
        type="button"
        className="header-create-account"
        disabled={pollar.configStatus === "loading"}
        onClick={pollar.openLogin}
      >
        {pollar.configStatus === "loading" ? "Opening Pollar…" : "Link Pollar"}
      </button>
    );
  }
  return (
    <button type="button" className="header-create-account" onClick={pollar.openWalletBalance}>
      Pollar {pollar.solanaWallet ? shortAddress(pollar.solanaWallet) : "payments"}
    </button>
  );
}

function ProjectAccessPage({ onCreateAccount }: { onCreateAccount: () => void }) {
  return (
    <section className="page-shell narrow">
      <Link className="back-link" href="/">
        Back to Explore
      </Link>
      <div className="page-intro">
        <span className="eyebrow">LET’S MAKE IT HAPPEN</span>
        <h1>Bring your idea to life.</h1>
        <p>Create your CollabForge account to start. Payments use Pollar — no Phantom connect required.</p>
      </div>
      <AccountWalletStep onCreateAccount={onCreateAccount} />
    </section>
  );
}

export default function Workspace() {
  const path = usePathname(),
    wallet = useWallet(),
    account = useAccount(),
    address = wallet.publicKey?.toBase58() || "";
  useScrollReveal(path);
  const currentWallet = useRef(address);
  currentWallet.current = address;
  const [notice, setNotice] = useState<Notice | null>(null);
  const [accountOpen, setAccountOpen] = useState(false);
  const authenticate: Auth = useCallback(async () => {
    if (DEMO)
      throw new Error(
        "Demo mode is read-only. Disable it to connect the live platform.",
      );
    if (!account.token || !account.user)
      throw new Error("Sign in to your CollabForge account before continuing.");
    // Hackathon demo: email session is enough. Optionally link a browser wallet if one is already connected.
    if (!wallet.publicKey || !wallet.signMessage) return account.token;
    const who = wallet.publicKey.toBase58();
    if (account.user.wallet_address === who) return account.token;
    const challenge = await api<{ challenge_id: string; message: string }>(
      "/auth/challenge",
      { method: "POST", body: JSON.stringify({ wallet_address: who }) },
    );
    if (
      !challenge.message.startsWith(
        window.location.host +
          " wants you to authenticate with your Solana wallet:\n" +
          who +
          "\n",
      )
    )
      throw new Error(
        "The login domain does not match this website. Check AUTH_DOMAIN on the API.",
      );
    const signature = await wallet.signMessage(
      new TextEncoder().encode(challenge.message),
    );
    if (currentWallet.current !== who)
      throw new Error("Wallet changed. Sign in again.");
    const result = await api<{
      access_token: string;
      expires_in: number;
      user: User;
    }>(
      "/auth/verify",
      {
        method: "POST",
        body: JSON.stringify({
          challenge_id: challenge.challenge_id,
          signature: bs58.encode(signature),
        }),
      },
      account.token,
    );
    if (currentWallet.current !== who)
      throw new Error("Wallet changed. Sign in again.");
    account.applySession(result);
    return result.access_token;
  }, [account, wallet.publicKey, wallet.signMessage]);
  async function signOut() {
    let disconnectError: unknown;
    try {
      await wallet.disconnect();
    } catch (e) {
      disconnectError = e;
    }
    account.logout();
    if (disconnectError)
      setNotice({ kind: "error", text: errorMessage(disconnectError) });
  }
  const detailId = path.startsWith("/projects/") ? path.split("/")[2] : "";
  const page =
    path === "/"
      ? "explore"
      : path === "/create"
        ? "create"
        : path === "/dashboard"
          ? "dashboard"
          : path === "/profile"
            ? "profile"
            : path === "/admin"
              ? "admin"
              : detailId
                ? "detail"
                : "missing";
  return (
    <>
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      {DEMO && (
        <div className="demo-banner">
          DEMO PREVIEW · Sample projects · Transactions are disabled
        </div>
      )}
      <header className="site-header">
        <Link href="/" className="brand">
          <span className="brand-mark">
            <Hexagon size={24} />
          </span>
          Collab<span>Forge</span>
        </Link>
        <nav aria-label="Main navigation">
          {[
            ["/", "Explore"],
            ["/dashboard", "Dashboard"],
            ["/profile", "Profile"],
          ].map(([href, label]) => (
            <Link
              href={href}
              key={href}
              aria-current={path === href ? "page" : undefined}
              className={
                path === href || (href === "/" && page === "detail")
                  ? "active"
                  : ""
              }
            >
              {label}
            </Link>
          ))}
        </nav>
        <div className="header-actions">
          <span className="network">
            <i />
            {NETWORK}
          </span>
          <ThemeToggle />
          {!DEMO &&
            (account.user ? (
              <>
                <PollarHeaderControl />
                <button
                  type="button"
                  className="header-create-account"
                  onClick={() => void signOut()}
                >
                  Sign out
                </button>
              </>
            ) : (
              <button
                type="button"
                className="header-create-account"
                disabled={account.loading}
                onClick={() => setAccountOpen(true)}
              >
                {account.loading ? "Loading account…" : "Create account"}
              </button>
            ))}
        </div>
      </header>
      {accountOpen && <AccountDialog close={() => setAccountOpen(false)} />}
      <main id="main">
        {notice && (
          <div
            className={`notice ${notice.kind}`}
            role={notice.kind === "error" ? "alert" : "status"}
          >
            <div>
              {notice.text}
              {notice.signature && (
                <a
                  href={explorerUrl(notice.signature, "tx")}
                  target="_blank"
                  rel="noreferrer"
                >
                  View transaction <ExternalLink size={14} />
                </a>
              )}
            </div>
            <button
              aria-label="Dismiss notice"
              className="icon-button"
              onClick={() => setNotice(null)}
            >
              <X size={20} />
            </button>
          </div>
        )}
        {page === "explore" && <Explore />}
        {page === "create" && (
          <CreateProject auth={authenticate} notify={setNotice} onCreateAccount={() => setAccountOpen(true)} />
        )}
        {page === "detail" && (
          <ProjectDetail
            key={detailId + address}
            id={detailId}
            auth={authenticate}
            notify={setNotice}
            onCreateAccount={() => setAccountOpen(true)}
          />
        )}
        {page === "dashboard" && (
          <DashboardPage key={address} auth={authenticate} notify={setNotice} onCreateAccount={() => setAccountOpen(true)} />
        )}
        {page === "profile" && (
          <Profile
            user={account.user}
            setUser={account.setUser}
            notify={setNotice}
            onCreateAccount={() => setAccountOpen(true)}
          />
        )}
        {page === "admin" && <AdminPage notify={setNotice} />}
        {page === "missing" && (
          <section className="page-shell">
            <Empty title="This page is still an idea.">
              <Link href="/">Return to Explore</Link>
            </Empty>
          </section>
        )}
      </main>
      <footer className="site-footer">
        <div>
          <strong>CollabForge</strong>
          <span>Independent minds. Shared ambition.</span>
        </div>
        <span>
          Built on Solana <span className="solana-symbol">≋</span> {NETWORK}
        </span>
      </footer>
    </>
  );
}

function Explore() {
  const [projects, setProjects] = useState<Project[]>(
      DEMO ? DEMO_PROJECTS : [],
    ),
    [loading, setLoading] = useState(!DEMO),
    [error, setError] = useState(""),
    [total, setTotal] = useState(DEMO ? 6 : 0),
    [page, setPage] = useState(1);
  const [search, setSearch] = useState(""),
    [filter, setFilter] = useState("all"),
    [sort, setSort] = useState("newest");
  const load = useCallback(async (p = 1) => {
    if (DEMO) return;
    setLoading(true);
    setError("");
    try {
      const result = await api<ProjectList>(`/projects?page=${p}&page_size=50`);
      setProjects((old) =>
        p === 1 ? result.items : [...old, ...result.items],
      );
      setTotal(result.total);
      setPage(p);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setLoading(false);
    }
  }, []);
  useEffect(() => {
    void load();
  }, [load]);
  const filtered = projects
    .filter(
      (p) =>
        (filter === "all" || phase(p) === filter) &&
        `${p.name} ${p.description}`
          .toLowerCase()
          .includes(search.toLowerCase()),
    )
    .sort((a, b) =>
      sort === "funded"
        ? Number(BigInt(b.total_funded) > BigInt(a.total_funded)) -
          Number(BigInt(b.total_funded) < BigInt(a.total_funded))
        : b.created_at.localeCompare(a.created_at),
    );
  const funded = projects.reduce((sum, p) => sum + BigInt(p.total_funded), 0n);
  return (
    <>
      <section className="hero">
        <div className="hero-content">
          <span className="eyebrow">A HOME FOR PEOPLE WHO BUILD</span>
          <h1>
            Great ideas.
            <br />
            Even better <em>together.</em>
          </h1>
          <p>
            Find your next collaboration. Back ideas you believe in, build
            toward shared milestones, and earn a part in what comes next.
          </p>
          <div className="hero-actions">
            <Link className="button primary" href="/create">
              <Plus size={18} />
              Start a project
            </Link>
            <a className="text-link" href="#projects">
              Find your people
            </a>
          </div>
          <div className="hero-proof">
            <div className="avatar-stack">
              <span>JD</span>
              <span>AK</span>
              <span>ML</span>
              <span>+</span>
            </div>
            <span>Shared effort. Shared possibility.</span>
          </div>
        </div>
        <InteractiveHero>
          <div className="orbit one" />
          <div className="orbit two" />
          <span className="art-star">✳</span>
          <div className="idea-card">
            <div className="idea-top">
              <span>
                <Zap size={26} />
              </span>
              <small>AN IDEA IN THE MAKING</small>
            </div>
            <h2>
              From “what if”
              <br />
              to what’s next.
            </h2>
            <div className="idea-progress">
              <span />
            </div>
            <div className="idea-bottom">
              <div className="avatar-stack">
                <span>YOU</span>
                <span>US</span>
                <span>+</span>
              </div>
              <span>Better, together.</span>
            </div>
          </div>
          <div className="floating-pill pill-top">
            <Check size={17} />
            One milestone closer
          </div>
          <div className="floating-pill pill-bottom">
            <span>✦</span>Built on shared ambition
          </div>
        </InteractiveHero>
      </section>
      <section className="stats-strip" aria-label="Project activity">
        <div>
          <Layers />
          <span>
            <strong>{error || loading ? "—" : total}</strong>
            <small>Projects to discover</small>
          </span>
        </div>
        <div>
          <Zap />
          <span>
            <strong>
              {error || loading ? "—" : formatSol(funded)} <b>SOL</b>
            </strong>
            <small>Funding in this view</small>
          </span>
        </div>
        <div>
          <Flag />
          <span>
            <strong>
              {error || loading
                ? "—"
                : projects.reduce((s, p) => s + p.milestones_completed, 0)}
            </strong>
            <small>Milestones reached</small>
          </span>
        </div>
        <div>
          <Users />
          <span>
            <strong>1.5×</strong>
            <small>Early contributor equity</small>
          </span>
        </div>
      </section>
      <section className="project-section" id="projects">
        <div className="section-heading">
          <div>
            <span className="eyebrow">MAKE YOUR NEXT MOVE</span>
            <h2>Find a project. Make an impact.</h2>
            <p>Good things happen when the right people come together.</p>
          </div>
          <Link className="button secondary" href="/create">
            <Plus size={18} />
            Create project
          </Link>
        </div>
        <div className="toolbar">
          <div className="filter-tabs" role="group" aria-label="Project status">
            {[
              ["all", "All projects"],
              ["open", "Open to back"],
              ["building", "In progress"],
              ["complete", "Completed"],
            ].map(([value, label]) => (
              <button
                key={value}
                aria-pressed={filter === value}
                className={filter === value ? "selected" : ""}
                onClick={() => setFilter(value)}
              >
                {label}
              </button>
            ))}
          </div>
          <div className="search-sort">
            <label className="search-field">
              <Search size={18} />
              <input
                aria-label="Search loaded projects"
                placeholder="Find your next project…"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
            </label>
            <select
              aria-label="Sort projects"
              value={sort}
              onChange={(e) => setSort(e.target.value)}
            >
              <option value="newest">Newest first</option>
              <option value="funded">Most funded</option>
            </select>
          </div>
        </div>
        {error ? (
          <div className="error-panel" role="alert">
            <h3>We couldn’t load projects</h3>
            <p>{error}</p>
            <button className="button secondary" onClick={() => void load()}>
              Try again
            </button>
          </div>
        ) : loading && !projects.length ? (
          <Loading />
        ) : filtered.length ? (
          <div className="project-grid">
            {filtered.map((p, i) => (
              <ProjectCard project={p} index={i} key={p.id} />
            ))}
          </div>
        ) : (
          <Empty
            title={
              projects.length
                ? "No matches just yet."
                : "Your idea could be the first."
            }
          >
            {projects.length ? (
              "Try a different search or status."
            ) : (
              <Link href="/create">
                Start a project and invite your first collaborators.
              </Link>
            )}
          </Empty>
        )}
        {projects.length < total && (
          <div className="load-more">
            <button
              className="button secondary"
              disabled={loading}
              onClick={() => void load(page + 1)}
            >
              Load more projects
            </button>
            <p>Search and filters apply to the projects loaded above.</p>
          </div>
        )}
      </section>
      <section className="bottom-callout">
        <div>
          <span className="eyebrow">YOUR IDEA BELONGS HERE</span>
          <h2>The next great thing starts with you.</h2>
          <p>
            Bring an idea. Find your collaborators. Build it into something
            real.
          </p>
        </div>
        <Link className="button primary" href="/create">
          Let’s build something
        </Link>
      </section>
    </>
  );
}

function CreateProject({ auth, notify, onCreateAccount }: { auth: Auth; notify: Notify; onCreateAccount: () => void }) {
  const wallet = useWallet(),
    { connection } = useConnection(),
    account = useAccount(),
    pollar = usePollarAccount(),
    router = useRouter(),
    who = wallet.publicKey?.toBase58() || pollar.solanaWallet || account.user?.id || "pollar";
  const [name, setName] = useState(""),
    [description, setDescription] = useState(""),
    [goal, setGoal] = useState(""),
    [deadline, setDeadline] = useState(() => {
      const date = new Date(Date.now() + 30 * 86400_000);
      return date.toISOString().slice(0, 10);
    }),
    [milestones, setMilestones] = useState<Milestone[]>([
      { title: "", description: "" },
    ]),
    [draftId, setDraftId] = useState<string | null>(null),
    [busy, setBusy] = useState(false),
    [savingDraft, setSavingDraft] = useState(false),
    [step, setStep] = useState("");
  const [pending, savePending] = useRecovery("collabforge:create:" + who);
  useEffect(() => {
    const id = new URLSearchParams(window.location.search).get("draft");
    if (id) setDraftId(id);
  }, []);
  useEffect(() => {
    if (DEMO || !account.token || !draftId) return;
    let cancelled = false;
    void api<{ items: ProjectDraft[] }>("/projects/drafts", {}, account.token)
      .then((result) => {
        if (cancelled) return;
        const draft = result.items.find((item) => item.id === draftId);
        if (!draft) return;
        setName(draft.name || "");
        setDescription(draft.description || "");
        setGoal(draft.funding_goal_sol || "");
        setDeadline(
          draft.funding_deadline ||
            new Date(Date.now() + 30 * 86400_000).toISOString().slice(0, 10),
        );
        setMilestones(
          draft.milestones?.length
            ? draft.milestones.map((m) => ({
                title: m.title || "",
                description: m.description || "",
              }))
            : [{ title: "", description: "" }],
        );
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [DEMO, account.token, draftId]);
  function draftPayload() {
    return {
      name: name.trim(),
      description: description.trim(),
      funding_goal_sol: goal.trim(),
      funding_deadline: deadline,
      milestones: milestones.map((m) => ({
        title: m.title.trim(),
        description: m.description.trim(),
      })),
    };
  }
  async function saveDraft(options?: { quiet?: boolean }) {
    if (!account.token) throw new Error("Sign in to save a draft.");
    setSavingDraft(true);
    if (!options?.quiet) notify(null);
    try {
      const body = JSON.stringify(draftPayload());
      const saved = draftId
        ? await api<ProjectDraft>(
            `/projects/drafts/${draftId}`,
            { method: "PUT", body },
            account.token,
          )
        : await api<ProjectDraft>(
            "/projects/drafts",
            { method: "POST", body },
            account.token,
          );
      setDraftId(saved.id);
      if (!options?.quiet) {
        router.replace("/create?draft=" + saved.id);
        notify({
          kind: "success",
          text: "Draft saved. You can leave and continue this project later from your dashboard.",
        });
      }
      return saved;
    } catch (e) {
      if (!options?.quiet) notify({ kind: "error", text: errorMessage(e) });
      else throw e;
      return null;
    } finally {
      setSavingDraft(false);
    }
  }
  async function clearDraft(token: string) {
    if (!draftId) return;
    try {
      await api(`/projects/drafts/${draftId}`, { method: "DELETE" }, token);
    } catch {
      /* Published project matters more than draft cleanup. */
    }
  }
  async function submit(event?: FormEvent) {
    event?.preventDefault();
    setBusy(true);
    notify(null);
    try {
      if (DEMO) throw new Error("Demo mode is read-only.");
      if (!pollar.ready)
        throw new Error("Link Pollar payments before publishing a project.");
      const amount = parseSol(goal),
        fundingDeadline = Math.floor(
          new Date(deadline + "T23:59:59").getTime() / 1000,
        ),
        clean = milestones.map((m) => ({
          title: m.title.trim(),
          description: m.description.trim(),
        }));
      if (!name.trim() || !description.trim() || clean.some((m) => !m.title))
        throw new Error("Add a name, story, and at least one milestone title.");
      const token = await auth();

      // Hackathon / Pollar path: publish a visible Explore listing without Phantom.
      if (!wallet.publicKey || !wallet.signTransaction) {
        setStep("Publishing with Pollar…");
        let paymentWallet = pollar.solanaWallet;
        if (!paymentWallet && pollar.ready) {
          try {
            paymentWallet = await pollar.createWallet();
          } catch (walletError) {
            // Pollar "Never" mode blocks provisioning; still publish the listing.
            const code =
              walletError &&
              typeof walletError === "object" &&
              "code" in walletError &&
              typeof (walletError as { code: unknown }).code === "string"
                ? (walletError as { code: string }).code
                : walletError instanceof Error
                  ? walletError.message
                  : "";
            if (code !== "SDK_WALLET_PROVISIONING_DISABLED") throw walletError;
          }
        }
        const created = await api<Project>(
          "/projects/listings",
          {
            method: "POST",
            body: JSON.stringify({
              name: name.trim(),
              description: description.trim(),
              funding_goal: amount.toString(),
              funding_deadline: fundingDeadline,
              milestones: clean,
              ...(paymentWallet ? { creator_wallet: paymentWallet } : {}),
            }),
          },
          token,
        );
        await clearDraft(token);
        notify({
          kind: "success",
          text: paymentWallet
            ? "Your project is live on Explore. Backers can fund it with Pollar."
            : "Project is live on Explore. Enable Pollar wallet creation (On demand) in the Pollar dashboard to attach payments.",
        });
        router.push("/projects/" + created.id);
        return;
      }

      setStep("Verify your wallet…");
      let submitted = pending;
      if (!submitted) {
        const built = buildInitialize(
          wallet.publicKey,
          name.trim(),
          amount,
          clean.length,
          fundingDeadline,
        );
        const payload = {
          name: name.trim(),
          description: description.trim(),
          funding_goal: amount.toString(),
          funding_deadline: fundingDeadline,
          milestones: clean,
          onchain_address: built.project.toBase58(),
        };
        setStep("Simulating, then review in your wallet…");
        const signature = await sendAndConfirm(
          connection,
          wallet.publicKey,
          wallet.signTransaction as <T extends Transaction>(t: T) => Promise<T>,
          built.instruction,
          (s) =>
            savePending({
              signature: s,
              payload: { ...payload, tx_signature: s },
            }),
        );
        submitted = {
          signature,
          payload: { ...payload, tx_signature: signature },
        };
      }
      setStep("Recording the confirmed project…");
      const created = await api<Project>(
        "/projects",
        { method: "POST", body: JSON.stringify(submitted.payload) },
        token,
      );
      savePending(null);
      await clearDraft(token);
      notify({
        kind: "success",
        text: "Your project is ready for collaborators.",
        signature: submitted.signature,
      });
      router.push("/projects/" + created.id);
    } catch (e) {
      notify({ kind: "error", text: errorMessage(e) });
    } finally {
      setBusy(false);
      setStep("");
    }
  }
  if (!DEMO && !account.user)
    return <ProjectAccessPage onCreateAccount={onCreateAccount} />;
  return (
    <section className="page-shell">
      <Link className="back-link" href="/">
        Back to Explore
      </Link>
      <div className="page-intro">
        <span className="eyebrow">LET’S MAKE IT HAPPEN</span>
        <h1>{draftId ? "Continue your project." : "Bring your idea to life."}</h1>
        <p>
          Save a draft anytime and come back later. Publish when the plan is ready —
          funding uses Pollar.
        </p>
      </div>
      <div className="form-layout">
        <form className="panel form-panel" onSubmit={submit}>
          <fieldset disabled={DEMO || busy || !!pending}>
            <h2>The big picture</h2>
            <label>
              Project name
              <input
                required
                maxLength={32}
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="What are we building?"
              />
              <small>
                Up to 32 UTF-8 bytes. The name is permanent on chain.
              </small>
            </label>
            <label>
              Tell the story
              <textarea
                required
                maxLength={5000}
                rows={5}
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder="What is the idea, who is it for, and why does it matter?"
              />
            </label>
            <label>
              Funding goal
              <div className="amount-field">
                <input
                  required
                  inputMode="decimal"
                  value={goal}
                  onChange={(e) => setGoal(e.target.value)}
                  placeholder="50"
                />
                <span>SOL</span>
              </div>
            </label>
            <label>
              Funding deadline
              <input
                required
                type="date"
                min={new Date(Date.now() + 86400_000).toISOString().slice(0, 10)}
                max={new Date(Date.now() + 365 * 86400_000).toISOString().slice(0, 10)}
                value={deadline}
                onChange={(e) => setDeadline(e.target.value)}
              />
              <small>Underfunded projects become refundable after this date.</small>
            </label>
            <hr />
            <div className="subheading">
              <h2>Make a plan</h2>
              <span>{milestones.length}/10 milestones</span>
            </div>
            <p className="form-note milestone-help">
              Break the work into checkpoints. Start with one milestone — add more only if you need them.
            </p>
            {milestones.map((m, i) => (
              <div className="milestone-editor" key={i}>
                <div>
                  <strong>Milestone {i + 1}</strong>
                  {milestones.length > 1 && (
                    <button
                      type="button"
                      className="icon-button"
                      aria-label={`Remove milestone ${i + 1}`}
                      onClick={() =>
                        setMilestones(milestones.filter((_, j) => i !== j))
                      }
                    >
                      <X size={18} />
                    </button>
                  )}
                </div>
                <label>
                  Milestone title
                  <input
                    required
                    maxLength={120}
                    value={m.title}
                    onChange={(e) =>
                      setMilestones(
                        milestones.map((v, j) =>
                          j === i ? { ...v, title: e.target.value } : v,
                        ),
                      )
                    }
                    placeholder="Ship the first working prototype"
                  />
                </label>
                <label>
                  What done looks like
                  <textarea
                    maxLength={2000}
                    rows={2}
                    value={m.description}
                    onChange={(e) =>
                      setMilestones(
                        milestones.map((v, j) =>
                          j === i ? { ...v, description: e.target.value } : v,
                        ),
                      )
                    }
                    placeholder="Optional details for collaborators"
                  />
                </label>
              </div>
            ))}
            {milestones.length < 10 && (
              <button
                type="button"
                className="text-link add-milestone-link"
                onClick={() =>
                  setMilestones([...milestones, { title: "", description: "" }])
                }
              >
                <Plus size={16} /> Add another milestone
              </button>
            )}
          </fieldset>
          {pending ? (
            <RecoveryPanel
              pending={pending}
              busy={busy}
              onRetry={() => void submit()}
              onClear={() => savePending(null)}
            />
          ) : (
            <div className="create-actions">
              <button
                type="button"
                className="button secondary full"
                disabled={busy || savingDraft || DEMO}
                onClick={() => void saveDraft()}
              >
                {savingDraft ? "Saving draft…" : draftId ? "Save progress" : "Save draft & finish later"}
              </button>
              <button
                className="button primary full"
                disabled={busy || DEMO || !pollar.ready}
              >
                {busy ? step || "Publishing…" : "Publish project"}
              </button>
              {!pollar.ready && (
                <div className="payment-inline">
                  <p>Link Pollar before publishing so the project can receive funding.</p>
                  {pollar.configured ? (
                    <button type="button" className="button secondary full" onClick={pollar.openLogin}>
                      Link Pollar payments
                    </button>
                  ) : (
                    <p className="field-error">Pollar is not configured in this environment.</p>
                  )}
                </div>
              )}
              {pollar.ready && !pollar.solanaWallet && (
                <p className="form-note">
                  Pollar is linked, but wallet creation looks disabled. You can still publish
                  to Explore; for payments, set Wallet creation to <strong>On demand</strong> in
                  Pollar → Wallets → Settings (and enable Solana).
                </p>
              )}
              <p className="form-note">
                Drafts stay on your dashboard until you publish. You can stop anytime and continue later.
              </p>
            </div>
          )}
        </form>
        <aside>
          <div className="panel guidance">
            <span className="guidance-symbol">✦</span>
            <h2>
              A shared vision.
              <br />A solid foundation.
            </h2>
            <p>
              Good collaborations start with a clear goal and small, meaningful
              steps.
            </p>
            <ul>
              <li>
                <Check />
                Tell people why it matters.
              </li>
              <li>
                <Check />
                Make each milestone verifiable.
              </li>
              <li>
                <Check />
                Keep your collaborators informed.
              </li>
            </ul>
            <div className="guidance-note">
              <ShieldCheck />
              <span>
                Funds stay in escrow until the goal is met. Each completed
                milestone pays the creator an equal share; the final payout
                includes rounding.
              </span>
            </div>
          </div>
          <div className="small-note">
            <strong>Reward the first believers.</strong>
            <p>
              Deposits made while funding is below 50% earn 1.5× equity. Later
              deposits earn 1×. Equity becomes claimable once the project is
              fully funded.
            </p>
            <p>
              Equity tokens are transferable project tokens. They do not
              establish legal shares or guarantee a return. If funding does
              not finish by the deadline, contributors can recover their SOL.
            </p>
          </div>
        </aside>
      </div>
    </section>
  );
}

function ProjectDetail({
  id,
  auth,
  notify,
  onCreateAccount,
}: {
  id: string;
  auth: Auth;
  notify: Notify;
  onCreateAccount: () => void;
}) {
  const wallet = useWallet(),
    { connection } = useConnection(),
    account = useAccount(),
    pollar = usePollarAccount(),
    who = wallet.publicKey?.toBase58() || "";
  const [p, setProject] = useState<Project | null>(null),
    [loading, setLoading] = useState(true),
    [error, setError] = useState(""),
    [amount, setAmount] = useState(""),
    [busy, setBusy] = useState(false),
    [verifiers, setVerifiers] = useState(""),
    [inviteWallet, setInviteWallet] = useState(""),
    [inviteRole, setInviteRole] = useState<"contributor" | "maintainer">(
      "contributor",
    ),
    [activity, setActivity] = useState<Contribution[]>([]);
  const [pending, savePending] = useRecovery("collabforge:" + id + ":" + who);
  const load = useCallback(
    async (refresh = false) => {
      try {
        const project = DEMO
          ? DEMO_PROJECTS.find((p) => p.id === id)
          : await api<Project>(
              `/projects/${encodeURIComponent(id)}${refresh ? "?refresh=true" : ""}`,
            );
        if (!project) throw new Error("Project not found.");
        setProject(project);
        setError("");
        if (!DEMO) {
          const history = await api<{ items: Contribution[] }>(
            `/projects/${id}/contributions`,
          );
          setActivity(history.items);
        }
      } catch (e) {
        setError(errorMessage(e));
      } finally {
        setLoading(false);
      }
    },
    [id],
  );
  useEffect(() => {
    void load();
    if (DEMO) return;
    const timer = setInterval(() => {
      if (document.visibilityState === "visible") void load(true);
    }, 15000);
    return () => clearInterval(timer);
  }, [load]);
  async function fundWithPollar() {
    if (!pollar.ready) {
      notify({ kind: "error", text: "Link Pollar payments before funding this project." });
      return;
    }
    setBusy(true);
    notify(null);
    try {
      if (!pollar.solanaWallet) await pollar.createWallet();
      pollar.openSend();
      notify({
        kind: "success",
        text: "Complete the transfer in Pollar to fund this project with SOL.",
      });
    } catch (e) {
      notify({ kind: "error", text: errorMessage(e) });
    } finally {
      setBusy(false);
    }
  }
  async function transact(operation: Operation, index?: number) {
    if (!p) return;
    setBusy(true);
    notify(null);
    try {
      if (operation === "contribute" && !pollar.ready)
        throw new Error("Link Pollar payments before funding this project.");
      if (operation === "contribute" && (!wallet.publicKey || !wallet.signTransaction)) {
        await fundWithPollar();
        return;
      }
      if (DEMO || !wallet.publicKey || !wallet.signTransaction)
        throw new Error("This on-chain action needs a signing wallet. Funding can use Pollar instead.");
      const token = await auth();
      let submitted = pending;
      if (!submitted) {
        const lamports =
          operation === "contribute" ? parseSol(amount) : undefined;
        const endpoint =
          operation === "contribute"
            ? "contribute"
            : operation === "claim_equity"
              ? "claim"
              : operation === "set_verifiers"
                ? "verifiers"
                : operation === "cancel_project"
                  ? "cancel"
                  : operation === "expire_project"
                    ? "expire"
                    : operation === "refund_contribution"
                      ? "refund"
                : `milestones/${index}/complete`;
        const verifierList = verifiers.split(/[\s,]+/).filter(Boolean);
        const body = lamports
          ? { amount: lamports.toString() }
          : operation === "set_verifiers"
            ? { verifiers: verifierList }
            : {};
        const intent = await api<Intent>(
          `/projects/${p.id}/${endpoint}`,
          { method: "POST", body: JSON.stringify(body) },
          token,
        );
        const ix = instructionFromIntent(
          intent,
          operation,
          wallet.publicKey,
          p,
          lamports,
          index,
        );
        if (operation === "set_verifiers") {
          // Compare the exact locally constructed public-key vector before signing.
          const encoded = ix.data.subarray(8);
          if (
            encoded.readUInt32LE(0) !== verifierList.length ||
            verifierList.some(
              (v, i) =>
                !encoded
                  .subarray(4 + i * 32, 36 + i * 32)
                  .equals(new PublicKey(v).toBuffer()),
            )
          )
            throw new Error("Verifier list mismatch.");
        }
        const signature = await sendAndConfirm(
          connection,
          wallet.publicKey,
          wallet.signTransaction as <T extends Transaction>(t: T) => Promise<T>,
          ix,
          (s) => savePending({ signature: s, intent_id: intent.intent_id }),
        );
        submitted = { signature, intent_id: intent.intent_id };
      }
      await api(
        `/projects/${p.id}/confirm`,
        {
          method: "POST",
          body: JSON.stringify({
            intent_id: submitted.intent_id,
            tx_signature: submitted.signature,
          }),
        },
        token,
      );
      savePending(null);
      setAmount("");
      notify({
        kind: "success",
        text: "Transaction confirmed and recorded.",
        signature: submitted.signature,
      });
      await load(true);
    } catch (e) {
      notify({ kind: "error", text: errorMessage(e) });
    } finally {
      setBusy(false);
    }
  }
  async function invite(event: FormEvent) {
    event.preventDefault();
    if (!p) return;
    setBusy(true);
    try {
      await api(
        `/projects/${p.id}/invitations`,
        {
          method: "POST",
          body: JSON.stringify({
            invitee_wallet: inviteWallet.trim(),
            role: inviteRole,
          }),
        },
        await auth(),
      );
      setInviteWallet("");
      notify({ kind: "success", text: "Team invitation sent." });
    } catch (e) {
      notify({ kind: "error", text: errorMessage(e) });
    } finally {
      setBusy(false);
    }
  }
  if (loading)
    return (
      <section className="page-shell">
        <Loading />
      </section>
    );
  if (!p)
    return (
      <section className="page-shell">
        <Empty title="Project unavailable">
          {error}
          <button className="button secondary" onClick={() => void load()}>
            Retry
          </button>
        </Empty>
      </section>
    );
  const open =
      phase(p) === "open" && new Date(p.funding_deadline).getTime() > Date.now(),
    percent = multiplier(p),
    creator = who === p.creator_wallet,
    canVerify = creator || p.verifiers?.includes(who),
    fullyFunded = BigInt(p.total_funded) === BigInt(p.funding_goal),
    deadlinePassed = new Date(p.funding_deadline).getTime() <= Date.now(),
    canRefund =
      p.cancelled &&
      activity.some(
        (c) => c.contributor_wallet === who && !c.refunded && BigInt(c.amount) > 0n,
      );
  let estimate = "—";
  try {
    estimate = formatSol(equityFor(parseSol(amount), percent), 9);
  } catch {}
  return (
    <section className="page-shell">
      <Link href="/" className="back-link">
        All projects
      </Link>
      {error && (
        <div className="notice error" role="alert">
          Live refresh failed: {error}
        </div>
      )}
      <div className="detail-heading">
        <Mark index={p.name.length} large />
        <div>
          <Status project={p} />
          <h1>{p.name}</h1>
          <p>
            Created by{" "}
            <span className="mono">{shortAddress(p.creator_wallet)}</span>
            {!DEMO && (
              <a
                href={explorerUrl(p.creator_wallet)}
                target="_blank"
                rel="noreferrer"
                aria-label="Creator on Solana Explorer"
              >
                <ExternalLink size={15} />
              </a>
            )}
          </p>
        </div>
      </div>
      <div className="detail-layout">
        <div>
          <section className="panel detail-panel">
            <span className="eyebrow">THE IDEA</span>
            <h2>Something worth building.</h2>
            <p className="project-story">{p.description}</p>
          </section>
          <section className="panel detail-panel">
            <div className="subheading">
              <div>
                <span className="eyebrow">THE ROAD AHEAD</span>
                <h2>One milestone at a time.</h2>
              </div>
              <span>
                {p.milestones_completed}/{p.milestone_count}
              </span>
            </div>
            <div className="milestone-list">
              {p.milestones.map((m, i) => (
                <div
                  className={`milestone ${i < p.milestones_completed ? "finished" : ""}`}
                  key={i}
                >
                  <span className="milestone-marker">
                    {i < p.milestones_completed ? <Check size={18} /> : i + 1}
                  </span>
                  <div>
                    <small>
                      {i < p.milestones_completed
                        ? "COMPLETED"
                        : i === p.milestones_completed
                          ? "UP NEXT"
                          : "COMING UP"}
                    </small>
                    <h3>{m.title}</h3>
                    <p>{m.description}</p>
                    {canVerify && i === p.milestones_completed && (
                      <button
                        className="button secondary"
                        disabled={busy || DEMO || !!pending || !fullyFunded}
                        onClick={() => void transact("complete_milestone", i)}
                      >
                        Complete milestone
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>
            <p className="form-note">
              Payouts require full funding. The creator or an approved verifier
              can mark work complete; the program cannot assess work quality.
            </p>
          </section>
          {creator && (
            <section className="panel detail-panel">
              <h2>Project verifiers</h2>
              <p className="muted">
                Current:{" "}
                {p.verifiers?.length
                  ? p.verifiers.map(shortAddress).join(", ")
                  : "Creator only"}
              </p>
              <label>
                Replace verifier list
                <textarea
                  rows={3}
                  placeholder="Up to 5 wallet addresses, separated by commas. Leave empty to remove all."
                  value={verifiers}
                  onChange={(e) => setVerifiers(e.target.value)}
                />
              </label>
              <button
                className="button secondary"
                disabled={DEMO || busy || !!pending}
                onClick={() => void transact("set_verifiers")}
              >
                Update verifiers
              </button>
            </section>
          )}
          <section className="panel detail-panel">
            <div className="subheading">
              <div>
                <span className="eyebrow">BUILD TOGETHER</span>
                <h2>Project team</h2>
              </div>
              <span>{p.members?.length || 1} members</span>
            </div>
            <div className="activity team-list">
              {(p.members || []).map((member) => (
                <div key={member.id}>
                  <span className="mono">{shortAddress(member.wallet_address)}</span>
                  <strong>{member.role}</strong>
                </div>
              ))}
            </div>
            {creator && (
              <form onSubmit={invite} className="team-invite">
                <label>
                  Invite a wallet
                  <input
                    required
                    value={inviteWallet}
                    onChange={(e) => setInviteWallet(e.target.value)}
                    placeholder="Solana wallet address"
                  />
                </label>
                <label>
                  Collaboration role
                  <select
                    value={inviteRole}
                    onChange={(e) =>
                      setInviteRole(e.target.value as "contributor" | "maintainer")
                    }
                  >
                    <option value="contributor">Contributor</option>
                    <option value="maintainer">Maintainer</option>
                  </select>
                </label>
                <button className="button secondary" disabled={busy}>
                  Invite teammate
                </button>
              </form>
            )}
            <p className="form-note">
              Team roles organize collaboration in CollabForge. On-chain milestone
              approval remains limited to the creator and configured verifiers.
            </p>
          </section>
          <section className="panel detail-panel">
            <h2>Recent contributions</h2>
            {DEMO ? (
              <p className="muted">
                Sample project. No real contributions have been recorded.
              </p>
            ) : activity.length ? (
              <div className="activity">
                {activity.map((c) => (
                  <div key={c.id}>
                    <span>
                      {shortAddress(c.contributor_wallet)}
                      <small>
                        {c.multiplier / 100}× equity ·{" "}
                        {c.refunded
                          ? "refunded"
                          : c.claimed
                            ? "claimed"
                            : "earned"}
                      </small>
                    </span>
                    <strong>{formatSol(c.amount)} SOL</strong>
                    <a
                      aria-label="Contribution transaction"
                      href={explorerUrl(c.tx_signature, "tx")}
                      target="_blank"
                      rel="noreferrer"
                    >
                      <ExternalLink size={16} />
                    </a>
                  </div>
                ))}
              </div>
            ) : (
              <p className="muted">Be the first to back this idea.</p>
            )}
          </section>
          {!DEMO && (
            <a
              className="onchain-note"
              href={explorerUrl(p.onchain_address)}
              target="_blank"
              rel="noreferrer"
            >
              <ShieldCheck size={18} />
              View project on Solana Explorer <ExternalLink size={14} />
            </a>
          )}
        </div>
        <aside>
          <section className="panel funding-panel">
            <span className="eyebrow">BACK THE POSSIBILITY</span>
            <div className="funding-total">
              {formatSol(p.total_funded)} <span>SOL</span>
            </div>
            <p>raised of {formatSol(p.funding_goal)} SOL</p>
            <p className="deadline-copy">
              Funding closes {new Date(p.funding_deadline).toLocaleDateString()}.
            </p>
            <Progress project={p} />
            <div className="funding-meta">
              <span>{fundingPercent(p)}% funded</span>
              <span>{p.contributor_count || 0} contributors</span>
            </div>
            <hr />
            {pending ? (
              <RecoveryPanel
                pending={pending}
                busy={busy}
                onRetry={() => void transact("contribute")}
                onClear={() => savePending(null)}
              />
            ) : (
              <>
                {open && !account.user ? (
                  <div className="payment-inline">
                    <h3>Create an account to fund this project.</h3>
                    <p>Dashboard and posting stay available. Funding uses Pollar — no Phantom required.</p>
                    <button type="button" className="button primary full" onClick={onCreateAccount}>Create account</button>
                  </div>
                ) : open && !pollar.ready ? (
                  <PaymentAccess />
                ) : open ? (
                  <form
                    onSubmit={(e) => {
                      e.preventDefault();
                      if (wallet.connected) void transact("contribute");
                      else void fundWithPollar();
                    }}
                  >
                    <label>
                      Your contribution
                      <div className="amount-field">
                        <input
                          required={wallet.connected}
                          inputMode="decimal"
                          aria-label="Contribution in SOL"
                          placeholder="0.00"
                          value={amount}
                          disabled={DEMO || busy}
                          onChange={(e) => setAmount(e.target.value)}
                        />
                        <span>SOL</span>
                      </div>
                    </label>
                    <div className="amount-presets">
                      {["0.1", "0.5", "1", "5"].map((n) => (
                        <button
                          type="button"
                          disabled={DEMO || busy}
                          key={n}
                          onClick={() => setAmount(n)}
                        >
                          {n} SOL
                        </button>
                      ))}
                    </div>
                    <div className="equity-estimate">
                      <span>Estimated equity ({percent / 100}×)</span>
                      <strong>{estimate}</strong>
                    </div>
                    <button
                      className="button primary full"
                      disabled={DEMO || busy || !pollar.ready}
                    >
                      {busy
                        ? wallet.connected
                          ? "Review transaction in wallet…"
                          : "Opening Pollar…"
                        : wallet.connected
                          ? "Back this project"
                          : "Fund with Pollar"}
                    </button>
                  </form>
                ) : (
                  <div className="funding-complete">
                    <Check />
                    <h3>Funding goal reached.</h3>
                    <p>Now it’s time to build what’s next.</p>
                  </div>
                )}
                <button
                  type="button"
                  className="button secondary full claim-button"
                  disabled={DEMO || busy || !wallet.connected || !fullyFunded}
                  onClick={() => void transact("claim_equity")}
                >
                  Claim earned equity
                </button>
                {creator && !fullyFunded && !p.cancelled && (
                  <button
                    type="button"
                    className="button secondary full"
                    disabled={busy || DEMO}
                    onClick={() => void transact("cancel_project")}
                  >
                    Cancel and open refunds
                  </button>
                )}
                {!creator && deadlinePassed && !fullyFunded && !p.cancelled && (
                  <button
                    type="button"
                    className="button secondary full"
                    disabled={busy || DEMO || !wallet.connected}
                    onClick={() => void transact("expire_project")}
                  >
                    Close expired funding
                  </button>
                )}
                {canRefund && (
                  <button
                    type="button"
                    className="button primary full"
                    disabled={busy || DEMO}
                    onClick={() => void transact("refund_contribution")}
                  >
                    Refund my contribution
                  </button>
                )}
              </>
            )}
            <p className="form-note">
              {DEMO
                ? "Read-only sample. No transactions will be sent."
                : `Your wallet is the fee payer on ${NETWORK}. Contributions go to the project escrow; claims go to your token account.`}
            </p>
            <div className="reward-note">
              <span>{percent / 100}×</span>
              <p>
                Early deposits earn 1.5× while pre-deposit funding is below 50%.
                Later deposits earn 1×. The whole deposit uses that rate;
                another transaction can change your estimate.
              </p>
            </div>
            <p className="form-note">
              Equity can be claimed after full funding. If an underfunded project
              is cancelled or expires, each contributor can refund their escrowed
              SOL. Tokens do not guarantee legal ownership or a financial return.
            </p>
            {!DEMO && (
              <small className="refresh-note">
                Funding refreshes every 15 seconds while this page is visible.
              </small>
            )}
          </section>
        </aside>
      </div>
    </section>
  );
}

function DashboardPage({ auth, notify, onCreateAccount }: { auth: Auth; notify: Notify; onCreateAccount: () => void }) {
  const account = useAccount(),
    [data, setData] = useState<Dashboard | null>(null),
    [busy, setBusy] = useState(false);
  async function load() {
    setBusy(true);
    try {
      if (!account.token) throw new Error("Sign in to load your dashboard.");
      setData(await api<Dashboard>("/users/me/dashboard", {}, account.token));
    } catch (e) {
      notify({ kind: "error", text: errorMessage(e) });
    } finally {
      setBusy(false);
    }
  }
  useEffect(() => {
    if (!DEMO && account.token) void load();
  }, [account.token]);
  async function answerInvitation(id: string, answer: "accept" | "decline") {
    setBusy(true);
    try {
      await api(
        `/invitations/${id}/${answer}`,
        { method: "POST", body: JSON.stringify({}) },
        await auth(),
      );
      notify({
        kind: "success",
        text: answer === "accept" ? "You joined the project team." : "Invitation declined.",
      });
      await load();
    } catch (e) {
      notify({ kind: "error", text: errorMessage(e) });
    } finally {
      setBusy(false);
    }
  }
  const projects = DEMO ? DEMO_PROJECTS.slice(0, 2) : data?.projects || [],
    contributions = data?.contributions || [];
  return (
    <section className="page-shell">
      <div className="section-heading page-intro">
        <div>
          <span className="eyebrow">YOUR CORNER OF COLLABFORGE</span>
          <h1>Look what you’re building.</h1>
          <p>Your ideas, your collaborations, and every step forward.</p>
        </div>
        <Link className="button primary" href="/create">
          <Plus size={18} />
          New project
        </Link>
      </div>
      {!DEMO && !account.user ? (
        <AccountWalletStep onCreateAccount={onCreateAccount} />
      ) : !DEMO && !data ? (
        busy ? <Loading /> : <Empty title="We couldn’t load your dashboard."><button className="button primary" onClick={() => void load()}>Try again</button></Empty>
      ) : (
        <>
          {!!data?.invitations.length && (
            <section className="panel invitations-panel">
              <span className="eyebrow">TEAM INVITATIONS</span>
              <h2>People want to build with you.</h2>
              {data.invitations.map((invitation) => (
                <div className="invitation-row" key={invitation.id}>
                  <div>
                    <strong>{invitation.project_name}</strong>
                    <small>
                      Invited as {invitation.role} by {shortAddress(invitation.inviter_wallet)}
                    </small>
                  </div>
                  <div className="button-row">
                    <button
                      className="button primary"
                      disabled={busy}
                      onClick={() => void answerInvitation(invitation.id, "accept")}
                    >
                      Accept
                    </button>
                    <button
                      className="button secondary"
                      disabled={busy}
                      onClick={() => void answerInvitation(invitation.id, "decline")}
                    >
                      Decline
                    </button>
                  </div>
                </div>
              ))}
            </section>
          )}
          <div className="dashboard-stats">
            <div className="panel">
              <small>Projects created</small>
              <strong>{projects.length}</strong>
              <span>Ideas you put into motion</span>
            </div>
            <div className="panel">
              <small>Contributed</small>
              <strong>
                {DEMO ? "3.5" : formatSol(data?.totals.contributed || "0")} SOL
              </strong>
              <span>{DEMO ? "Sample activity" : "Verified contributions"}</span>
            </div>
            <div className="panel">
              <small>Milestones completed</small>
              <strong>
                {projects.reduce((s, p) => s + p.milestones_completed, 0)}
              </strong>
              <span>Real progress, step by step</span>
            </div>
          </div>
          <div className="section-heading">
            <h2>Your projects</h2>
            {!DEMO && (
              <button
                className="button secondary"
                disabled={busy}
                onClick={() => void load()}
              >
                Refresh activity
              </button>
            )}
          </div>
          {!!data?.drafts?.length && (
            <>
              <div className="section-heading">
                <h2>Continue drafting</h2>
              </div>
              <div className="panel activity">
                {data.drafts.map((draft) => (
                  <Link key={draft.id} href={`/create?draft=${draft.id}`}>
                    <Mark />
                    <span>
                      <strong>{draft.name || "Untitled draft"}</strong>
                      <small>
                        Updated {new Date(draft.updated_at).toLocaleString()} · Resume anytime
                      </small>
                    </span>
                    <strong>Continue</strong>
                  </Link>
                ))}
              </div>
            </>
          )}
          {projects.length ? (
            <div className="project-grid">
              {projects.map((p, i) => (
                <ProjectCard key={p.id} project={p} index={i} />
              ))}
            </div>
          ) : (
            <Empty title="A blank canvas, full of possibility.">
              <Link href="/create">Create your first project.</Link>
            </Empty>
          )}
          <div className="section-heading spaced">
            <h2>Projects you’re backing</h2>
          </div>
          {DEMO ? (
            <div className="panel activity demo-activity">
              <Link href="/projects/demo-3">
                <Mark index={2} />
                <span>
                  <strong>Sound Collective</strong>
                  <small>Sample contribution · 1.5× equity</small>
                </span>
                <strong>2.5 SOL</strong>
              </Link>
              <Link href="/projects/demo-5">
                <Mark index={4} />
                <span>
                  <strong>Community Ledger</strong>
                  <small>Sample contribution · equity claimed</small>
                </span>
                <strong>1 SOL</strong>
              </Link>
            </div>
          ) : contributions.length ? (
            <div className="panel activity">
              {contributions.map((c) => (
                <Link key={c.id} href={`/projects/${c.project_id}`}>
                  <span>
                    <strong>{c.project_name}</strong>
                    <small>
                      {c.multiplier / 100}× equity ·{" "}
                      {c.refunded
                        ? "refunded"
                        : c.claimed
                          ? "claimed"
                          : "equity after full funding"}
                    </small>
                  </span>
                  <strong>{formatSol(c.amount)} SOL</strong>
                </Link>
              ))}
            </div>
          ) : (
            <Empty title="Find an idea you believe in.">
              <Link href="/">Discover a project to back.</Link>
            </Empty>
          )}
        </>
      )}
    </section>
  );
}

function PollarWalletPanel({ notify }: { notify: Notify }) {
  const pollar = usePollarAccount();
  const [busy, setBusy] = useState(false);
  async function createWallet() {
    setBusy(true);
    try {
      await pollar.createWallet();
    } catch (e) {
      notify({ kind: "error", text: errorMessage(e) });
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="panel pollar-wallet-panel">
      <div>
        <span className="eyebrow">HACKATHON PAYMENTS</span>
        <h2>Pollar payments</h2>
        <p>
          Pollar is the Solana payment layer for this demo. Link it to fund projects
          and move SOL — Phantom and other browser wallets are optional.
        </p>
      </div>
      {!pollar.configured ? (
        <p className="form-note">Pollar payments are not configured yet. Your CollabForge account and connected wallet still work normally.</p>
      ) : !pollar.ready ? (
        <button type="button" className="button secondary" disabled={pollar.configStatus === "loading"} onClick={pollar.openLogin}>
          {pollar.configStatus === "loading" ? "Opening payments…" : "Link Pollar payments"}
        </button>
      ) : pollar.solanaWallet ? (
        <>
          <p className="mono pollar-address">
            Solana wallet: {shortAddress(pollar.solanaWallet)}
          </p>
          <div className="button-row">
            <button
              type="button"
              className="button secondary"
              onClick={pollar.openWalletBalance}
            >
              Balances
            </button>
            <button
              type="button"
              className="button secondary"
              onClick={pollar.openSend}
            >
              Send
            </button>
            <button
              type="button"
              className="button secondary"
              onClick={pollar.openReceive}
            >
              Receive
            </button>
          </div>
        </>
      ) : (
        <>
          <p className="form-note">
            Set wallet creation to <strong>On demand</strong> in your Pollar
            dashboard before using this action.
          </p>
          <button
            type="button"
            className="button secondary"
            disabled={busy}
            onClick={() => void createWallet()}
          >
            {busy ? "Creating Pollar wallet…" : "Set up Pollar wallet"}
          </button>
        </>
      )}
    </div>
  );
}

function Profile({
  user,
  setUser,
  notify,
  onCreateAccount,
}: {
  user: User | null;
  setUser: (u: User) => void;
  notify: Notify;
  onCreateAccount: () => void;
}) {
  const wallet = useWallet(),
    account = useAccount(),
    [name, setName] = useState(""),
    [bio, setBio] = useState(""),
    [avatar, setAvatar] = useState(""),
    [busy, setBusy] = useState(false);
  useEffect(() => {
    setName(DEMO ? "Alex Morgan" : user?.username || "");
    setBio(
      DEMO
        ? "Builder, curious human, and believer in good things made together."
        : user?.bio || "",
    );
    setAvatar(user?.avatar_url || "");
  }, [user]);
  async function save(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    try {
      const updated = await api<User>(
        "/users/me",
        {
          method: "PATCH",
          body: JSON.stringify({
            username: name.trim(),
            bio: bio.trim(),
            avatar_url: avatar.trim() || null,
          }),
        },
        account.token || undefined,
      );
      setUser(updated);
      notify({ kind: "success", text: "Your profile has been updated." });
    } catch (e) {
      notify({ kind: "error", text: errorMessage(e) });
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="page-shell narrow">
      <div className="page-intro">
        <span className="eyebrow">THE PERSON BEHIND THE PROJECTS</span>
        <h1>A little about you.</h1>
        <p>Help future collaborators put a person to the possibilities.</p>
      </div>
      {!DEMO && !user ? (
        <AccountWalletStep onCreateAccount={onCreateAccount} />
      ) : (
        <>
          <div className="panel profile-panel">
            <div className="profile-cover">
              <span>✳</span>
              <span>Ideas grow better together.</span>
            </div>
            <div className="profile-body">
              <div className="profile-avatar">
                {name ? name.slice(0, 2).toUpperCase() : "YOU"}
              </div>
              <p className="mono muted">
                {wallet.publicKey
                  ? shortAddress(wallet.publicKey.toBase58())
                  : "Sample profile"}
              </p>
              <form onSubmit={save}>
                <fieldset disabled={DEMO || busy}>
                  <label>
                    Username
                    <input
                      required
                      maxLength={80}
                      value={name}
                      onChange={(e) => setName(e.target.value)}
                    />
                  </label>
                  <label>
                    Your story
                    <textarea
                      rows={5}
                      maxLength={2000}
                      value={bio}
                      onChange={(e) => setBio(e.target.value)}
                    />
                  </label>
                  <label>
                    Avatar URL <small>Optional HTTPS image URL</small>
                    <input
                      type="url"
                      maxLength={500}
                      value={avatar}
                      onChange={(e) => setAvatar(e.target.value)}
                      placeholder="https://…"
                    />
                  </label>
                  <button className="button primary">
                    {busy ? "Saving…" : "Save profile"}
                  </button>
                </fieldset>
                {DEMO && (
                  <p className="form-note">
                    Sample profile. Editing is disabled.
                  </p>
                )}
              </form>
            </div>
          </div>
          <PollarWalletPanel notify={notify} />
        </>
      )}
    </section>
  );
}

type AdminOverview = {
  counts: {
    users: number;
    projects: number;
    drafts: number;
    contributions: number;
    transactions: number;
  };
  users: User[];
  projects: Project[];
  drafts: ProjectDraft[];
  contributions: Contribution[];
  transactions: {
    signature: string;
    user_id: string;
    project_id: string;
    kind: string;
    created_at: string;
  }[];
};

function AdminPage({ notify }: { notify: Notify }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [token, setToken] = useState<string | null>(null);
  const [configured, setConfigured] = useState<boolean | null>(null);
  const [data, setData] = useState<AdminOverview | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    try {
      setToken(localStorage.getItem("collabforge:admin") || null);
    } catch {
      setToken(null);
    }
    void api<{ configured: boolean }>("/admin/status")
      .then((status) => setConfigured(status.configured))
      .catch(() => setConfigured(false));
  }, []);
  async function load(adminToken: string) {
    setBusy(true);
    try {
      setData(await api<AdminOverview>("/admin/overview", {}, adminToken));
    } catch (e) {
      setData(null);
      try {
        localStorage.removeItem("collabforge:admin");
      } catch {}
      setToken(null);
      notify({ kind: "error", text: errorMessage(e) });
    } finally {
      setBusy(false);
    }
  }
  useEffect(() => {
    if (token) void load(token);
  }, [token]);
  async function login(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    notify(null);
    try {
      const session = await api<{ access_token: string }>("/admin/login", {
        method: "POST",
        body: JSON.stringify({ email, password }),
      });
      try {
        localStorage.setItem("collabforge:admin", session.access_token);
      } catch {}
      setToken(session.access_token);
    } catch (e) {
      notify({ kind: "error", text: errorMessage(e) });
    } finally {
      setBusy(false);
    }
  }
  function logout() {
    try {
      localStorage.removeItem("collabforge:admin");
    } catch {}
    setToken(null);
    setData(null);
  }
  if (!token) {
    return (
      <section className="page-shell narrow">
        <div className="page-intro">
          <span className="eyebrow">OPERATOR ACCESS</span>
          <h1>Admin dashboard.</h1>
          <p>Sign in with the ADMIN_EMAIL and ADMIN_PASSWORD from your environment.</p>
        </div>
        {configured === false && (
          <div className="panel payment-inline" role="status">
            <h3>Admin is not configured on the API yet.</h3>
            <p>
              In Render, open the <strong>backend/API</strong> service → Environment, add:
            </p>
            <p className="mono">ADMIN_EMAIL=admin@yourdomain.com</p>
            <p className="mono">ADMIN_PASSWORD=a-long-secret</p>
            <p>Save, redeploy the API, then refresh this page.</p>
          </div>
        )}
        <form className="panel form-panel" onSubmit={login}>
          <label>
            Admin email
            <input required type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="username" />
          </label>
          <label>
            Admin password
            <input required type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" />
          </label>
          <button className="button primary" disabled={busy || configured === false}>
            {busy ? "Signing in…" : "Sign in"}
          </button>
        </form>
      </section>
    );
  }
  return (
    <section className="page-shell">
      <div className="section-heading page-intro">
        <div>
          <span className="eyebrow">OPERATOR ACCESS</span>
          <h1>Platform overview.</h1>
          <p>Users, project posts, drafts, contributions, and confirmed transactions.</p>
        </div>
        <div className="button-row">
          <button className="button secondary" disabled={busy} onClick={() => token && void load(token)}>
            Refresh
          </button>
          <button className="button secondary" onClick={logout}>
            Sign out
          </button>
        </div>
      </div>
      {!data ? (
        busy ? <Loading /> : <Empty title="Could not load admin data.">Refresh and try again.</Empty>
      ) : (
        <>
          <div className="dashboard-stats">
            <div className="panel"><small>Users</small><strong>{data.counts.users}</strong></div>
            <div className="panel"><small>Projects</small><strong>{data.counts.projects}</strong></div>
            <div className="panel"><small>Drafts</small><strong>{data.counts.drafts}</strong></div>
            <div className="panel"><small>Contributions</small><strong>{data.counts.contributions}</strong></div>
            <div className="panel"><small>Transactions</small><strong>{data.counts.transactions}</strong></div>
          </div>
          <div className="section-heading"><h2>Users</h2></div>
          <div className="panel admin-table">
            {data.users.map((user) => (
              <div className="admin-row" key={user.id}>
                <strong>{user.username || "Unnamed"}</strong>
                <span>{user.email || "No email"}</span>
                <span className="mono">{user.wallet_address ? shortAddress(user.wallet_address) : "No wallet"}</span>
              </div>
            ))}
          </div>
          <div className="section-heading spaced"><h2>Published projects</h2></div>
          <div className="panel admin-table">
            {data.projects.map((project) => (
              <Link className="admin-row" key={project.id} href={`/projects/${project.id}`}>
                <strong>{project.name}</strong>
                <span>{formatSol(project.total_funded)} / {formatSol(project.funding_goal)} SOL</span>
                <span>{project.status}</span>
              </Link>
            ))}
          </div>
          <div className="section-heading spaced"><h2>Saved drafts</h2></div>
          <div className="panel admin-table">
            {data.drafts.length ? data.drafts.map((draft) => (
              <div className="admin-row" key={draft.id}>
                <strong>{draft.name || "Untitled draft"}</strong>
                <span>{draft.user_id ? shortAddress(draft.user_id) : "User"}</span>
                <span>{new Date(draft.updated_at).toLocaleString()}</span>
              </div>
            )) : <p className="form-note">No drafts yet.</p>}
          </div>
          <div className="section-heading spaced"><h2>Recent contributions</h2></div>
          <div className="panel admin-table">
            {data.contributions.map((item) => (
              <div className="admin-row" key={item.id}>
                <strong>{item.project_name || item.project_id}</strong>
                <span>{formatSol(item.amount)} SOL</span>
                <span className="mono">{shortAddress(item.contributor_wallet)}</span>
              </div>
            ))}
          </div>
          <div className="section-heading spaced"><h2>Recent transactions</h2></div>
          <div className="panel admin-table">
            {data.transactions.map((item) => (
              <a
                className="admin-row"
                key={item.signature}
                href={explorerUrl(item.signature, "tx")}
                target="_blank"
                rel="noreferrer"
              >
                <strong>{item.kind}</strong>
                <span className="mono">{shortAddress(item.signature)}</span>
                <span>{new Date(item.created_at).toLocaleString()}</span>
              </a>
            ))}
          </div>
        </>
      )}
    </section>
  );
}
