"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { JobTable } from "@/components/job-table";
import { Badge, Empty, Field, PageHeader } from "@/components/ui";
import { api, ApiError, formatNum } from "@/lib/api";
import type { DatasetDetail, DatasetSummary, Job, Signature } from "@/lib/types";

export default function PerturbationLabPage() {
  const [datasets, setDatasets] = useState<DatasetSummary[]>([]);
  const [datasetId, setDatasetId] = useState("");
  const [dataset, setDataset] = useState<DatasetDetail | null>(null);
  const [signatures, setSignatures] = useState<Signature[]>([]);
  const [signatureId, setSignatureId] = useState("");
  const [perturbationId, setPerturbationId] = useState("");
  const [backend, setBackend] = useState<"simulated" | "cellgemma">("simulated");
  const [seed, setSeed] = useState(7);
  const [dose, setDose] = useState("");
  const [timepoint, setTimepoint] = useState("");
  const [jobs, setJobs] = useState<Job[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadJobs = useCallback(async () => {
    setJobs(await api<Job[]>("/api/jobs?limit=25"));
  }, []);

  useEffect(() => {
    api<DatasetSummary[]>("/api/datasets")
      .then((list) => {
        setDatasets(list);
        if (list[0]) setDatasetId(list[0].id);
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Unable to load datasets."));
    loadJobs().catch(() => undefined);
  }, [loadJobs]);

  useEffect(() => {
    if (!datasetId) return;
    let active = true;
    async function load() {
      try {
        const detail = await api<DatasetDetail>(`/api/datasets/${datasetId}`);
        if (!active) return;
        setDataset(detail);
        setPerturbationId((current) =>
          detail.perturbations.some((p) => p.id === current) ? current : detail.perturbations[0]?.id ?? "",
        );
        const list = await api<Signature[]>(`/api/signatures?dataset_version_id=${detail.version_id}`);
        if (!active) return;
        setSignatures(list);
        setSignatureId((current) =>
          list.some((s) => s.id === current) ? current : list[0]?.id ?? "",
        );
      } catch (err) {
        if (active) setError(err instanceof Error ? err.message : "Unable to load dataset.");
      }
    }
    load();
    return () => {
      active = false;
    };
  }, [datasetId]);

  useEffect(() => {
    const pending = jobs.some((job) => job.status === "queued" || job.status === "running");
    if (!pending) return;
    const timer = setInterval(() => {
      loadJobs().catch(() => undefined);
    }, 2000);
    return () => clearInterval(timer);
  }, [jobs, loadJobs]);

  const selectedPerturbation = dataset?.perturbations.find((p) => p.id === perturbationId);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (!dataset || !signatureId || !perturbationId) return;
    setBusy(true);
    setError(null);
    try {
      await api<Job>("/api/jobs", {
        method: "POST",
        body: JSON.stringify({
          dataset_version_id: dataset.version_id,
          signature_id: signatureId,
          perturbation_id: perturbationId,
          backend,
          seed: Number(seed),
          dose: dose === "" ? null : Number(dose),
          timepoint_h: timepoint === "" ? null : Number(timepoint),
        }),
      });
      await loadJobs();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Submission failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Perturbation Lab"
        title="Prediction run"
        description="Select a compatible perturbation, submit a CellGemma-format job and inspect the reconstructed response against the disease signature and observed data."
      />

      {error ? (
        <div className="rounded-md border border-signal-danger/40 bg-signal-danger/10 px-4 py-3 text-sm text-signal-danger">
          {error}
        </div>
      ) : null}

      <div className="grid gap-6 xl:grid-cols-[1fr_1.4fr]">
        <section className="panel">
          <div className="panel-header">
            <div>
              <p className="label">Configuration</p>
              <h2 className="mt-0.5 text-sm font-medium text-slate-200">Submit a prediction</h2>
            </div>
            <Badge tone={backend === "simulated" ? "warn" : "good"}>
              {backend === "simulated" ? "simulated" : "official"}
            </Badge>
          </div>
          <form onSubmit={submit} className="space-y-3 p-4">
            <Field label="Dataset">
              <select className="field" value={datasetId} onChange={(event) => setDatasetId(event.target.value)}>
                {datasets.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.name}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="Disease signature" hint="Computed from vehicle cells only, on this dataset version.">
              <select className="field" value={signatureId} onChange={(event) => setSignatureId(event.target.value)}>
                {signatures.length === 0 ? <option value="">No signature — create one in Cell Analyzer</option> : null}
                {signatures.map((signature) => (
                  <option key={signature.id} value={signature.id}>
                    {signature.name} ({signature.n_genes} genes)
                  </option>
                ))}
              </select>
            </Field>
            <Field label="Perturbation">
              <select className="field" value={perturbationId} onChange={(event) => setPerturbationId(event.target.value)}>
                {dataset?.perturbations.length === 0 ? <option value="">No perturbations in metadata</option> : null}
                {dataset?.perturbations.map((perturbation) => (
                  <option key={perturbation.id} value={perturbation.id}>
                    {perturbation.name} · {perturbation.target ?? "unknown target"} · {perturbation.dose ?? "?"}{" "}
                    {perturbation.dose_unit ?? ""}
                  </option>
                ))}
              </select>
            </Field>

            {selectedPerturbation ? (
              <div className="grid grid-cols-2 gap-3 rounded-md border border-ink-700/60 bg-ink-950/40 p-3 text-[11px]">
                <p className="text-slate-500">
                  Population<br />
                  <span className="text-slate-300">{selectedPerturbation.population ?? "—"}</span>
                </p>
                <p className="text-slate-500">
                  Cell line<br />
                  <span className="text-slate-300">{selectedPerturbation.cell_line ?? "—"}</span>
                </p>
              </div>
            ) : null}

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <Field label="Dose override">
                <input className="field" value={dose} onChange={(event) => setDose(event.target.value)} placeholder={String(selectedPerturbation?.dose ?? "dataset value")} inputMode="decimal" />
              </Field>
              <Field label="Timepoint override (h)">
                <input className="field" value={timepoint} onChange={(event) => setTimepoint(event.target.value)} placeholder={String(selectedPerturbation?.timepoint_h ?? "dataset value")} inputMode="decimal" />
              </Field>
            </div>

            <Field label="Random seed" hint="Same seed, signature and dataset checksum reproduces the run.">
              <input type="number" className="field" value={seed} onChange={(event) => setSeed(Number(event.target.value))} />
            </Field>

            <Field label="Inference backend">
              <div className="grid gap-2">
                <label className={`flex cursor-pointer items-start gap-2 rounded border p-2 ${backend === "simulated" ? "border-signal-warn/50 bg-signal-warn/5" : "border-ink-700"}`}>
                  <input type="radio" name="backend" checked={backend === "simulated"} onChange={() => setBackend("simulated")} className="mt-1" />
                  <span>
                    <span className="block text-xs font-medium text-slate-200">Simulated stand-in</span>
                    <span className="block text-[10px] leading-relaxed text-slate-500">
                      Deterministic latent-effect simulation. Outputs are labelled simulated and are not CellGemma.
                    </span>
                  </span>
                </label>
                <label className={`flex cursor-pointer items-start gap-2 rounded border p-2 opacity-60 ${backend === "cellgemma" ? "border-accent-500/50" : "border-ink-700"}`}>
                  <input type="radio" name="backend" checked={backend === "cellgemma"} onChange={() => setBackend("cellgemma")} className="mt-1" />
                  <span>
                    <span className="block text-xs font-medium text-slate-200">google/cellgemma-e4b</span>
                    <span className="block text-[10px] leading-relaxed text-slate-500">
                      Requires GPU worker + dataset-specific ExpressionDecoder. Submission is refused on this
                      deployment rather than faked.
                    </span>
                  </span>
                </label>
              </div>
            </Field>

            <button type="submit" disabled={busy || !signatureId || !perturbationId} className="btn-primary w-full">
              {busy ? "Submitting…" : "Submit prediction job"}
            </button>
            <p className="text-[10px] leading-relaxed text-slate-600">
              Jobs run in a background worker. The API returns immediately with a job status and the UI
              polls until the prediction is persisted.
            </p>
          </form>
        </section>

        <div className="space-y-6">
          <section className="panel">
            <div className="panel-header">
              <div>
                <p className="label">Queue</p>
                <h2 className="mt-0.5 text-sm font-medium text-slate-200">Recent jobs</h2>
              </div>
              <span className="text-[11px] text-slate-600">
                {jobs.filter((job) => job.status === "running" || job.status === "queued").length} active
              </span>
            </div>
            <JobTable jobs={jobs} />
          </section>

          {dataset ? (
            <section className="panel">
              <div className="panel-header">
                <div>
                  <p className="label">Baseline context</p>
                  <h2 className="mt-0.5 text-sm font-medium text-slate-200">How this run is scored</h2>
                </div>
              </div>
              <ol className="space-y-3 p-4 text-[11px] leading-relaxed text-slate-400">
                <li>
                  <span className="font-mono text-accent-400">01</span> Predicted response P is compared to
                  the signed disease vector D (case vs control, vehicle cells only).
                </li>
                <li>
                  <span className="font-mono text-accent-400">02</span> Reversal R = −cos(D, P) with a
                  bootstrap interval over signature genes.
                </li>
                <li>
                  <span className="font-mono text-accent-400">03</span> Observed response is computed from
                  treated cells vs population-matched vehicle cells, then Pearson/Spearman, DEG precision and
                  replicate agreement are reported alongside mean-shift and random baselines.
                </li>
                <li>
                  <span className="font-mono text-accent-400">04</span> Stress markers flag runs where
                  reversal may reflect broad toxicity.
                </li>
              </ol>
              <div className="border-t border-ink-700/40 px-4 py-3">
                <Link href="/analyzer" className="text-[11px] text-slate-500 hover:text-slate-300">
                  Need a signature? Open Cell Analyzer →
                </Link>
              </div>
            </section>
          ) : null}
        </div>
      </div>
    </div>
  );
}
