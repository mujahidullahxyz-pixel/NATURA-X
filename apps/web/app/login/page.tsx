"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { useAuth } from "@/components/auth-provider";
import { ApiError } from "@/lib/api";

const DEMO_MODE = process.env.NEXT_PUBLIC_DEMO_MODE === "1";

export default function LoginPage() {
  const router = useRouter();
  const { login, register, user } = useAuth();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState(DEMO_MODE ? "demo@natura-x.org" : "");
  const [password, setPassword] = useState(DEMO_MODE ? "naturax-demo" : "");
  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (user) {
    router.replace("/");
    return null;
  }

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      if (mode === "login") await login(email, password);
      else await register(email, password, name);
      router.replace("/");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to sign in.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid min-h-screen lg:grid-cols-[1.1fr_1fr]">
      <div className="hidden flex-col justify-between border-r border-ink-700/60 p-10 lg:flex">
        <div>
          <div className="flex items-baseline gap-2">
            <span className="text-xl font-semibold tracking-tight text-white">NATURA-X</span>
            <span className="rounded border border-accent-500/40 px-1.5 py-0.5 text-[9px] font-semibold uppercase tracking-widest text-accent-400">
              Research Studio
            </span>
          </div>
          <p className="mt-16 max-w-md text-3xl font-semibold leading-tight text-white">
            Perturbation-aware predictions,{" "}
            <span className="text-accent-400">reproducible evidence</span>, not automated cures.
          </p>
          <p className="mt-5 max-w-md text-sm leading-relaxed text-slate-400">
            NX-001 is one complete research workflow: a supported expression dataset, a signed
            disease signature, a perturbation-response prediction, a transparent reversal score,
            pathway evidence, and a report that separates prediction from observation.
          </p>
          <div className="mt-10 grid max-w-md grid-cols-3 gap-3 text-center">
            {[
              ["Step 1", "Disease signature"],
              ["Step 2", "Predicted response"],
              ["Step 3", "Reversal + evidence"],
            ].map(([code, label]) => (
              <div key={code} className="rounded-md border border-ink-700/70 bg-ink-900/60 p-3">
                <p className="font-mono text-[10px] text-accent-400">{code}</p>
                <p className="mt-1 text-[11px] leading-snug text-slate-400">{label}</p>
              </div>
            ))}
          </div>
        </div>
        <p className="max-w-md text-[11px] leading-relaxed text-slate-600">
          Research infrastructure only. Predictions are computational outputs and must not be used
          for diagnosis or treatment decisions. A disease-signature reversal does not demonstrate
          restoration of healthy cell function, efficacy or safety.
        </p>
      </div>

      <div className="flex items-center justify-center px-6 py-12">
        <form onSubmit={submit} className="w-full max-w-sm">
          <p className="label">Sign in</p>
          <h1 className="mt-1 text-2xl font-semibold text-white">
            {mode === "login" ? "Research workspace" : "Create an account"}
          </h1>
          <p className="mt-1 text-sm text-slate-500">
            {mode === "login"
              ? "Signed in with a secure, HttpOnly session cookie."
              : "Each account gets an isolated project, datasets and results."}
          </p>

          <div className="mt-8 space-y-4">
            {mode === "register" ? (
              <label className="block">
                <span className="label">Name</span>
                <input
                  className="field mt-1.5"
                  value={name}
                  onChange={(event) => setName(event.target.value)}
                  placeholder="Ada Researcher"
                />
              </label>
            ) : null}
            <label className="block">
              <span className="label">Email</span>
              <input
                type="email"
                required
                autoComplete="email"
                className="field mt-1.5"
                value={email}
                onChange={(event) => setEmail(event.target.value)}
              />
            </label>
            <label className="block">
              <span className="label">Password</span>
              <input
                type="password"
                required
                minLength={8}
                autoComplete={mode === "login" ? "current-password" : "new-password"}
                className="field mt-1.5"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
              />
            </label>
          </div>

          {error ? (
            <p className="mt-4 rounded border border-signal-danger/40 bg-signal-danger/10 px-3 py-2 text-xs text-signal-danger">
              {error}
            </p>
          ) : null}

          <button type="submit" disabled={busy} className="btn-primary mt-6 w-full">
            {busy ? "Working…" : mode === "login" ? "Sign in" : "Create account"}
          </button>

          <button
            type="button"
            className="mt-3 w-full text-center text-xs text-slate-500 hover:text-slate-300"
            onClick={() => setMode(mode === "login" ? "register" : "login")}
          >
            {mode === "login" ? "Need an account? Register" : "Already registered? Sign in"}
          </button>

          {DEMO_MODE ? (
            <div className="mt-8 rounded-md border border-ink-700/70 bg-ink-900/60 p-3">
              <p className="label">Demo workspace</p>
              <p className="mt-1 font-mono text-[11px] text-slate-400">
                demo@natura-x.org / naturax-demo
              </p>
              <p className="mt-1 text-[11px] leading-relaxed text-slate-600">
                Development only, seeded with the synthetic NX-001 dataset. Outputs are labelled
                simulated. Production deployments seed no demo account.
              </p>
            </div>
          ) : null}
        </form>
      </div>
    </div>
  );
}
