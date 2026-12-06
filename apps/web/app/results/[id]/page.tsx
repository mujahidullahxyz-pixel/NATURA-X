"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";

import { ScoreTrack, SignedBars } from "@/components/charts";
import { BackLink, Badge, PageHeader, Stat, Warnings } from "@/components/ui";
import { api, downloadReport, formatDate, formatNum, formatPct } from "@/lib/api";
import type { Prediction } from "@/lib/types";

export default function ResultsPage() {
  const params = useParams<{ id: string }>();
  const [prediction, setPrediction] = useState<Prediction | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [direction, setDirection] = useState<"all" | "up" | "down">("all");

  useEffect(() => {
    let active = true;
    api<Prediction>(`/api/predictions/${params.id}?gene_limit=600`)
      .then((payload) => active && setPrediction(payload))
      .catch((err) => active && setError(err instanceof Error ? err.message : "Unable to load prediction."));
    return () => {
      active = false;
    };
  }, [params.id]);

  const genes = useMemo(() => {
    if (!prediction) return [];
    return prediction.gene_results.filter((gene) => {
      if (direction !== "all" && gene.direction !== direction) return false;
      if (query && !gene.gene.toLowerCase().includes(query.toLowerCase())) return false;
      return true;
    });
  }, [prediction, query, direction]);

  const topBars = useMemo(
    () =>
      (prediction?.gene_results ?? [])
        .slice(0, 12)
        .map((gene) => ({ label: gene.gene, value: gene.predicted_lfc })),
    [prediction],
  );

  if (error) {
    return (
      <div className="space-y-4">
        <BackLink href="/lab">Perturbation Lab</BackLink>
        <div className="rounded-md border border-signal-danger/40 bg-signal-danger/10 px-4 py-3 text-sm text-signal-danger">
          {error}
        </div>
      </div>
    );
  }

  if (!prediction) {
    return <p className="text-sm text-slate-500">Loading prediction…</p>;
  }

  const ci = prediction.reversal_ci;
  const metrics = prediction.metrics;
  const context = prediction.context as Record<string, string | number | null>;
  const verdict =
    prediction.reversal_score > 0.1
      ? "Opposing"
      : prediction.reversal_score < -0.1
        ? "Concordant"
        : "Ambiguous";

  return (
    <div className="space-y-6">
      <div className="no-print">
        <BackLink href="/lab">Perturbation Lab</BackLink>
      </div>

      <PageHeader
        eyebrow="Results"
        title={`${String(context.perturbation ?? "Perturbation")} · ${String(context.dataset_name ?? "dataset")}`}
        description={`Prediction ${prediction.id.slice(0, 8)} · ${formatDate(prediction.created_at)} · seed ${String(context.seed ?? "—")}`}
        actions={
          <>
            <Badge tone={prediction.backend === "simulated" ? "warn" : "good"}>
              {prediction.backend === "simulated" ? "simulated backend" : "cellgemma"}
            </Badge>
            {prediction.ood ? <Badge tone="warn">OOD flags</Badge> : null}
            <button className="btn-ghost" onClick={() => window.print()}>
              Print report
            </button>
          </>
        }
      />

      <div className="flex flex-wrap gap-2">
        {(["csv", "json", "md"] as const).map((extension) => (
          <button
            key={extension}
            className="btn-ghost text-xs"
            onClick={() => downloadReport(prediction.id, extension).catch(() => setError("Download failed."))}
          >
            Download {extension.toUpperCase()}
          </button>
        ))}
        <span className="self-center text-[11px] text-slate-600">
          Report includes provenance hash, model revision, preprocessing parameters and warnings.
        </span>
      </div>

      <div className="panel p-4">
        <Warnings items={prediction.warnings} />
      </div>

      <div className="grid gap-6 xl:grid-cols-[1.15fr_1fr]">
        <section className="panel">
          <div className="panel-header">
            <div>
              <p className="label">Directional reversal</p>
              <h2 className="mt-0.5 text-sm font-medium text-slate-200">R = −cos(D, P)</h2>
            </div>
            <Badge tone={prediction.reversal_score > 0.1 ? "good" : prediction.reversal_score < -0.1 ? "info" : "neutral"}>
              {verdict}
            </Badge>
          </div>
          <div className="p-4">
            <div className="flex items-end justify-between gap-4">
              <div>
                <p className="font-mono text-4xl text-white">
                  {prediction.reversal_score >= 0 ? "+" : ""}
                  {formatNum(prediction.reversal_score, 3)}
                </p>
                <p className="mt-1 text-[11px] text-slate-500">
                  95% bootstrap interval [{formatNum(ci.low, 2)}, {formatNum(ci.high, 2)}] over{" "}
                  {ci.n_genes} signature genes
                </p>
              </div>
              <div className="shrink-0 text-right text-[11px] text-slate-500">
                <p>weighted score</p>
                <p className="font-mono text-base text-slate-300">{formatNum(prediction.reversal_score_weighted, 3)}</p>
              </div>
            </div>
            <p className="mt-3 text-xs text-slate-400">{ci.interpretation}.</p>
            <div className="mt-5">
              <ScoreTrack score={prediction.reversal_score} low={ci.low} high={ci.high} />
            </div>
            <div className="mt-5 grid gap-4 sm:grid-cols-2">
              <div>
                <p className="label mb-2">Top opposing genes</p>
                <ul className="space-y-1 font-mono text-[11px] text-slate-400">
                  {ci.opposing_genes.slice(0, 6).map((gene) => (
                    <li key={gene.gene} className="flex justify-between gap-2">
                      <span className="text-slate-300">{gene.gene}</span>
                      <span className="text-slate-500">
                        D {gene.disease.toFixed(2)} · P {gene.predicted.toFixed(2)}
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
              <div>
                <p className="label mb-2">Top concordant genes</p>
                <ul className="space-y-1 font-mono text-[11px] text-slate-400">
                  {ci.concordant_genes.slice(0, 6).map((gene) => (
                    <li key={gene.gene} className="flex justify-between gap-2">
                      <span className="text-slate-300">{gene.gene}</span>
                      <span className="text-slate-500">
                        D {gene.disease.toFixed(2)} · P {gene.predicted.toFixed(2)}
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
            </div>
            <p className="mt-4 border-t border-ink-700/40 pt-3 text-[10px] leading-relaxed text-slate-600">
              A positive score indicates opposing directions in the selected expression space. It does not
              prove restoration of healthy function, safety, or clinical benefit.
            </p>
          </div>
        </section>

        <section className="panel">
          <div className="panel-header">
            <div>
              <p className="label">Held-out comparison</p>
              <h2 className="mt-0.5 text-sm font-medium text-slate-200">Prediction vs observed</h2>
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3 border-b border-ink-700/40 p-4">
            <Stat label="Pearson r" value={formatNum(metrics.model?.pearson, 3)} hint={`n = ${metrics.model?.n_genes ?? 0} genes`} />
            <Stat label="Spearman ρ" value={formatNum(metrics.model?.spearman, 3)} hint="rank agreement" />
            <Stat
              label="DEG precision"
              value={formatPct(metrics.deg?.precision, 0)}
              hint={`recall ${formatPct(metrics.deg?.recall, 0)}`}
            />
            <Stat
              label="Replicate agreement"
              value={formatNum(metrics.replicate_agreement, 2)}
              hint="mean pairwise r across simulated replicates"
            />
          </div>
          <div className="space-y-2 p-4 text-[11px]">
            <div className="flex items-center justify-between border-b border-ink-700/30 pb-1">
              <span className="text-slate-500">Mean-shift baseline r</span>
              <span className="font-mono text-slate-300">{formatNum(metrics.mean_shift_baseline?.pearson, 3)}</span>
            </div>
            <div className="flex items-center justify-between border-b border-ink-700/30 pb-1">
              <span className="text-slate-500">Random baseline r</span>
              <span className="font-mono text-slate-300">{formatNum(metrics.random_baseline?.pearson, 3)}</span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-slate-500">Skill over mean-shift</span>
              <span className="font-mono text-slate-300">{formatNum(metrics.skill_vs_mean_shift, 3)}</span>
            </div>
            <p className="pt-2 text-[10px] leading-relaxed text-slate-600">
              Observed response is computed from treated cells vs population-matched vehicle cells in the
              same dataset. This is a held-out perturbation, not independent external validation.
            </p>
          </div>
        </section>
      </div>

      <div className="grid gap-6 xl:grid-cols-[1fr_1fr]">
        <section className="panel">
          <div className="panel-header">
            <div>
              <p className="label">Reconstructed response</p>
              <h2 className="mt-0.5 text-sm font-medium text-slate-200">Largest predicted changes</h2>
            </div>
          </div>
          <div className="p-4">
            <SignedBars items={topBars} />
          </div>
        </section>

        <section className="panel">
          <div className="panel-header">
            <div>
              <p className="label">Pathway interpretation</p>
              <h2 className="mt-0.5 text-sm font-medium text-slate-200">Hypergeometric enrichment</h2>
            </div>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[460px]">
              <thead>
                <tr className="border-b border-ink-700/60">
                  <th className="th">Pathway</th>
                  <th className="th">Direction</th>
                  <th className="th">FDR</th>
                  <th className="th">Overlap</th>
                </tr>
              </thead>
              <tbody>
                {prediction.pathways.slice(0, 9).map((pathway) => (
                  <tr key={pathway.pathway} className="border-b border-ink-700/20 last:border-0">
                    <td className="td text-xs text-slate-200">{pathway.pathway}</td>
                    <td className="td">
                      <Badge tone={pathway.direction === "induced" ? "warn" : "info"}>{pathway.direction}</Badge>
                    </td>
                    <td className="td font-mono text-[11px]">
                      <span className={pathway.significant ? "text-accent-400" : "text-slate-500"}>
                        {pathway.fdr.toFixed(3)}
                      </span>
                    </td>
                    <td className="td font-mono text-[11px] text-slate-400">
                      {pathway.n_overlap} · {pathway.overlap_genes.slice(0, 3).join(", ")}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      </div>

      <section className="panel">
        <div className="panel-header flex-wrap gap-3">
          <div>
            <p className="label">Gene results</p>
            <h2 className="mt-0.5 text-sm font-medium text-slate-200">
              {Math.min(genes.length, 120)} of {genes.length} matching genes
            </h2>
            <p className="mt-0.5 text-[11px] text-slate-600">
              {prediction.gene_results.length} ranked genes loaded; top 120 rendered
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <input
              className="field w-40 py-1 text-xs"
              placeholder="Search gene"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
            />
            <select className="field w-28 py-1 text-xs" value={direction} onChange={(event) => setDirection(event.target.value as "all" | "up" | "down")}>
              <option value="all">All</option>
              <option value="up">Up</option>
              <option value="down">Down</option>
            </select>
          </div>
        </div>
        <div className="max-h-[520px] overflow-auto">
          <table className="w-full min-w-[640px] border-collapse">
            <thead className="sticky top-0 bg-ink-900">
              <tr className="border-b border-ink-700/60">
                <th className="th">#</th>
                <th className="th">Gene</th>
                <th className="th">Predicted LFC</th>
                <th className="th">Observed LFC</th>
                <th className="th">Disease LFC</th>
                <th className="th">DEG</th>
              </tr>
            </thead>
            <tbody>
              {genes.slice(0, 120).map((gene) => (
                <tr key={gene.gene} className="border-b border-ink-700/20 last:border-0">
                  <td className="td font-mono text-[11px] text-slate-600">{gene.rank}</td>
                  <td className="td font-mono text-xs text-slate-200">{gene.gene}</td>
                  <td className={`td font-mono text-xs ${gene.predicted_lfc >= 0 ? "text-signal-up" : "text-signal-down"}`}>
                    {gene.predicted_lfc.toFixed(3)}
                  </td>
                  <td className="td font-mono text-xs text-slate-400">
                    {gene.observed_lfc === null ? "—" : gene.observed_lfc.toFixed(3)}
                  </td>
                  <td className="td font-mono text-xs text-slate-500">
                    {gene.disease_value === null ? "—" : gene.disease_value.toFixed(3)}
                  </td>
                  <td className="td">{gene.is_deg ? <Badge tone="good">yes</Badge> : <span className="text-[11px] text-slate-600">no</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <div className="grid gap-6 xl:grid-cols-[1fr_1fr]">
        <section className="panel">
          <div className="panel-header">
            <div>
              <p className="label">Reproducibility</p>
              <h2 className="mt-0.5 text-sm font-medium text-slate-200">Provenance record</h2>
            </div>
            <span className="font-mono text-[10px] text-slate-600">
              {String((prediction.provenance as Record<string, unknown>).provenance_hash ?? "").slice(0, 12)}
            </span>
          </div>
          <div className="p-4">
            <pre className="max-h-72 overflow-auto rounded bg-ink-950/70 p-3 font-mono text-[10px] leading-relaxed text-slate-500">
              {JSON.stringify(prediction.provenance, null, 2)}
            </pre>
          </div>
        </section>

        <section className="panel">
          <div className="panel-header">
            <div>
              <p className="label">Study context</p>
              <h2 className="mt-0.5 text-sm font-medium text-slate-200">Limitations</h2>
            </div>
          </div>
          <div className="space-y-3 p-4 text-[11px] leading-relaxed text-slate-400">
            <p>
              Cell line <span className="text-slate-200">{context.cell_line ?? "—"}</span>, population{" "}
              <span className="text-slate-200">{context.population ?? "—"}</span>, dose{" "}
              <span className="text-slate-200">{context.dose ?? "—"} {String(context.dose_unit ?? "")}</span>,{" "}
              {String(context.timepoint_h ?? "—")} h.
            </p>
            <ul className="list-disc space-y-1 pl-4 text-slate-500">
              <li>Single dataset and preprocessing configuration; no independent cohort.</li>
              <li>No experimental validation of the predicted response.</li>
              <li>Reversal depends on signature gene selection, thresholds and expression space.</li>
              <li>Viability and toxicity are not measured; stress markers are only a warning heuristic.</li>
              <li>Simulated backend outputs demonstrate the workflow, not biological behaviour.</li>
            </ul>
            <div className="border-t border-ink-700/40 pt-3">
              <Link href="/data" className="text-[11px] text-slate-500 hover:text-slate-300">
                Inspect the underlying dataset →
              </Link>
            </div>
          </div>
        </section>
      </div>
    </div>
  );
}
