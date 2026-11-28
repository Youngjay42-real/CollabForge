import type { Metadata } from "next";
import "@solana/wallet-adapter-react-ui/styles.css";
import "@pollar/react/styles.css";
import "./globals.css";
import Providers from "./providers";
export const metadata: Metadata = {
  title: "CollabForge — Build something together",
  description:
    "Fund ideas, reach milestones, and share contribution-weighted project tokens on Solana.",
};
export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" data-theme="dark" data-scroll-behavior="smooth" suppressHydrationWarning>
      <head><script dangerouslySetInnerHTML={{ __html: `try{document.documentElement.dataset.theme=localStorage.getItem("collabforge:theme")==="light"?"light":"dark"}catch{}` }} /></head>
      <body>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
