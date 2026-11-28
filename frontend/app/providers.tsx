"use client";
import dynamic from "next/dynamic";
const WalletRoot = dynamic(() => import("./wallet-root"), {
  ssr: false,
  loading: () => (
    <div className="boot">
      <span className="brand-mark">C</span>
      <p>Opening CollabForge…</p>
    </div>
  ),
});
export default function Providers({ children }: { children: React.ReactNode }) {
  return <WalletRoot>{children}</WalletRoot>;
}
