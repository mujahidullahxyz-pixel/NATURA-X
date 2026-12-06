"use client";

import { useCallback, useEffect, useState } from "react";

import { Badge, Empty, Field, PageHeader, Stat } from "@/components/ui";
import { api, ApiError, formatDate } from "@/lib/api";
import type { DatasetDetail, DatasetSummary } from "@/lib/types";

export default function DataExplorerPage() {
  const [datasets, setDatasets] = useState<DatasetSummary[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<DatasetDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [metadata, setMetadata] = useState<File | null>(null);
  const [name, setName] = useState("");
  const [source, setSource] = useState("upload");
  const [assay, setAssay] = useState("");
  const [license, setLicense] = useState("");
  const [notes, setNotes] = useState("");

  const load = useCallback(async () => {
    try {
      const list = await api<DatasetSummary[]>("/api/datasets");
      setDatasets(list);
      if (!selectedId && list[0]) setSelectedId(list[0].id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to load datasets.");
    }
  }, [selectedId]);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    if (!selectedId) return;
    let active = true;
    api<DatasetDetail>(`/api/datasets/${selectedId}`)
      .then((payload) => active && setDetail(payload))
      .catch((err) => active && setError(err instanceof Error ? err.message : "Unable to load dataset."));
    return () => {
      active = false;
    };
  }, [selectedId]);

  async function upload(event: React.FormEvent) {
    event.preventDefault();
    if (!file) {
      setError("Choose an expression file (.csv, .tsv, .h5ad).");
      return;
    }
    setBusy(true);
    setError(null);
    setNotice(null);
    const form = new FormData();
    form.set("file", file);
    if (metadata) form.set("metadata", metadata);
    form.set("name", name || file.name);
    form.set("source", source);
    form.set("assay", assay);
    form.set("species", "Homo sapiens");
    form.set("license", license);
    form.set("notes", notes);
    try {
      const dataset = await api<DatasetDetail>("/api/datasets/upload", {
        method: "POST",
        body: form,
      });
      setNotice(`Imported ${dataset.name}: ${dataset.n_cells} cells, ${dataset.n_genes} genes.`);
      setFile(null);
      setMetadata(null);
      setName("");
      setSelectedId(dataset.id);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Upload failed.");
    } finally {
      setBusy(false);
    }
  }

  const qc = detail?.qc as
    | { median_genes_per_cell?: number; median_counts_per_cell?: number; zero_genes?: number; warnings?: string[] }
    | undefined;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Data Explorer"
        title="Expression datasets"
        description="Import a documented expression format, inspect QC, confirm populations and perturbations, and keep provenance with every dataset."
      />

      {error ? (
        <div className="rounded-md border border-signal-danger/40 bg-signal-danger/10 px-4 py-3 text-sm text-signal-danger">
          {error}
        </div>
      ) : null}
      {notice ? (
        <div className="rounded-md border border-accent-500/30 bg-accent-500/10 px-4 py-3 text-sm text-accent-400">
          {notice}
        </div>
      ) : null}

      <div className="grid gap-6 xl:grid-cols-[1.55fr_1fr]">
        <div className="space-y-6">
          <section className="panel">
            <div className="panel-header">
              <div>
                <p className="label">Workspace datasets</p>
                <h2 className="mt-0.5 text-sm font-medium text-slate-200">{datasets.length} imported</h2>
              </div>
            </div>
            {datasets.length === 0 ? (
              <div className="p-4">
                <Empty
                  title="No datasets yet"
                  body="Upload a CSV (cells × genes, first column cell_id) with an optional metadata CSV containing population and perturbation columns."
                />
              </div>
            ) : (
              <div className="divide-y divide-ink-700/40">
                {datasets.map((dataset) => (
                  <button
                    key={dataset.id}
                    onClick={() => setSelectedId(dataset.id)}
                    className={`flex w-full flex-col gap-2 px-4 py-3 text-left transition sm:flex-row sm:items-center sm:justify-between ${
                      selectedId === dataset.id ? "bg-ink-800/60" : "hover:bg-ink-850/60"
                    }`}
                  >
                    <div className="min-w-0">
                      <p className="truncate text-sm font-medium text-slate-200">{dataset.name}</p>
                      <p className="mt-0.5 text-[11px] text-slate-500">
                        {dataset.n_cells} cells · {dataset.n_genes} genes · {dataset.perturbation_count} perturbations
                      </p>
                    </div>
                    <div className="flex shrink-0 flex-wrap items-center gap-2">
                      <Badge tone={dataset.source === "synthetic-demo" ? "warn" : "info"}>{dataset.source}</Badge>
                      <span className="text-[11px] text-slate-600">{formatDate(dataset.created_at)}</span>
                    </div>
                  </button>
                ))}
              </div>
            )}
          </section>

          {detail ? (
            <>
              <section className="panel">
                <div className="panel-header">
                  <div>
                    <p className="label">Dataset detail</p>
                    <h2 className="mt-0.5 text-sm font-medium text-slate-200">{detail.name}</h2>
                  </div>
                  <Badge tone={detail.source === "synthetic-demo" ? "warn" : "neutral"}>{detail.source}</Badge>
                </div>
                <div className="grid gap-3 p-4 sm:grid-cols-3">
                  <Stat label="Cells" value={detail.n_cells} />
                  <Stat label="Genes" value={detail.n_genes} />
                  <Stat label="Populations" value={detail.populations.length} hint={detail.populations.join(" · ")} />
                </div>
                <div className="grid gap-3 border-t border-ink-700/40 px-4 py-4 sm:grid-cols-3">
                  <div>
                    <p className="label">Median genes / cell</p>
                    <p className="mt-1 font-mono text-sm text-slate-300">{qc?.median_genes_per_cell?.toFixed(0) ?? "—"}</p>
                  </div>
                  <div>
                    <p className="label">Median counts / cell</p>
                    <p className="mt-1 font-mono text-sm text-slate-300">{qc?.median_counts_per_cell?.toFixed(0) ?? "—"}</p>
                  </div>
                  <div>
                    <p className="label">All-zero genes</p>
                    <p className="mt-1 font-mono text-sm text-slate-300">{qc?.zero_genes ?? "—"}</p>
                  </div>
                </div>
                {qc?.warnings?.length ? (
                  <ul className="space-y-1 border-t border-ink-700/40 px-4 py-3 text-[11px] text-signal-warn">
                    {qc.warnings.map((warning) => (
                      <li key={warning}>• {warning}</li>
                    ))}
                  </ul>
                ) : null}
                <div className="border-t border-ink-700/40 px-4 py-3">
                  <p className="label">License / notes</p>
                  <p className="mt-1 text-[11px] leading-relaxed text-slate-400">
                    {detail.license || "Not specified"} — {detail.notes || "No notes recorded."}
                  </p>
                </div>
              </section>

              <section className="panel">
                <div className="panel-header">
                  <div>
                    <p className="label">Perturbations</p>
                    <h2 className="mt-0.5 text-sm font-medium text-slate-200">
                      {detail.perturbations.length} candidate interventions
                    </h2>
                  </div>
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[560px] border-collapse">
                    <thead>
                      <tr className="border-b border-ink-700/60">
                        <th className="th">Name</th>
                        <th className="th">Target</th>
                        <th className="th">Dose</th>
                        <th className="th">Time</th>
                        <th className="th">Population</th>
                      </tr>
                    </thead>
                    <tbody>
                      {detail.perturbations.map((perturbation) => (
                        <tr key={perturbation.id} className="border-b border-ink-700/30 last:border-0">
                          <td className="td font-medium text-slate-200">{perturbation.name}</td>
                          <td className="td text-xs text-slate-400">{perturbation.target ?? "—"}</td>
                          <td className="td text-xs text-slate-400">
                            {perturbation.dose ?? "—"} {perturbation.dose_unit ?? ""}
                          </td>
                          <td className="td text-xs text-slate-400">{perturbation.timepoint_h ?? "—"} h</td>
                          <td className="td text-xs text-slate-400">{perturbation.population ?? "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>
            </>
          ) : null}
        </div>

        <div className="space-y-6">
          <section className="panel">
            <div className="panel-header">
              <div>
                <p className="label">Import</p>
                <h2 className="mt-0.5 text-sm font-medium text-slate-200">Add expression data</h2>
              </div>
            </div>
            <form onSubmit={upload} className="space-y-3 p-4">
              <Field label="Expression file" hint="CSV/TSV: cells × genes with a cell_id column. H5AD: dense or CSR X.">
                <input
                  type="file"
                  accept=".csv,.tsv,.h5ad,.h5"
                  onChange={(event) => setFile(event.target.files?.[0] ?? null)}
                  className="block w-full text-xs text-slate-400 file:mr-3 file:rounded file:border-0 file:bg-ink-800 file:px-3 file:py-1.5 file:text-xs file:text-slate-200"
                />
              </Field>
              <Field label="Cell metadata (optional)" hint="CSV keyed by cell_id with population/cell_type and perturbation/treatment columns.">
                <input
                  type="file"
                  accept=".csv,.tsv"
                  onChange={(event) => setMetadata(event.target.files?.[0] ?? null)}
                  className="block w-full text-xs text-slate-400 file:mr-3 file:rounded file:border-0 file:bg-ink-800 file:px-3 file:py-1.5 file:text-xs file:text-slate-200"
                />
              </Field>
              <Field label="Dataset name">
                <input className="field" value={name} onChange={(event) => setName(event.target.value)} placeholder="Tahoe subset — MCF7" />
              </Field>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <Field label="Source">
                  <input className="field" value={source} onChange={(event) => setSource(event.target.value)} />
                </Field>
                <Field label="Assay">
                  <input className="field" value={assay} onChange={(event) => setAssay(event.target.value)} placeholder="scRNA-seq" />
                </Field>
              </div>
              <Field label="License / access terms">
                <input className="field" value={license} onChange={(event) => setLicense(event.target.value)} placeholder="e.g. CC BY 4.0, restricted access" />
              </Field>
              <Field label="Notes">
                <textarea className="field min-h-[64px]" value={notes} onChange={(event) => setNotes(event.target.value)} />
              </Field>
              <button type="submit" disabled={busy} className="btn-primary w-full">
                {busy ? "Validating and importing…" : "Validate and import"}
              </button>
              <p className="text-[10px] leading-relaxed text-slate-600">
                The importer validates the schema, harmonizes gene symbols, computes QC and records a
                checksum. Files that do not match a supported format are rejected rather than coerced.
              </p>
            </form>
          </section>

          {detail ? (
            <section className="panel">
              <div className="panel-header">
                <div>
                  <p className="label">Provenance</p>
                  <h2 className="mt-0.5 text-sm font-medium text-slate-200">Immutable record</h2>
                </div>
              </div>
              <div className="space-y-2 p-4 text-[11px]">
                <p className="break-all font-mono text-slate-500">sha256: {detail.checksum || "n/a"}</p>
                <pre className="max-h-64 overflow-auto rounded bg-ink-950/70 p-2 font-mono text-[10px] leading-relaxed text-slate-500">
                  {JSON.stringify(detail.provenance, null, 2)}
                </pre>
              </div>
            </section>
          ) : null}
        </div>
      </div>
    </div>
  );
}
