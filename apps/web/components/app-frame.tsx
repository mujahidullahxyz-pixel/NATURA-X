"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect } from "react";

import { useAuth } from "@/components/auth-provider";

const NAV = [
  { href: "/", label: "Overview", short: "Overview", code: "00" },
  { href: "/data", label: "Data Explorer", short: "Data", code: "01" },
  { href: "/analyzer", label: "Cell Analyzer", short: "Analyzer", code: "02" },
  { href: "/lab", label: "Perturbation Lab", short: "Lab", code: "03" },
];

export default function AppFrame({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { user, loading, logout } = useAuth();
  const isLogin = pathname === "/login";

  useEffect(() => {
    if (!isLogin && !loading && !user) router.replace("/login");
  }, [isLogin, loading, user, router]);

  if (isLogin) return <>{children}</>;

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center">
        <div className="flex items-center gap-3 text-sm text-slate-400">
          <span className="h-2 w-2 animate-pulse rounded-full bg-accent-400" />
          Loading research studio…
        </div>
      </div>
    );
  }

  if (!user) {
    return (
      <div className="flex min-h-screen items-center justify-center text-sm text-slate-400">
        Redirecting to sign in…
      </div>
    );
  }

  return (
    <div className="mx-auto flex min-h-screen w-full max-w-[1500px]">
      <aside className="no-print hidden w-60 shrink-0 flex-col border-r border-ink-700/60 px-4 py-6 md:flex">
        <Link href="/" className="mb-8 block px-2">
          <div className="flex items-baseline gap-2">
            <span className="text-lg font-semibold tracking-tight text-white">NATURA-X</span>
            <span className="rounded border border-accent-500/40 px-1.5 py-0.5 text-[9px] font-semibold uppercase tracking-widest text-accent-400">
              Alpha
            </span>
          </div>
          <p className="mt-1 text-[11px] leading-relaxed text-slate-500">
            Biological intelligence for a healthier world
          </p>
        </Link>

        <nav className="space-y-1">
          {NAV.map((item) => {
            const active = pathname === item.href || (item.href !== "/" && pathname.startsWith(item.href));
            return (
              <Link
                key={item.href}
                href={item.href}
                className={`flex items-center justify-between rounded-md px-3 py-2 text-sm transition ${
                  active
                    ? "bg-ink-800 text-white shadow-[inset_2px_0_0_0_#22c78a]"
                    : "text-slate-400 hover:bg-ink-850 hover:text-slate-200"
                }`}
              >
                <span>{item.label}</span>
                <span className="font-mono text-[10px] text-slate-600">{item.code}</span>
              </Link>
            );
          })}
        </nav>

        <div className="mt-8 rounded-md border border-ink-700/70 bg-ink-850/60 p-3">
          <p className="label">Programme</p>
          <p className="mt-1 text-sm font-medium text-slate-200">NX-001</p>
          <p className="mt-1 text-[11px] leading-relaxed text-slate-500">
            Cancer-cell perturbation response and disease-signature reversal.
          </p>
        </div>

        <div className="mt-auto pt-8">
          <div className="border-t border-ink-700/60 pt-4">
            <p className="truncate text-sm text-slate-300">{user.name}</p>
            <p className="truncate text-[11px] text-slate-500">{user.email}</p>
            <button
              onClick={async () => {
                await logout();
                router.replace("/login");
              }}
              className="mt-2 text-[11px] text-slate-500 underline-offset-2 hover:text-slate-300 hover:underline"
            >
              Sign out
            </button>
          </div>
        </div>
      </aside>

      <div className="min-w-0 flex-1">
        <header className="no-print flex items-center justify-between border-b border-ink-700/60 px-4 py-3 md:hidden">
          <span className="text-sm font-semibold text-white">NATURA-X</span>
          <nav className="flex gap-3 text-xs text-slate-400">
            {NAV.map((item) => (
              <Link key={item.href} href={item.href} className="hover:text-white">
                {item.short}
              </Link>
            ))}
          </nav>
        </header>
        <main className="px-4 py-6 md:px-8 md:py-8">{children}</main>
        <footer className="no-print border-t border-ink-700/40 px-4 py-4 text-[11px] text-slate-600 md:px-8">
          Computational research outputs only. Not a diagnostic device. Experimental validation
          required before any biological or clinical interpretation.
        </footer>
      </div>
    </div>
  );
}
