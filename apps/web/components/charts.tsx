"use client";

import { useMemo } from "react";

export function SignedBars({
  items,
  unit = "LFC",
}: {
  items: { label: string; value: number }[];
  unit?: string;
}) {
  const max = Math.max(...items.map((i) => Math.abs(i.value)), 0.001);
  return (
    <div className="space-y-1.5">
      {items.map((item) => {
        const width = (Math.abs(item.value) / max) * 50;
        const positive = item.value >= 0;
        return (
          <div key={item.label} className="flex items-center gap-2 text-xs">
            <span className="w-16 shrink-0 text-right font-mono text-[11px] text-slate-400">
              {item.label}
            </span>
            <div className="relative h-4 flex-1 rounded-sm bg-ink-850">
              <div className="absolute inset-y-0 left-1/2 w-px bg-ink-700" />
              <div
                className={`absolute inset-y-0.5 ${positive ? "bg-signal-up/80" : "bg-signal-down/80"} rounded-sm`}
                style={
                  positive
                    ? { left: "50%", width: `${width}%` }
                    : { right: "50%", width: `${width}%` }
                }
              />
            </div>
            <span className="w-16 shrink-0 font-mono text-[11px] text-slate-400">
              {item.value >= 0 ? "+" : ""}
              {item.value.toFixed(2)}
            </span>
          </div>
        );
      })}
      <p className="pt-1 text-right text-[10px] text-slate-600">signed {unit}</p>
    </div>
  );
}

export function ScoreTrack({
  score,
  low,
  high,
}: {
  score: number;
  low: number;
  high: number;
}) {
  const position = (value: number) => ((value + 1) / 2) * 100;
  return (
    <div>
      <div className="relative h-8">
        <div className="absolute inset-x-0 top-3 h-2 rounded-full bg-gradient-to-r from-signal-down/40 via-ink-700 to-signal-up/40" />
        <div
          className="absolute top-2.5 h-3 rounded-full bg-white/15"
          style={{ left: `${position(low)}%`, width: `${Math.max(1, position(high) - position(low))}%` }}
          title={`95% interval ${low.toFixed(2)} to ${high.toFixed(2)}`}
        />
        <div
          className="absolute top-1 h-6 w-1 -translate-x-1/2 rounded bg-white"
          style={{ left: `${position(score)}%` }}
          title={`R = ${score.toFixed(3)}`}
        />
      </div>
      <div className="flex justify-between font-mono text-[10px] text-slate-600">
        <span>-1 concordant</span>
        <span>0</span>
        <span>+1 opposing</span>
      </div>
    </div>
  );
}

export function Volcano({
  points,
  height = 220,
}: {
  points: { gene: string; log2fc: number; padj: number; is_deg?: boolean }[];
  height?: number;
}) {
  const width = 520;
  const padding = { top: 20, right: 12, bottom: 24, left: 18 };
  const maxX = Math.max(...points.map((p) => Math.abs(p.log2fc)), 1);
  const maxY = Math.max(...points.map((p) => -Math.log10(Math.max(p.padj, 1e-300))), 1);

  const dots = useMemo(
    () =>
      points.map((point) => {
        const x =
          padding.left +
          ((point.log2fc + maxX) / (2 * maxX)) * (width - padding.left - padding.right);
        const y =
          padding.top +
          (1 - -Math.log10(Math.max(point.padj, 1e-300)) / maxY) *
            (height - padding.top - padding.bottom);
        return { ...point, x, y };
      }),
    [points, maxX, maxY, height],
  );

  return (
    <svg viewBox={`0 0 ${width} ${height}`} className="w-full" role="img" aria-label="Volcano plot of differential expression">
      <line
        x1={padding.left}
        y1={height - padding.bottom}
        x2={width - padding.right}
        y2={height - padding.bottom}
        stroke="#1d3341"
      />
      <line x1={width / 2} y1={padding.top} x2={width / 2} y2={height - padding.bottom} stroke="#1d3341" strokeDasharray="3 3" />
      {dots.map((dot) => (
        <circle
          key={dot.gene}
          cx={dot.x}
          cy={dot.y}
          r={dot.is_deg ? 2.6 : 1.6}
          fill={dot.is_deg ? (dot.log2fc > 0 ? "#f2a65a" : "#5aa9f2") : "#33495a"}
          opacity={dot.is_deg ? 0.95 : 0.6}
        >
          <title>{`${dot.gene}  LFC ${dot.log2fc.toFixed(2)}  padj ${dot.padj.toExponential(2)}`}</title>
        </circle>
      ))}
      <text x={width / 2} y={height - 6} textAnchor="middle" fill="#5a7183" fontSize="9">
        log2 fold change (case vs control)
      </text>
      <text x={padding.left} y={11} fill="#5a7183" fontSize="9">
        ↑ −log10 FDR
      </text>
    </svg>
  );
}

export function GroupedBars({
  genes,
  populations,
  colors,
}: {
  genes: string[];
  populations: Record<string, number[]>;
  colors: string[];
}) {
  const names = Object.keys(populations);
  const max = Math.max(...Object.values(populations).flat(), 0.001);
  const rowHeight = 20;
  const height = genes.length * rowHeight + 10;
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap gap-3">
        {names.map((name, index) => (
          <span key={name} className="flex items-center gap-1.5 text-[10px] text-slate-400">
            <span className="h-2 w-2 rounded-sm" style={{ background: colors[index % colors.length] }} />
            {name}
          </span>
        ))}
      </div>
      <div className="space-y-1">
        {genes.slice(0, 14).map((gene, geneIndex) => (
          <div key={gene} className="flex items-center gap-2">
            <span className="w-16 shrink-0 text-right font-mono text-[10px] text-slate-500">{gene}</span>
            <div className="flex flex-1 items-end gap-1">
              {names.map((name, index) => {
                const value = populations[name][geneIndex] ?? 0;
                return (
                  <div
                    key={name}
                    className="h-2.5 rounded-sm"
                    style={{
                      width: `${Math.max(2, (value / max) * (100 / names.length - 4))}%`,
                      background: colors[index % colors.length],
                      opacity: 0.85,
                    }}
                    title={`${gene} · ${name}: ${value.toFixed(2)}`}
                  />
                );
              })}
            </div>
            <span className="w-10 shrink-0 font-mono text-[10px] text-slate-600">
              {Math.max(...names.map((n) => populations[n][geneIndex] ?? 0)).toFixed(1)}
            </span>
          </div>
        ))}
      </div>
      <p className="pt-1 text-right text-[10px] text-slate-600">mean log1p(CPM)</p>
    </div>
  );
}

export function MiniBars({ values, color = "#22c78a" }: { values: number[]; color?: string }) {
  const max = Math.max(...values, 0.001);
  return (
    <div className="flex h-10 items-end gap-1">
      {values.map((value, index) => (
        <div
          key={index}
          className="w-2 rounded-sm"
          style={{ height: `${Math.max(4, (value / max) * 40)}px`, background: color, opacity: 0.8 }}
          title={value.toFixed(2)}
        />
      ))}
    </div>
  );
}
