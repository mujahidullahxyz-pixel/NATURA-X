"use client";

import Link from "next/link";

import type { Warning } from "@/lib/types";

export function PageHeader({
  eyebrow,
  title,
  description,
  actions,
}: {
  eyebrow: string;
  title: string;
  description: string;
  actions?: React.ReactNode;
}) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div>
        <p className="label">{eyebrow}</p>
        <h1 className="mt-1 text-2xl font-semibold tracking-tight text-white">{title}</h1>
        <p className="mt-1 max-w-2xl text-sm text-slate-400">{description}</p>
      </div>
      {actions ? <div className="flex items-center gap-2">{actions}</div> : null}
    </div>
  );
}

export function Badge({
  tone = "neutral",
  children,
}: {
  tone?: "neutral" | "good" | "warn" | "bad" | "info";
  children: React.ReactNode;
}) {
  const tones: Record<string, string> = {
    neutral: "border-ink-700 bg-ink-850 text-slate-300",
    good: "border-accent-500/40 bg-accent-500/10 text-accent-400",
    warn: "border-signal-warn/40 bg-signal-warn/10 text-signal-warn",
    bad: "border-signal-danger/40 bg-signal-danger/10 text-signal-danger",
    info: "border-signal-down/40 bg-signal-down/10 text-signal-down",
  };
  return (
    <span
      className={`inline-flex items-center gap-1 whitespace-nowrap rounded border px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider ${tones[tone]}`}
    >
      {children}
    </span>
  );
}

export function Stat({
  label,
  value,
  hint,
}: {
  label: string;
  value: React.ReactNode;
  hint?: string;
}) {
  return (
    <div className="panel px-4 py-4">
      <p className="label">{label}</p>
      <p className="mt-2 font-mono text-2xl text-white">{value}</p>
      {hint ? <p className="mt-1 text-[11px] text-slate-500">{hint}</p> : null}
    </div>
  );
}

export function Empty({ title, body }: { title: string; body: string }) {
  return (
    <div className="rounded-md border border-dashed border-ink-700 px-4 py-10 text-center">
      <p className="text-sm font-medium text-slate-300">{title}</p>
      <p className="mx-auto mt-1 max-w-md text-xs text-slate-500">{body}</p>
    </div>
  );
}

export function Warnings({ items }: { items: Warning[] }) {
  if (!items.length) return null;
  const tone = (severity: string) =>
    severity === "warning" ? "bad" : severity === "caution" ? "warn" : "info";
  return (
    <div className="space-y-2">
      {items.map((warning) => (
        <div
          key={warning.code + warning.message}
          className="flex items-start gap-3 rounded-md border border-ink-700/70 bg-ink-850/70 px-3 py-2"
        >
          <span className="mt-0.5">
            <Badge tone={tone(warning.severity) as "bad" | "warn" | "info"}>
              {warning.severity}
            </Badge>
          </span>
          <p className="text-xs leading-relaxed text-slate-300">{warning.message}</p>
        </div>
      ))}
    </div>
  );
}

export function BackLink({ href, children }: { href: string; children: React.ReactNode }) {
  return (
    <Link href={href} className="text-xs text-slate-500 transition hover:text-slate-300">
      ← {children}
    </Link>
  );
}

export function Field({
  label,
  children,
  hint,
}: {
  label: string;
  children: React.ReactNode;
  hint?: string;
}) {
  return (
    <label className="block">
      <span className="label">{label}</span>
      <div className="mt-1.5">{children}</div>
      {hint ? <p className="mt-1 text-[11px] text-slate-600">{hint}</p> : null}
    </label>
  );
}
