"use client";

import Link from "next/link";
import { Suspense } from "react";
import { usePathname } from "next/navigation";
import AgentStatus from "./AgentStatus";

function Navigation({ pathname }: { pathname?: string }) {
  return (
    <nav aria-label="Dashboard">
      <Link href="/" aria-current={pathname === "/" ? "page" : pathname?.startsWith("/subscriptions/") ? "location" : undefined}>Subscriptions</Link>
      <Link href="/activity" aria-current={pathname === "/activity" ? "page" : undefined}>Activity</Link>
    </nav>
  );
}

function ActiveNavigation() {
  return <Navigation pathname={usePathname()} />;
}

export default function DashboardHeader() {
  return (
    <header className="site-header">
      <div className="site-header-inner">
        <Link className="brand" href="/" aria-label="Subzero home">
          <svg viewBox="0 0 28 28" width="26" height="26" aria-hidden="true">
            <rect width="28" height="28" rx="5" fill="currentColor" />
            <path d="M17 10.5c-.7-.7-1.7-1-2.9-1-1.6 0-2.6.8-2.6 2s.9 1.6 2.7 2.1c1.8.5 2.8 1.1 2.8 2.5 0 1.4-1.2 2.4-3 2.4-1.4 0-2.5-.4-3.4-1.3" fill="none" stroke="white" strokeLinecap="round" strokeWidth="2.2" />
          </svg>
          Subzero
        </Link>
        <Suspense fallback={<Navigation />}><ActiveNavigation /></Suspense>
        <AgentStatus />
      </div>
    </header>
  );
}
