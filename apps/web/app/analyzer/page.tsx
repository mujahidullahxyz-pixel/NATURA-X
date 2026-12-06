"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { Volcano } from "@/components/charts";
import { Badge, Empty, Field, PageHeader } from "@/components/ui";
import { api, ApiError, formatDate, formatNum } from "@/lib/api";
import type { DatasetDetail, DatasetSummary, Signature, SignatureDetail } from "@/lib/types";

export default function CellAnalyzerPage() {
  const [datasets, setDatasets] = useState<DatasetSummary[]>([]);
  const [dataset, setDataset] = useState<DatasetDetail | null>(null);
  const [datasetId, setDatasetId] = useState("");
  const [signatures, setSignatures] = useState<Signature[]>([]);
  const [selected, setSelected] = useState<SignatureDetail | null>(null);
  const [casePopulation, setCasePopulation] = useState("");
  const [controlPopulation, setControlPopulation] = useState("");
  const [padj, setPadj] = useState(0.1);
  const [lfc, setLfc] = useState(0.5);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadSignatures = useCallback(async (versionId: string) => {
    const list = await api<Signature[]>(`/api/signatures?dataset_version_id=${versionId}`);
    setSignatures(list);
    return list;
  }, []);

  useEffect(() => {
    api<DatasetSummary[]>("/api/datasets").then((list) => {
      setDatasets(list);
      if (list[0]) setDatasetId(list[0].id);
    }).catch((err) => setError(err instanceof Error ? err.message : "Unable to load datasets."));
  }, []);

  useEffect(() => {
    if (!datasetId) return;
    let active = true;
    async function load() {
      try {
        const detail = await api<DatasetDetail>(`/api/datasets/${datasetId}`);
        if (!active) return;
        setDataset(detail);
        setCasePopulation((current) => current || detail.populations[1] || detail.populations[0] || "");
        setControlPopulation((current) => current || detail.populations[0] || "");
        const list = await loadSignatures(detail.version_id);
        if (active) setSelected(list[0] ? await api<SignatureDetail>(`/api/signatures/${list[0].id}`) : null);
      } catch (err) {
        if (active) setError(err instanceof Error ? err.message : "Unable to load dataset.");
      }
    }
    load();
    return () => {
      active = false;
    };
  }, [datasetId, loadSignatures]);

  async function compute(event: React.FormEvent) {
    event.preventDefault();
    if (!dataset) return;
    setBusy(true);
    setError(null);
    try {
      const created = await api<Signature>("/api/signatures", {
        method: "POST",
        body: JSON.stringify({
          dataset_version_id: dataset.version_id,
          name: `${casePopulation} vs ${controlPopulation}`,
          case_population: casePopulation,
          control_population: controlPopulation,
          padj_threshold: padj,
          lfc_threshold: lfc,
        }),
      });
      await loadSignatures(dataset.version_id);
      setSelected(await api<SignatureDetail>(`/api/signatures/${created.id}`));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Signature computation failed.");
    } finally {
      setBusy(false);
    }
  }

  async function openSignature(id: string) {
    setSelected(await api<SignatureDetail>(`/api/signatures/${id}`));
  }

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Cell Analyzer"
        title="Disease signature"
        description="Build the signed disease vector D from unperturbed cells. Treated cells are excluded so the perturbation response cannot leak into the reference signature."
        actions={
          <Link href="/lab" className="btn-ghost">
            Use in Perturbation Lab →
          </Link>
        }
      />

      {error ? (
        <div className="rounded-md border border-signal-danger/40 bg-signal-danger/10 px-4 py-3 text-sm text-signal-danger">
          {error}
        </div>
      ) : null}

      <div className="grid gap-6 xl:grid-cols-[1fr_1.35fr]">
        <div className="space-y-6">
          <section className="panel">
            <div className="panel-header">
              <div>
                <p className="label">Step 1</p>
                <h2 className="mt-0.5 text-sm font-medium text-slate-200">Select context</h2>
              </div>
              {dataset ? <Badge tone="info">{dataset.populations.length} populations</Badge> : null}
            </div>
            <div className="space-y-3 p-4">
              <Field label="Dataset">
                <select className="field" value={datasetId} onChange={(event) => setDatasetId(event.target.value)}>
                  {datasets.map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.name} · {item.n_cells} cells
                    </option>
                  ))}
                </select>
              </Field>
              {dataset ? (
                <>
                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                    <Field label="Disease / case population">
                      <select className="field" value={casePopulation} onChange={(event) => setCasePopulation(event.target.value)}>
                        {dataset.populations.map((population) => (
                          <option key={population} value={population}>
                            {population}
                          </option>
                        ))}
                      </select>
                    </Field>
                    <Field label="Control population">
                      <select className="field" value={controlPopulation} onChange={(event) => setControlPopulation(event.target.value)}>
                        {dataset.populations.map((population) => (
                          <option key={population} value={population}>
                            {population}
                          </option>
                        ))}
                      </select>
                    </Field>
                  </div>
                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                    <Field label="FDR threshold">
                      <input
                        type="number"
                        step="0.01"
                        min="0.001"
                        max="1"
                        className="field"
                        value={padj}
                        onChange={(event) => setPadj(Number(event.target.value))}
                      />
                    </Field>
                    <Field label="|log2FC| threshold">
                      <input
                        type="number"
                        step="0.1"
                        min="0"
                        className="field"
                        value={lfc}
                        onChange={(event) => setLfc(Number(event.target.value))}
                      />
                    </Field>
                  </div>
                  <p className="text-[10px] leading-relaxed text-slate-600">
                    Welch t-test on log1p(CPM), Benjamini–Hochberg correction. D carries the log2FC of
                    genes passing both thresholds.
                  </p>
                  <button onClick={compute} disabled={busy || casePopulation === controlPopulation} className="btn-primary w-full">
                    {busy ? "Computing signature…" : "Compute signature"}
                  </button>
                </>
              ) : (
                <p className="text-xs text-slate-500">Loading dataset…</p>
              )}
            </div>
          </section>

          <section className="panel">
            <div className="panel-header">
              <div>
                <p className="label">Signatures</p>
                <h2 className="mt-0.5 text-sm font-medium text-slate-200">{signatures.length} computed</h2>
              </div>
            </div>
            {signatures.length === 0 ? (
              <div className="p-4">
                <Empty title="No signature yet" body="Choose a case and control population and compute the first signed disease vector." />
              </div>
            ) : (
              <div className="divide-y divide-ink-700/40">
                {signatures.map((signature) => (
                  <button
                    key={signature.id}
                    onClick={() => openSignature(signature.id)}
                    className={`flex w-full items-center justify-between gap-3 px-4 py-3 text-left transition ${
                      selected?.id === signature.id ? "bg-ink-800/60" : "hover:bg-ink-850/60"
                    }`}
                  >
                    <div className="min-w-0">
                      <p className="truncate text-sm text-slate-200">{signature.name}</p>
                      <p className="text-[11px] text-slate-500">
                        {signature.n_genes} genes · {signature.n_up} up / {signature.n_down} down
                      </p>
                    </div>
                    <span className="shrink-0 text-[10px] text-slate-600">{formatDate(signature.created_at)}</span>
                  </button>
                ))}
              </div>
            )}
          </section>
        </div>

        <div className="space-y-6">
          {selected ? (
            <>
              <section className="panel">
                <div className="panel-header">
                  <div className="min-w-0">
                    <p className="label">Signature detail</p>
                    <h2 className="mt-0.5 text-sm font-medium text-slate-200">{selected.name}</h2>
                  </div>
                  <Badge tone="good">{selected.n_genes} signature genes</Badge>
                </div>
                <div className="grid gap-3 border-b border-ink-700/40 p-4 sm:grid-cols-4">
                  <div>
                    <p className="label">Case cells</p>
                    <p className="mt-1 font-mono text-lg text-slate-200">{String((selected.stats as Record<string, number>).case_cells ?? "—")}</p>
                  </div>
                  <div>
                    <p className="label">Control cells</p>
                    <p className="mt-1 font-mono text-lg text-slate-200">{String((selected.stats as Record<string, number>).control_cells ?? "—")}</p>
                  </div>
                  <div>
                    <p className="label">Up / down</p>
                    <p className="mt-1 font-mono text-lg text-slate-200">
                      {selected.n_up} / {selected.n_down}
                    </p>
                  </div>
                  <div>
                    <p className="label">Treated excluded</p>
                    <p className="mt-1 font-mono text-lg text-slate-200">
                      {String((selected.stats as Record<string, number>).excluded_treated_cells ?? 0)}
                    </p>
                  </div>
                </div>
                <div className="p-4">
                  <p className="label mb-2">Volcano · differential expression</p>
                  <Volcano points={selected.de_genes} />
                </div>
              </section>

              <section className="panel">
                <div className="panel-header">
                  <div>
                    <p className="label">Signed vector</p>
                    <h2 className="mt-0.5 text-sm font-medium text-slate-200">Strongest signature genes</h2>
                  </div>
                </div>
                <div className="grid gap-4 p-4 md:grid-cols-2">
                  <div>
                    <p className="label mb-2 text-signal-up">Up in disease</p>
                    <ul className="space-y-1 font-mono text-[11px] text-slate-400">
                      {selected.top_up.map((gene) => (
                        <li key={gene}>{gene}</li>
                      ))}
                    </ul>
                  </div>
                  <div>
                    <p className="label mb-2 text-signal-down">Down in disease</p>
                    <ul className="space-y-1 font-mono text-[11px] text-slate-400">
                      {selected.top_down.map((gene) => (
                        <li key={gene}>{gene}</li>
                      ))}
                    </ul>
                  </div>
                </div>
                <div className="overflow-x-auto border-t border-ink-700/40">
                  <table className="w-full min-w-[480px]">
                    <thead>
                      <tr className="border-b border-ink-700/60">
                        <th className="th">Gene</th>
                        <th className="th">log2FC</th>
                        <th className="th">FDR</th>
                        <th className="th">Direction</th>
                      </tr>
                    </thead>
                    <tbody>
                      {selected.de_genes.slice(0, 12).map((gene) => (
                        <tr key={gene.gene} className="border-b border-ink-700/20 last:border-0">
                          <td className="td font-mono text-xs text-slate-200">{gene.gene}</td>
                          <td className="td font-mono text-xs">{formatNum(gene.log2fc, 2)}</td>
                          <td className="td font-mono text-[11px] text-slate-500">{gene.padj.toExponential(1)}</td>
                          <td className="td text-xs">
                            <Badge tone={gene.log2fc > 0 ? "warn" : "info"}>{gene.log2fc > 0 ? "up" : "down"}</Badge>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>
            </>
          ) : (
            <section className="panel p-4">
              <Empty title="Nothing selected" body="Compute or select a signature to inspect the differential expression profile." />
            </section>
          )}
        </div>
      </div>
    </div>
  );
}
