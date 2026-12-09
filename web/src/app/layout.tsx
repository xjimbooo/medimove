import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "MediMove",
  description: "Hospital inventory prototype",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    // Browser extensions (Grammarly, wallets) add attributes to <html>/<body> before React loads;
    // don't treat that as a hydration error.
    <html lang="en" suppressHydrationWarning>
      <body suppressHydrationWarning>{children}</body>
    </html>
  );
}
