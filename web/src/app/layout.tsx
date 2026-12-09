import type { Metadata } from "next";
import { Shell } from "@/components/Shell";
import { RoleProvider } from "@/lib/role";
import "./globals.css";
import "./ims.css";

export const metadata: Metadata = {
  title: "MediMove IMS",
  description: "Hospital inventory management (demo)",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    // Browser extensions add attributes to <html>/<body> before React loads; don't treat that as an error.
    <html lang="en" suppressHydrationWarning>
      <body suppressHydrationWarning>
        <RoleProvider>
          <Shell>{children}</Shell>
        </RoleProvider>
      </body>
    </html>
  );
}
