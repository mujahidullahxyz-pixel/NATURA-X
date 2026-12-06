export interface User {
  id: string;
  email: string;
  name: string;
}

export interface SystemStatus {
  api_version: string;
  database: string;
  inference: {
    default_backend: string;
    simulated: { available: boolean; label: string; description: string };
    cellgemma: {
      available: boolean;
      configured: boolean;
      gpu_available: boolean;
      checkpoint: string;
      decoder: string;
      reference: string;
      reason: string;
    };
  };
  model_versions: ModelVersion[];
  counts: { datasets: number; signatures: number; jobs: number; predictions: number };
  disclaimer: string;
  gpu: { platform: string; python: string; disk_free_gb: number; cpu_count: number; cuda: boolean };
}

export interface ModelVersion {
  id: string;
  name: string;
  backend: string;
  checkpoint: string;
  decoder: string;
  revision: string;
}

export interface DatasetSummary {
  id: string;
  name: string;
  source: string;
  assay: string;
  species: string;
  license: string;
  notes: string;
  checksum: string;
  created_at: string;
  project_id: string | null;
  version_id: string;
  n_cells: number;
  n_genes: number;
  populations: string[];
  perturbation_count: number;
  qc: Record<string, unknown> & { warnings?: string[] };
}

export interface Perturbation {
  id: string;
  name: string;
  target: string | null;
  dose: number | null;
  dose_unit: string | null;
  timepoint_h: number | null;
  cell_line: string | null;
  population: string | null;
  metadata: Record<string, unknown>;
}

export interface DatasetDetail extends DatasetSummary {
  perturbations: Perturbation[];
  provenance: Record<string, unknown>;
}

export interface Signature {
  id: string;
  dataset_version_id: string;
  name: string;
  case_population: string;
  control_population: string;
  method: string;
  n_genes: number;
  n_up: number;
  n_down: number;
  stats: Record<string, unknown>;
  created_at: string;
}

export interface SignatureDetail extends Signature {
  de_genes: { gene: string; log2fc: number; padj: number; p_value: number; is_deg: boolean }[];
  top_up: string[];
  top_down: string[];
  preprocessing: Record<string, unknown>;
}

export interface Job {
  id: string;
  status: "queued" | "running" | "completed" | "failed";
  stage: string;
  progress: number;
  backend: string;
  error: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  params: Record<string, unknown>;
  prediction_id: string | null;
  dataset_name: string | null;
  perturbation_name: string | null;
  signature_name: string | null;
}

export interface GeneRow {
  gene: string;
  rank: number;
  predicted_lfc: number;
  observed_lfc: number | null;
  disease_value: number | null;
  is_deg: boolean;
  direction: string;
}

export interface PathwayRow {
  pathway: string;
  direction: string;
  score: number;
  p_value: number;
  fdr: number;
  n_overlap: number;
  overlap_genes: string[];
  significant: boolean;
}

export interface Warning {
  code: string;
  severity: "info" | "warning" | "caution";
  message: string;
}

export interface Prediction {
  id: string;
  job_id: string;
  backend: string;
  reversal_score: number;
  reversal_score_weighted: number;
  reversal_ci: {
    low: number;
    high: number;
    n_bootstrap: number;
    std: number;
    interpretation: string;
    opposing_genes: { gene: string; disease: number; predicted: number }[];
    concordant_genes: { gene: string; disease: number; predicted: number }[];
    n_genes: number;
  };
  metrics: {
    model?: { pearson: number | null; spearman: number | null; n_genes: number };
    mean_shift_baseline?: { pearson: number | null; spearman: number | null };
    random_baseline?: { pearson: number | null; spearman: number | null };
    deg?: { precision: number | null; recall: number | null; jaccard: number | null };
    replicate_agreement?: number | null;
    skill_vs_mean_shift?: number | null;
  };
  warnings: Warning[];
  ood: boolean;
  provenance: Record<string, unknown>;
  diagnostics: Record<string, unknown>;
  created_at: string;
  gene_results: GeneRow[];
  pathways: PathwayRow[];
  context: Record<string, unknown>;
}

export interface PredictionListItem {
  id: string;
  job_id: string;
  backend: string;
  created_at: string;
  reversal_score: number;
  context: Record<string, string | number | null>;
}
