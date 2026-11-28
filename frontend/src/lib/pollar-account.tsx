"use client";

import {
  createContext,
  useContext,
  type ReactNode,
} from "react";
import { PollarProvider, usePollar } from "@pollar/react";

type PollarAccount = {
  configured: boolean;
  authenticated: boolean;
  ready: boolean;
  configStatus: "not_configured" | "loading" | "ready" | "error";
  solanaWallet: string | null;
  openLogin: () => void;
  logout: () => void;
  retryConfig: () => void;
  createWallet: () => Promise<string | null>;
  openWalletBalance: () => void;
  openSend: () => void;
  openReceive: () => void;
};

function notConfigured(): never {
  throw new Error("Pollar onboarding is not configured for this app.");
}

const unavailable: PollarAccount = {
  configured: false,
  authenticated: false,
  ready: false,
  configStatus: "not_configured",
  solanaWallet: null,
  openLogin: notConfigured,
  logout: notConfigured,
  retryConfig: notConfigured,
  createWallet: async () => notConfigured(),
  openWalletBalance: notConfigured,
  openSend: notConfigured,
  openReceive: notConfigured,
};

const PollarAccountContext = createContext(unavailable);
const apiKey = process.env.NEXT_PUBLIC_POLLAR_PUBLISHABLE_KEY;

function PollarAccountBridge({ children }: { children: ReactNode }) {
  const pollar = usePollar();
  const solanaWallet =
    pollar.wallets.find((wallet) => wallet.chain === "SOLANA")?.address ?? null;
  // Demo publish only needs a Pollar session — not email verification or a wallet.
  const ready = pollar.isAuthenticated;

  return (
    <PollarAccountContext.Provider
      value={{
        configured: true,
        authenticated: pollar.isAuthenticated,
        ready,
        configStatus: pollar.configStatus,
        solanaWallet,
        openLogin: pollar.openLoginModal,
        logout: pollar.logout,
        retryConfig: pollar.retryConfig,
        createWallet: async () => {
          const created = await pollar.createWallet();
          const fromResult =
            created && typeof created === "object" && "address" in created
              ? String((created as { address?: string }).address ?? "")
              : "";
          if (fromResult) return fromResult;
          return (
            pollar.wallets.find((wallet) => wallet.chain === "SOLANA")?.address ??
            null
          );
        },
        openWalletBalance: pollar.openWalletBalanceModal,
        openSend: pollar.openSendModal,
        openReceive: pollar.openReceiveModal,
      }}
    >
      {children}
    </PollarAccountContext.Provider>
  );
}

export function PollarAccountProvider({ children }: { children: ReactNode }) {
  if (!apiKey) {
    return (
      <PollarAccountContext.Provider value={unavailable}>
        {children}
      </PollarAccountContext.Provider>
    );
  }

  return (
    <PollarProvider client={{ apiKey }}>
      <PollarAccountBridge>{children}</PollarAccountBridge>
    </PollarProvider>
  );
}

export function usePollarAccount() {
  return useContext(PollarAccountContext);
}
