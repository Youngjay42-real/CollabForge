"use client";
import { useMemo } from "react";
import {
  ConnectionProvider,
  WalletProvider,
} from "@solana/wallet-adapter-react";
import { WalletModalProvider } from "@solana/wallet-adapter-react-ui";
import { PhantomWalletAdapter } from "@solana/wallet-adapter-phantom";
import { SolflareWalletAdapter } from "@solana/wallet-adapter-solflare";
import { RPC_URL } from "@/lib/chain";
import { PollarAccountProvider } from "@/lib/pollar-account";
import { AccountProvider } from "@/lib/account";
export default function WalletRoot({
  children,
}: {
  children: React.ReactNode;
}) {
  const wallets = useMemo(
    () => [new PhantomWalletAdapter(), new SolflareWalletAdapter()],
    [],
  );
  return (
    <ConnectionProvider endpoint={RPC_URL} config={{ commitment: "confirmed" }}>
      <WalletProvider wallets={wallets}>
        <WalletModalProvider>
          <AccountProvider>
            <PollarAccountProvider>{children}</PollarAccountProvider>
          </AccountProvider>
        </WalletModalProvider>
      </WalletProvider>
    </ConnectionProvider>
  );
}
