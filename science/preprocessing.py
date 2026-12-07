"""Expression loading, gene harmonization, QC and normalization.

Supports a documented CSV expression format (cells x genes, first column
`cell_id`) and H5AD / AnnData files read directly with h5py (dense or CSR/CSC
X, optional categorical obs). H5AD support covers the common on-disk layout
only; unsupported layouts are rejected with an explicit error rather than
silently coerced.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

SUPPORTED_EXTENSIONS = {".csv", ".tsv", ".h5ad", ".h5"}


class InputFormatError(ValueError):
    """Raised when an input file does not match a supported, documented schema."""


@dataclass
class ExpressionDataset:
    matrix: np.ndarray  # cells x genes, raw (unnormalized) values
    genes: list[str]
    obs: pd.DataFrame

    @property
    def n_cells(self) -> int:
        return int(self.matrix.shape[0])

    @property
    def n_genes(self) -> int:
        return int(self.matrix.shape[1])

    def copy(self) -> "ExpressionDataset":
        return ExpressionDataset(self.matrix.copy(), list(self.genes), self.obs.copy())


def sniff_format(path: str | Path) -> str:
    suffix = Path(path).suffix.lower()
    if suffix in {".csv", ".tsv"}:
        return "csv"
    if suffix in {".h5ad", ".h5"}:
        return "h5ad"
    raise InputFormatError(
        f"Unsupported file type '{suffix}'. Supported: {sorted(SUPPORTED_EXTENSIONS)}"
    )


def read_expression_csv(path: str | Path, sep: str | None = None) -> ExpressionDataset:
    sep = sep or ("\t" if Path(path).suffix.lower() == ".tsv" else ",")
    frame = pd.read_csv(path, sep=sep)
    if frame.empty:
        raise InputFormatError("Expression file contains no rows.")
    id_col = frame.columns[0]
    if id_col.lower() not in {"cell_id", "cell", "index", "barcode"}:
        raise InputFormatError(
            "First column must be a cell identifier named cell_id/barcode/index."
        )
    obs = pd.DataFrame({"cell_id": frame[id_col].astype(str)})
    values = frame.drop(columns=[id_col])
    try:
        matrix = values.to_numpy(dtype=np.float32)
    except (TypeError, ValueError) as exc:
        raise InputFormatError(f"Expression columns must be numeric: {exc}") from exc
    if np.isnan(matrix).all():
        raise InputFormatError("Expression matrix contains no numeric values.")
    if np.isinf(matrix).any():
        raise InputFormatError("Expression matrix contains infinite values.")
    return ExpressionDataset(matrix=matrix, genes=[str(g) for g in values.columns], obs=obs)


def _read_h5ad_group_matrix(group) -> np.ndarray:
    encoding = group.attrs.get("encoding-type", "")
    if isinstance(encoding, bytes):
        encoding = encoding.decode()
    # A dense H5AD stores X as a plain Dataset, which has no .keys(). Only an
    # HDF5 Group can be a sparse matrix container, so probe the layout safely.
    members = set(group.keys()) if hasattr(group, "keys") else set()
    if encoding in {"csr_matrix", "csc_matrix"} or {"data", "indices", "indptr"} <= members:
        from scipy import sparse

        data = group["data"][:]
        indices = group["indices"][:]
        indptr = group["indptr"][:]
        shape = tuple(int(v) for v in group.attrs.get("shape", group["shape"][:]))
        cls = sparse.csr_matrix if encoding != "csc_matrix" else sparse.csc_matrix
        sparse_matrix = cls((data, indices, indptr), shape=shape)
        return np.asarray(sparse_matrix.toarray(), dtype=np.float32)
    if not hasattr(group, "keys"):
        # Dense matrix: X is itself the dataset of values.
        return np.asarray(group[:], dtype=np.float32)
    if "data" in members:
        return np.asarray(group["data"][:], dtype=np.float32)
    raise InputFormatError("Unsupported H5AD matrix layout (expected dense or CSR/CSC).")


def _read_h5ad_index(group) -> list[str]:
    for key in ("_index", "index"):
        if key in group:
            dataset = group[key]
            if isinstance(dataset, np.ndarray):
                return [v.decode() if isinstance(v, bytes) else str(v) for v in dataset]
            return [v.decode() if isinstance(v, bytes) else str(v) for v in dataset[:]]
    raise InputFormatError("H5AD file is missing var/obs index.")


def _read_h5ad_obs(frame) -> pd.DataFrame:
    columns: dict[str, list] = {}
    for key in frame.keys():
        if key in {"_index", "index"}:
            continue  # already used as the cell_id index
        node = frame[key]
        if hasattr(node, "keys") and "categories" in node and "codes" in node:
            cats = [c.decode() if isinstance(c, bytes) else str(c) for c in node["categories"][:]]
            codes = node["codes"][:]
            columns[key] = [cats[c] if c >= 0 else None for c in codes]
        elif isinstance(node, np.ndarray) or hasattr(node, "shape"):
            # Plain (non-categorical) obs column stored as an HDF5 Dataset.
            values = node[:] if hasattr(node, "shape") else node
            columns[key] = [
                v.decode() if isinstance(v, bytes) else v for v in values
            ]
    obs = pd.DataFrame(columns)
    if "_index" in frame:
        obs.insert(0, "cell_id", _read_h5ad_index(frame))
    else:
        obs.insert(0, "cell_id", [f"cell_{i}" for i in range(len(obs))])
    return obs


def read_h5ad(path: str | Path) -> ExpressionDataset:
    import h5py

    with h5py.File(path, "r") as handle:
        if "X" not in handle:
            raise InputFormatError("H5AD file is missing the X matrix.")
        matrix = _read_h5ad_group_matrix(handle["X"])
        var = handle.get("var")
        if var is None:
            raise InputFormatError("H5AD file is missing var/ (gene identifiers).")
        genes = _read_h5ad_index(var)
        obs = _read_h5ad_obs(handle["obs"]) if "obs" in handle else pd.DataFrame(
            {"cell_id": [f"cell_{i}" for i in range(matrix.shape[0])]}
        )
    if matrix.shape[1] != len(genes):
        raise InputFormatError(
            f"Matrix has {matrix.shape[1]} columns but var has {len(genes)} genes."
        )
    return ExpressionDataset(matrix=matrix, genes=genes, obs=obs)


def load_dataset(path: str | Path) -> ExpressionDataset:
    if sniff_format(path) == "csv":
        return read_expression_csv(path)
    return read_h5ad(path)


def attach_metadata(dataset: ExpressionDataset, metadata: pd.DataFrame) -> ExpressionDataset:
    """Join cell-level metadata on cell_id, preserving order."""
    if "cell_id" not in metadata.columns:
        raise InputFormatError("Metadata must include a cell_id column.")
    merged = dataset.obs.merge(metadata, on="cell_id", how="left", validate="one_to_one")
    if len(merged) != dataset.n_cells:
        raise InputFormatError("Metadata join changed the number of cells.")
    return ExpressionDataset(dataset.matrix, dataset.genes, merged)


def harmonize_genes(dataset: ExpressionDataset) -> tuple[ExpressionDataset, dict]:
    """Uppercase symbols, strip Ensembl versions, and collapse duplicates by variance."""
    renamed = []
    for gene in dataset.genes:
        clean = gene.split(".")[0].strip().upper()
        renamed.append(clean)
    dataset = ExpressionDataset(dataset.matrix, renamed, dataset.obs)
    report: dict = {"duplicates_collapsed": 0, "empty_symbols": 0, "original_gene_count": len(renamed)}

    frame = pd.DataFrame(dataset.matrix, columns=renamed)
    keep_columns: dict[str, int] = {}
    for idx, gene in enumerate(renamed):
        keep_columns.setdefault(gene, idx)

    duplicate_groups = {
        gene: [i for i, g in enumerate(renamed) if g == gene]
        for gene, first in keep_columns.items()
        if renamed.count(gene) > 1
    }
    if duplicate_groups:
        variances = dataset.matrix.var(axis=0)
        selected: list[int] = []
        for gene, idxs in duplicate_groups.items():
            selected.append(int(idxs[int(np.argmax(variances[idxs]))]))
            report["duplicates_collapsed"] += len(idxs) - 1
        kept = set(selected)
        keep_idx = [i for i in range(len(renamed)) if renamed.count(renamed[i]) == 1 or i in kept]
    else:
        keep_idx = list(range(len(renamed)))

    genes = [renamed[i] for i in keep_idx]
    matrix = dataset.matrix[:, keep_idx]
    keep_mask = np.array([g != "" for g in genes])
    report["empty_symbols"] = int((~keep_mask).sum())
    genes = [g for g, keep in zip(genes, keep_mask) if keep]
    matrix = matrix[:, keep_mask]
    report["gene_count"] = len(genes)
    _ = frame  # frame retained only for clarity above
    return ExpressionDataset(matrix, genes, dataset.obs), report


def fill_missing(dataset: ExpressionDataset) -> ExpressionDataset:
    matrix = np.nan_to_num(dataset.matrix, nan=0.0, posinf=0.0, neginf=0.0)
    return ExpressionDataset(matrix, dataset.genes, dataset.obs)


def qc_report(dataset: ExpressionDataset) -> dict:
    matrix = dataset.matrix
    per_cell_genes = (matrix > 0).sum(axis=1)
    per_cell_counts = matrix.sum(axis=1)
    per_gene_cells = (matrix > 0).sum(axis=0)
    mito_mask = np.array([g.startswith("MT-") for g in dataset.genes])
    mito_fraction = None
    if mito_mask.any():
        total = per_cell_counts.copy()
        total[total == 0] = 1
        mito_fraction = float(np.median(matrix[:, mito_mask].sum(axis=1) / total))

    warnings: list[str] = []
    if dataset.n_cells < 10:
        warnings.append("Fewer than 10 cells: estimates will be unstable.")
    if dataset.n_genes < 200:
        warnings.append("Fewer than 200 genes: pathway analysis is underpowered.")
    if float(np.median(per_cell_counts)) < 500:
        warnings.append("Low median library size (<500 counts).")
    zero_genes = int((per_gene_cells == 0).sum())
    if zero_genes:
        warnings.append(f"{zero_genes} genes are entirely zero and will be filtered out.")

    return {
        "n_cells": dataset.n_cells,
        "n_genes": dataset.n_genes,
        "median_genes_per_cell": float(np.median(per_cell_genes)),
        "median_counts_per_cell": float(np.median(per_cell_counts)),
        "median_mito_fraction": mito_fraction,
        "zero_genes": zero_genes,
        "warnings": warnings,
    }


def normalize_log1p_cpm(dataset: ExpressionDataset) -> tuple[np.ndarray, dict]:
    """Library-size normalize to CPM, then log1p. Returns (matrix, parameters)."""
    matrix = dataset.matrix.astype(np.float64)
    library = matrix.sum(axis=1, keepdims=True)
    library[library == 0] = 1.0
    cpm = matrix / library * 1_000_000.0
    log_matrix = np.log1p(cpm)
    return log_matrix, {"method": "log1p(CPM)", "target_sum": 1_000_000, "pseudocount": 1.0}


def filter_low_expression(
    dataset: ExpressionDataset, min_cells: int = 3
) -> tuple[ExpressionDataset, dict]:
    expressed = (dataset.matrix > 0).sum(axis=0)
    keep = expressed >= min_cells
    dropped = [g for g, k in zip(dataset.genes, keep) if not k]
    filtered = ExpressionDataset(dataset.matrix[:, keep], [g for g, k in zip(dataset.genes, keep) if k], dataset.obs)
    return filtered, {"min_cells": min_cells, "dropped_genes": dropped[:50], "n_dropped": len(dropped)}


def prepare_for_analysis(
    dataset: ExpressionDataset, min_cells: int = 3
) -> tuple[np.ndarray, list[str], dict]:
    """Full preprocessing chain: harmonize -> fill -> filter -> normalize.

    Returns the log1p(CPM) matrix (cells x genes), the final gene list and a
    provenance record of every step and parameter.
    """
    dataset = fill_missing(dataset)
    dataset, gene_report = harmonize_genes(dataset)
    dataset, filter_report = filter_low_expression(dataset, min_cells=min_cells)
    matrix, norm_params = normalize_log1p_cpm(dataset)
    provenance = {
        "gene_harmonization": gene_report,
        "filtering": filter_report,
        "normalization": norm_params,
        "output_genes": len(dataset.genes),
        "output_cells": dataset.n_cells,
    }
    return matrix, dataset.genes, provenance
