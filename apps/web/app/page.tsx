"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { JobTable } from "@/components/job-table";
import { Badge, PageHeader, Stat, Warnings } from "@/components/ui";
import { api, formatNum } from "@/lib/api";
import type { DatasetSummary, Job, Prediction, PredictionListItem, SystemStatus } from "@/lib/types";

const GUARDRAILS = [
  {
    code: "prediction",
    title: "Model predictions",
    body: "Ranked residual genes and reconstructed responses from the inference backend, with parameters and checkpoint recorded.",
  },
  {
    code: "evidence",
    title: "Computational evidence",
    body: "Differential expression, pathway enrichment and a directional reversal score with bootstrap uncertainty.",
  },
  {
    code: "validation",
    title: "Observed comparison",
    body: "Prediction vs held-out observed response with mean-shift and random baselines. Single-dataset, not independent validation.",
  },
];

export default function OverviewPage() {
  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [datasets, setDatasets] = useState<DatasetSummary[]>([]);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [predictions, setPredictions] = useState<PredictionListItem[]>([]);
  const [latest, setLatest] = useState<Prediction | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    async function load() {
      try {
        const [system, datasetList, jobList, predictionList] = await Promise.all([
          api<SystemStatus>("/api/system/status"),
          api<DatasetSummary[]>("/api/datasets"),
          api<Job[]>("/api/jobs?limit=6"),
          api<PredictionListItem[]>("/api/predictions"),
        ]);
        if (!active) return;
        setStatus(system);
        setDatasets(datasetList);
        setJobs(jobList);
        setPredictions(predictionList);
        if (predictionList[0]) {
          setLatest(await api<Prediction>(`/api/predictions/${predictionList[0].id}`));
        }
      } catch (err) {
        if (active) setError(err instanceof Error ? err.message : "Unable to load status.");
      }
    }
    load();
    return () => {
      active = false;
    };
  }, []);

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="NX-001 · Alpha"
        title="Research overview"
        description="One complete NX-001 workflow: disease signature → perturbation response → reversal score → pathway evidence → reproducible report."
        actions={
          <>
            <Link href="/data" className="btn-ghost">
              Import data
            </Link>
            <Link href="/lab" className="btn-primary">
              New prediction
            </Link>
          </>
        }
      />

      {error ? (
        <div className="rounded-md border border-signal-danger/40 bg-signal-danger/10 px-4 py-3 text-sm text-signal-danger">
          {error}
        </div>
      ) : null}

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <Stat label="Datasets" value={status?.counts.datasets ?? "—"} hint="Imported and QC'd expression datasets" />
        <Stat label="Signatures" value={status?.counts.signatures ?? "—"} hint="Signed disease vectors from vehicle cells" />
        <Stat label="Analyses" value={status?.counts.jobs ?? "—"} hint="Prediction jobs executed" />
        <Stat
          label="Latest R score"
          value={latest ? `${latest.reversal_score >= 0 ? "+" : ""}${formatNum(latest.reversal_score, 3)}` : "—"}
          hint="−cosine(disease, predicted); hypothesis only"
        />
      </div>

      <div className="grid gap-6 xl:grid-cols-[1.6fr_1fr]">
        <section className="panel">
          <div className="panel-header">
            <div>
              <p className="label">Recent analyses</p>
              <h2 className="mt-0.5 text-sm font-medium text-slate-200">Prediction jobs</h2>
            </div>
            <Link href="/lab" className="text-xs text-slate-500 hover:text-slate-300">
              Open lab →
            </Link>
          </div>
          <JobTable jobs={jobs} />
        </section>

        <div className="space-y-6">
          <section className="panel">
            <div className="panel-header">
              <div>
                <p className="label">Inference</p>
                <h2 className="mt-0.5 text-sm font-medium text-slate-200">Model availability</h2>
              </div>
              <Badge tone="warn">backend honesty</Badge>
            </div>
            <div className="space-y-4 p-4">
              <div className="rounded-md border border-signal-warn/30 bg-signal-warn/5 p-3">
                <div className="flex items-center justify-between">
                  <p className="text-sm font-medium text-slate-200">Simulated stand-in</p>
                  <Badge tone="good">available</Badge>
                </div>
                <p className="mt-1 text-[11px] leading-relaxed text-slate-400">
                  {status?.inference.simulated.description ?? "Deterministic simulation for workflow development."}
                </p>
                <p className="mt-2 text-[11px] font-medium text-signal-warn">
                  Not CellGemma. Every output is labelled simulated.
                </p>
              </div>
              <div className="rounded-md border border-ink-700 bg-ink-850/60 p-3">
                <div className="flex items-center justify-between">
                  <p className="text-sm font-medium text-slate-200">google/cellgemma-e4b</p>
                  <Badge tone={status?.inference.cellgemma.available ? "good" : "neutral"}>
                    {status?.inference.cellgemma.available ? "ready" : "not configured"}
                  </Badge>
                </div>
                <p className="mt-1 text-[11px] leading-relaxed text-slate-500">
                  {status?.inference.cellgemma.reason ??
                    "Requires a CUDA GPU, the official checkpoint and a dataset-specific ExpressionDecoder."}
                </p>
                <a
                  href={status?.inference.cellgemma.reference}
                  target="_blank"
                  rel="noreferrer"
                  className="mt-2 inline-block text-[11px] text-signal-down hover:underline"
                >
                  Official inference notebook →
                </a>
              </div>
              <dl className="grid grid-cols-2 gap-2 text-[11px]">
                <div>
                  <dt className="text-slate-600">Environment</dt>
                  <dd className="font-mono text-slate-400">
                    {status?.gpu.cuda ? "CUDA GPU" : "CPU only"} · {status?.database}
                  </dd>
                </div>
                <div>
                  <dt className="text-slate-600">API version</dt>
                  <dd className="font-mono text-slate-400">{status?.api_version ?? "—"}</dd>
                </div>
              </dl>
            </div>
          </section>

          <section className="panel">
            <div className="panel-header">
              <div>
                <p className="label">Programme</p>
                <h2 className="mt-0.5 text-sm font-medium text-slate-200">NX-001 scope</h2>
              </div>
            </div>
            <div className="space-y-3 p-4 text-xs leading-relaxed text-slate-400">
              <p>
                Cancer-cell perturbation response. Reproduce a perturbation prediction, then
                evaluate whether predicted responses oppose a disease-associated signature across
                held-out perturbations.
              </p>
              <div className="rounded border border-ink-700 bg-ink-950/50 p-2 font-mono text-[10px] text-slate-500">
                R<sub>j</sub> = −cos(D, P<sub>j</sub>)
              </div>
              <p className="text-[11px] text-slate-500">
                Expansion to tuberculosis and other diseases only after this workflow is validated.
              </p>
            </div>
          </section>
        </div>
      </div>

      <section className="panel">
        <div className="panel-header">
          <div>
            <p className="label">Separation of evidence</p>
            <h2 className="mt-0.5 text-sm font-medium text-slate-200">Guardrails applied to every run</h2>
          </div>
        </div>
        <div className="grid gap-4 p-4 md:grid-cols-3">
          {GUARDRAILS.map((item) => (
            <div key={item.code} className="rounded-md border border-ink-700/70 bg-ink-850/40 p-3">
              <p className="font-mono text-[10px] uppercase tracking-wider text-accent-400">{item.code}</p>
              <p className="mt-1 text-sm font-medium text-slate-200">{item.title}</p>
              <p className="mt-1 text-[11px] leading-relaxed text-slate-500">{item.body}</p>
            </div>
          ))}
        </div>
      </section>

      {latest ? (
        <section className="panel">
          <div className="panel-header">
            <div>
              <p className="label">Latest result</p>
              <h2 className="mt-0.5 text-sm font-medium text-slate-200">
                {String(latest.context.perturbation)} · reversal {formatNum(latest.reversal_score, 3)}
              </h2>
            </div>
            <Link href={`/results/${latest.id}`} className="text-xs text-accent-400 hover:text-accent-500">
              Open report →
            </Link>
          </div>
          <div className="p-4">
            <Warnings items={latest.warnings.slice(0, 3)} />
          </div>
        </section>
      ) : null}
    </div>
  );
}
