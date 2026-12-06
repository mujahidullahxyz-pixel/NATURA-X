"use client";

import Link from "next/link";

import { Badge } from "@/components/ui";
import { formatDate } from "@/lib/api";
import type { Job } from "@/lib/types";

export function JobTable({ jobs, showLinks = true }: { jobs: Job[]; showLinks?: boolean }) {
  if (!jobs.length) {
    return (
      <p className="px-4 py-8 text-center text-xs text-slate-500">
        No analyses yet. Submit a perturbation run from the Perturbation Lab.
      </p>
    );
  }

  const tone = (status: string) =>
    status === "completed" ? "good" : status === "failed" ? "bad" : status === "running" ? "info" : "neutral";

  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[720px] border-collapse">
        <thead>
          <tr className="border-b border-ink-700/60">
            <th className="th">Perturbation</th>
            <th className="th">Signature</th>
            <th className="th">Backend</th>
            <th className="th">Status</th>
            <th className="th">Created</th>
            <th className="th text-right">Result</th>
          </tr>
        </thead>
        <tbody>
          {jobs.map((job) => (
            <tr key={job.id} className="border-b border-ink-700/30 last:border-0">
              <td className="td">
                <span className="font-medium text-slate-200">{job.perturbation_name ?? "—"}</span>
                <span className="block text-[11px] text-slate-500">{job.dataset_name ?? job.id.slice(0, 8)}</span>
              </td>
              <td className="td max-w-[220px] truncate text-xs text-slate-400">
                {job.signature_name ?? "—"}
              </td>
              <td className="td">
                <Badge tone={job.backend === "simulated" ? "warn" : "good"}>
                  {job.backend === "simulated" ? "simulated" : "cellgemma"}
                </Badge>
              </td>
              <td className="td">
                <Badge tone={tone(job.status) as "good" | "bad" | "info" | "neutral"}>
                  {job.status}
                </Badge>
                {job.status === "running" ? (
                  <span className="mt-1 block text-[10px] text-slate-500">{job.stage} · {job.progress}%</span>
                ) : null}
                {job.status === "failed" && job.error ? (
                  <span className="mt-1 block max-w-[240px] text-[10px] text-signal-danger">{job.error}</span>
                ) : null}
              </td>
              <td className="td text-xs text-slate-500">{formatDate(job.created_at)}</td>
              <td className="td text-right">
                {showLinks && job.prediction_id ? (
                  <Link
                    href={`/results/${job.prediction_id}`}
                    className="text-xs font-medium text-accent-400 hover:text-accent-500"
                  >
                    Open →
                  </Link>
                ) : (
                  <span className="text-xs text-slate-600">—</span>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
