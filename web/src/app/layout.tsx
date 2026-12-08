import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "MediMove",
  description: "Hospital inventory prototype",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
