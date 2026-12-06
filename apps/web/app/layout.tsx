import type { Metadata } from "next";

import AppFrame from "@/components/app-frame";
import { AuthProvider } from "@/components/auth-provider";
import "./globals.css";

export const metadata: Metadata = {
  title: "NATURA-X Research Studio",
  description:
    "Perturbation-response prediction and disease-signature reversal analysis for NX-001.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="font-sans antialiased">
        <AuthProvider>
          <AppFrame>{children}</AppFrame>
        </AuthProvider>
      </body>
    </html>
  );
}
