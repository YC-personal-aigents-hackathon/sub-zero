import type { Metadata } from "next";
import { Schibsted_Grotesk } from "next/font/google";
import ChatPanel from "@/components/ChatPanel";
import DashboardHeader from "@/components/DashboardHeader";
import { DashboardProvider } from "@/components/DashboardProvider";
import "./globals.css";

const body = Schibsted_Grotesk({
  subsets: ["latin"],
  variable: "--font-body",
  display: "swap",
});

export const metadata: Metadata = {
  title: "Subzero",
  description: "Cancel subscriptions and see proof that renewal is off.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={body.variable}>
      <body>
        <DashboardProvider>
          <a className="skip-link" href="#main-content">Skip to content</a>
          <DashboardHeader />
          <main id="main-content" className="page" tabIndex={-1}>{children}</main>
          <ChatPanel />
        </DashboardProvider>
      </body>
    </html>
  );
}
