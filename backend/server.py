"""FastAPI backend for the multiz100way visualizer.

Serves four endpoints:

    GET /api/chromosomes
        → list of available chromosomes + their aligned range bounds

    GET /api/species?exclude_primates=true
        → list of species sorted by divergence time

    GET /api/coverage?chrom=chr22&start=10500000&end=50800000&n_bins=500
        → per-species binned coverage for a genomic range (zoomed-out view)

    GET /api/blocks?chrom=chr22&start=10600000&end=10610000&limit=500
        → individual alignment blocks in a small range (zoomed-in view)

    GET /api/block_detail?chrom=chr22&start=10579331&end=10579350
        → gapped sequences for every species in one specific block

Run with:
    python server.py
    # or
    uvicorn server:app --reload --port 8000
"""
from __future__ import annotations

import os
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.dataset as pads
import pyarrow.parquet as pq
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

# Import SPECIES_DIVERGENCE from the sibling `scripts/` directory so we can
# return species names and divergence times without duplicating the table.
REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts"))
from select_species import (  # type: ignore
    SPECIES_DIVERGENCE,
    PRIMATE_ASSEMBLIES,
    select_n_stratified_assemblies,
)

PARQUET_DIR = os.environ.get(
    "MULTIZ_PARQUET_DIR",
    "/large_storage/hsulab/joetey/datasets/wga_parquet_100species_with_human",
)

# Reference FASTA + variant datasets served by /api/variants and
# /api/variant_sequence. Paths relative to the repo root so the server works
# regardless of where it's launched from.
REFERENCE_FASTA = str(REPO_ROOT / "evoeval" / "reference" / "hg38.fa")

VARIANT_DATASETS: dict[str, dict] = {
    "cosmic": {
        "path": str(REPO_ROOT / "evoeval" / "datasets" / "gpn_star" / "cosmic.parquet"),
        "label_col": "ClinSigSimple_equivalent",  # synthesized from `label` bool
        "positive_label": "pathogenic",
        "negative_label": "benign",
        "gene_col": None,
        "display": "COSMIC (cancer hotspots vs common benign)",
    },
    "easy_clinvar_missense": {
        "path": str(REPO_ROOT / "data" / "filtered_datasets" / "easy_clinvar_missense_snv.parquet"),
        "label_col": "ClinSigSimple",
        "positive_label": "pathogenic",
        "negative_label": "benign",
        "gene_col": "GeneSymbol",
        "display": "ClinVar easy missense (P vs B)",
    },
}

app = FastAPI(title="multiz100way visualizer")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],           # restrict in production
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ─────────────────────────────────────────────────────────────────────────────
# Lazy dataset cache
# ─────────────────────────────────────────────────────────────────────────────

_dataset_cache: dict[str, pads.Dataset] = {}
_bounds_cache: dict[str, tuple[int, int]] = {}
_columns_cache: dict[str, set[str]] = {}


def _get_dataset(chrom: str) -> pads.Dataset:
    if chrom not in _dataset_cache:
        path = os.path.join(PARQUET_DIR, f"{chrom}.parquet")
        if not os.path.exists(path):
            raise HTTPException(status_code=404, detail=f"No parquet for {chrom}")
        _dataset_cache[chrom] = pads.dataset(path, format="parquet")
    return _dataset_cache[chrom]


def _available_columns(chrom: str) -> set[str]:
    """Columns present in this chromosome's parquet. Cached so we only touch
    the schema once. Used to gracefully handle old parquets that don't have
    `score` / `species_*` / `strand` columns yet."""
    if chrom not in _columns_cache:
        _columns_cache[chrom] = set(_get_dataset(chrom).schema.names)
    return _columns_cache[chrom]


def _get_bounds(chrom: str) -> tuple[int, int]:
    """Min/max human_start-end range actually covered by alignment on this chromosome."""
    if chrom not in _bounds_cache:
        dataset = _get_dataset(chrom)
        # Only read the bounds columns — very fast with predicate pushdown off
        table = dataset.to_table(columns=["human_start", "human_end"])
        starts = table["human_start"].to_numpy()
        ends = table["human_end"].to_numpy()
        _bounds_cache[chrom] = (int(starts.min()), int(ends.max()))
    return _bounds_cache[chrom]


# ─────────────────────────────────────────────────────────────────────────────
# API endpoints
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/api/chromosomes")
def list_chromosomes():
    """Return available chromosomes plus their alignment bounds."""
    out = []
    for f in sorted(os.listdir(PARQUET_DIR)):
        if not f.endswith(".parquet"):
            continue
        chrom = f.replace(".parquet", "")
        try:
            lo, hi = _get_bounds(chrom)
        except Exception:
            continue
        out.append({"chrom": chrom, "aligned_start": lo, "aligned_end": hi})

    # Natural sort: chr1, chr2, ..., chr22, chrX, chrY
    def sort_key(row):
        c = row["chrom"].replace("chr", "")
        return (0, int(c)) if c.isdigit() else (1, c)

    out.sort(key=sort_key)
    return {"chromosomes": out}


@app.get("/api/species")
def list_species():
    """Return all species sorted by divergence time from human (ascending).

    Includes the full set (primates and non-primates). The frontend filters
    out primates client-side via a UI toggle so the same API response works
    in both modes.
    """
    out = []
    for asm, (name, mya) in SPECIES_DIVERGENCE.items():
        out.append({
            "assembly": asm,
            "name": name,
            "mya": mya,
            "is_primate": asm in PRIMATE_ASSEMBLIES,
        })
    out.sort(key=lambda s: s["mya"])
    return {"species": out}


from functools import lru_cache
import json as _json

MAX_COVERAGE_RANGE = 20_000_000  # 20 Mb cap — chr1 full scan is ~50s, too slow

# LRU cache for coverage results. Keyed by (chrom, start, end, n_bins).
# Returns the JSON-serialized response body. We cache the bytes rather than the dict
# so downstream mutations can't affect the cache. Primate filtering happens client-side
# via a UI toggle, so the backend always returns the full species set.
@lru_cache(maxsize=128)
def _coverage_cached(chrom: str, start: int, end: int, n_bins: int) -> str:
    return _json.dumps(_compute_coverage(chrom, start, end, n_bins))


def _compute_coverage(chrom: str, start: int, end: int, n_bins: int):
    """Raw coverage + per-bin quality computation.

    For each (species, bin) we return TWO arrays:
      - `coverage`: how many blocks of that species overlap the bin (old behavior).
      - `quality`:  mean `score / (size * n_species)` across those blocks.
                    This is the length- and species-count-normalized alignment
                    quality per bp per pair (see ROAST scoring discussion in
                    the conversation log). Negative values are possible when
                    gap+mismatch contributions exceed match contributions.

    The frontend maps `quality` to opacity so darker=lower-quality alignments
    and brighter=cleaner alignments, even at the same coverage count.
    """
    dataset = _get_dataset(chrom)
    avail = _available_columns(chrom)
    has_score = "score" in avail

    expr = (pads.field("human_start") < end) & (pads.field("human_end") > start)
    cols = ["human_start", "human_end", "assembly"]
    if has_score:
        cols.append("score")
    table = dataset.to_table(filter=expr, columns=cols)

    starts = table["human_start"].to_numpy()
    ends = table["human_end"].to_numpy()

    # ─── Fast assembly → integer ID mapping ────────────────────────────
    # np.unique on 51M string entries was taking ~100s. PyArrow's
    # dictionary_encode does the same work in C and completes in ms.
    asm_col = table["assembly"].combine_chunks().dictionary_encode()
    asm_ids = asm_col.indices.to_numpy().astype(np.int64)
    unique_asms = asm_col.dictionary.to_pylist()
    n_species = len(unique_asms)

    # Clip block ranges to the query window so binning is well-defined
    s_clip = np.maximum(starts, start)
    e_clip = np.minimum(ends, end)
    bin_width = (end - start) / n_bins

    # ─── Per-row quality_proxy = score / (size × n_species_in_block) ───
    # We need n_species per block (the COUNT of rows that share the same
    # (human_start, human_end) key, since each row is one species). Encode
    # (hs, he) as a single 64-bit key so np.unique gives us counts in one pass.
    if has_score:
        scores = table["score"].to_numpy().astype(np.float64)
        # Max human genome chrom ~250M, fits easily in lower 32 bits. Use 40
        # bits for safety against unusual edge cases.
        SHIFT = 1 << 40
        pair_keys = starts.astype(np.int64) * SHIFT + ends.astype(np.int64)
        _, inverse, block_counts = np.unique(pair_keys, return_inverse=True, return_counts=True)
        n_species_in_block = block_counts[inverse].astype(np.float64)
        sizes = (ends - starts).astype(np.float64)
        # Guard against divide-by-zero — any row with zero size or zero n
        # species gets quality 0. The ternary-looking np.where is still
        # vectorized and doesn't actually divide when the condition is false.
        denom = sizes * n_species_in_block
        qualities = np.where(denom > 0, scores / np.where(denom > 0, denom, 1.0), 0.0)
    else:
        qualities = None

    # ─── Vectorized sweep-line coverage ─────────────────────────────────
    # Two np.bincount calls build +1/-1 event arrays in C, we subtract and
    # cumsum to get per-bin coverage for every species in one pass. Same
    # trick works for quality: use the quality value as the bincount weight,
    # then cumsum gives the sum of active qualities at each bin.

    # Per-row start/end bin in the range [0, n_bins+1]
    start_bins = np.clip(
        ((s_clip - start) / bin_width).astype(np.int64), 0, n_bins + 1
    )
    end_bins = np.clip(
        ((e_clip - start) / bin_width).astype(np.int64) + 1, 0, n_bins + 1
    )

    stride = n_bins + 2                              # +1 slack column on each side
    flat_plus  = asm_ids * stride + start_bins       # indices for +1 events
    flat_minus = asm_ids * stride + end_bins         # indices for -1 events
    total_slots = n_species * stride

    # Two bincounts and subtract — pure C, single pass each
    plus_counts  = np.bincount(flat_plus,  minlength=total_slots)
    minus_counts = np.bincount(flat_minus, minlength=total_slots)
    events = (plus_counts - minus_counts).reshape(n_species, stride)
    coverage_matrix = np.cumsum(events, axis=1)[:, :n_bins]

    # Same pattern for quality: weight the +/- events by per-row quality
    # and cumsum to get the running SUM of active qualities per (species, bin).
    # Mean quality = sum / coverage.
    if qualities is not None:
        q_plus = np.bincount(flat_plus, weights=qualities, minlength=total_slots)
        q_minus = np.bincount(flat_minus, weights=qualities, minlength=total_slots)
        q_events = (q_plus - q_minus).reshape(n_species, stride)
        q_sum_matrix = np.cumsum(q_events, axis=1)[:, :n_bins]
        # Cumsum over floats can drift slightly negative in empty bins due to
        # rounding; mask those out with the coverage count.
        with np.errstate(divide="ignore", invalid="ignore"):
            quality_matrix = np.where(
                coverage_matrix > 0,
                q_sum_matrix / np.maximum(coverage_matrix, 1),
                0.0,
            )
    else:
        quality_matrix = None

    species_coverage: dict[str, list[int]] = {
        unique_asms[i]: coverage_matrix[i].tolist()
        for i in range(n_species)
    }
    species_quality: dict[str, list[float]] | None = None
    if quality_matrix is not None:
        species_quality = {
            unique_asms[i]: quality_matrix[i].tolist()
            for i in range(n_species)
        }

    # Emit hg38 first (as the human reference row, mya=0) when present, then
    # all context species in divergence-time order. The reference row is what
    # lets the user see "where does the WGA actually have data on this
    # chromosome at all" — every aligned block shows up here even if no
    # downstream species aligned.
    ordered = []
    if "hg38" in species_coverage:
        ref_row = {
            "assembly": "hg38",
            "name": "human",
            "mya": 0,
            "is_primate": False,
            "coverage": species_coverage["hg38"],
            "is_reference": True,
        }
        if species_quality is not None:
            ref_row["quality"] = species_quality["hg38"]
        ordered.append(ref_row)

    for asm, (name, mya) in sorted(SPECIES_DIVERGENCE.items(), key=lambda x: x[1][1]):
        if asm in species_coverage:
            row = {
                "assembly": asm,
                "name": name,
                "mya": mya,
                "is_primate": asm in PRIMATE_ASSEMBLIES,
                "coverage": species_coverage[asm],
            }
            if species_quality is not None:
                row["quality"] = species_quality[asm]
            ordered.append(row)

    return {
        "chrom": chrom,
        "start": start,
        "end": end,
        "n_bins": n_bins,
        "bin_width": bin_width,
        "has_quality": quality_matrix is not None,
        "species": ordered,
    }


@app.get("/api/coverage")
def get_coverage(
    chrom: str,
    start: int = Query(..., ge=0),
    end: int = Query(..., ge=1),
    n_bins: int = Query(500, ge=10, le=2000),
):
    """Return per-species binned coverage density for a genomic range.

    For each species, we bin [start, end) into `n_bins` equal-width bins and
    count the number of alignment blocks overlapping each bin. Species ordered
    by divergence time. Each row carries `is_primate` so the frontend can
    filter primates client-side via the UI toggle.

    Results are LRU-cached so panning/zooming to a previously-seen range is
    instant. Range is capped at 20 Mb per call — for wider views, the frontend
    should use multiple sub-range queries or raise n_bins.
    """
    if end <= start:
        raise HTTPException(status_code=400, detail="end must be > start")
    if end - start > MAX_COVERAGE_RANGE:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Range too large ({(end-start)/1e6:.1f} Mb). "
                f"Max is {MAX_COVERAGE_RANGE/1e6:.0f} Mb per query."
            ),
        )
    return _json.loads(
        _coverage_cached(chrom, int(start), int(end), int(n_bins))
    )


@app.get("/api/blocks")
def get_blocks(
    chrom: str,
    start: int = Query(..., ge=0),
    end: int = Query(..., ge=1),
    limit: int = Query(500, ge=1, le=5000),
):
    """Return individual alignment blocks overlapping a range.

    For zoomed-in views where the user wants to see per-block structure.
    Each block carries its coordinates and the list of species present.
    Limited to `limit` blocks — if there are more, we truncate and set
    `truncated=True` so the frontend can show a hint.
    """
    if end <= start:
        raise HTTPException(status_code=400, detail="end must be > start")
    if end - start > 10_000_000:
        raise HTTPException(
            status_code=400,
            detail="Range too large for block-level view (max 10 Mb). Use coverage.",
        )

    dataset = _get_dataset(chrom)
    avail = _available_columns(chrom)
    expr = (pads.field("human_start") < end) & (pads.field("human_end") > start)
    cols = ["human_start", "human_end", "assembly"]
    if "score" in avail:
        cols.append("score")
    table = dataset.to_table(filter=expr, columns=cols)

    has_score = "score" in avail
    # Per-block aggregation: group by (human_start, human_end). Score is
    # replicated across all rows in a block, so we take the first non-null.
    # The new parquet format emits an `hg38` row per block carrying the
    # gapped human sequence — we filter it out here so `n_species` keeps its
    # "number of aligned context species" meaning, matching the pre-rebuild
    # behavior of the hover caption.
    blocks: dict[tuple[int, int], dict] = {}
    for i in range(table.num_rows):
        hs = int(table["human_start"][i].as_py())
        he = int(table["human_end"][i].as_py())
        asm = str(table["assembly"][i].as_py())
        key = (hs, he)
        if key not in blocks:
            score_val = None
            if has_score:
                v = table["score"][i].as_py()
                score_val = float(v) if v is not None else None
            blocks[key] = {"species": [], "score": score_val}
        if asm != "hg38":
            blocks[key]["species"].append(asm)

    sorted_blocks = sorted(blocks.items())
    truncated = len(sorted_blocks) > limit
    sorted_blocks = sorted_blocks[:limit]

    return {
        "chrom": chrom,
        "start": start,
        "end": end,
        "total_blocks": len(blocks),
        "truncated": truncated,
        "blocks": [
            {
                "start": hs,
                "end": he,
                "size": he - hs,
                "species": info["species"],
                "n_species": len(info["species"]),
                "score": info["score"],
            }
            for (hs, he), info in sorted_blocks
        ],
    }


@app.get("/api/block_detail")
def get_block_detail(
    chrom: str,
    start: int = Query(..., ge=0),
    end: int = Query(..., ge=1),
):
    """Return the full per-species gapped sequences for one specific block.

    Each row also carries the species' own chrom/start/end/strand (from the
    MAF source field, converted to forward-strand coordinates) so the frontend
    can show the reader where each aligned region actually came from. Older
    parquets without these columns fall back to leaving the fields null.
    """
    dataset = _get_dataset(chrom)
    avail = _available_columns(chrom)
    expr = (
        (pads.field("human_start") == start)
        & (pads.field("human_end") == end)
    )
    cols = ["assembly", "gapped_seq"]
    for opt in ("score", "species_chrom", "species_start", "species_end", "strand"):
        if opt in avail:
            cols.append(opt)
    table = dataset.to_table(filter=expr, columns=cols)

    if table.num_rows == 0:
        raise HTTPException(
            status_code=404,
            detail=f"No block at {chrom}:[{start},{end})",
        )

    def _get(col, i):
        if col in table.column_names:
            v = table[col][i].as_py()
            return v
        return None

    block_score = None
    rows = []
    for i in range(table.num_rows):
        asm = str(table["assembly"][i].as_py())
        seq = str(table["gapped_seq"][i].as_py())
        # hg38 is the reference, not in SPECIES_DIVERGENCE. Give it a friendly
        # display name and mya=0 so the detail table reads naturally instead
        # of showing the "-1 sentinel" used for unknown assemblies.
        if asm == "hg38":
            name, mya = "human", 0
        else:
            name, mya = SPECIES_DIVERGENCE.get(asm, (asm, -1))
        sp_chrom = _get("species_chrom", i)
        sp_start = _get("species_start", i)
        sp_end = _get("species_end", i)
        strand = _get("strand", i)
        row_score = _get("score", i)
        if row_score is not None and block_score is None:
            block_score = float(row_score)
        rows.append({
            "assembly": asm,
            "name": name,
            "mya": mya,
            "is_primate": asm in PRIMATE_ASSEMBLIES,
            "gapped_seq": seq,
            "length": len(seq),
            "gap_count": seq.count("-"),
            "species_chrom": sp_chrom,
            "species_start": int(sp_start) if sp_start is not None else None,
            "species_end": int(sp_end) if sp_end is not None else None,
            "strand": strand,
        })
    rows.sort(key=lambda r: r["mya"])

    return {
        "chrom": chrom,
        "start": start,
        "end": end,
        "span": end - start,
        "n_species": len(rows),
        "score": block_score,
        "rows": rows,
    }


# ─────────────────────────────────────────────────────────────────────────────
# Variant datasets + reference FASTA
# ─────────────────────────────────────────────────────────────────────────────

_variant_table_cache: dict[str, "pa.Table"] = {}


def _load_variant_table(dataset: str):
    """Load a variant dataset parquet once and normalize the label column.

    For COSMIC the raw column is a bool `label` (True=pathogenic). For ClinVar
    it's `ClinSigSimple` (1=pathogenic, 0=benign). We unify on a string
    `label_str` ∈ {"pathogenic", "benign"} so the frontend gets the same shape
    regardless of dataset.
    """
    if dataset in _variant_table_cache:
        return _variant_table_cache[dataset]

    if dataset not in VARIANT_DATASETS:
        raise HTTPException(status_code=404, detail=f"Unknown dataset: {dataset}")

    cfg = VARIANT_DATASETS[dataset]
    path = cfg["path"]
    if not os.path.exists(path):
        raise HTTPException(status_code=500, detail=f"Dataset parquet missing: {path}")

    table = pq.read_table(path)

    # Normalize the label column into a string "pathogenic"/"benign"
    if dataset == "cosmic":
        # `label` is bool — True = pathogenic
        labels = table["label"].to_pylist()
        label_strs = ["pathogenic" if v else "benign" for v in labels]
    else:
        # ClinSigSimple is int — 1 = pathogenic
        labels = table["ClinSigSimple"].to_pylist()
        label_strs = ["pathogenic" if v == 1 else "benign" for v in labels]

    table = table.append_column("label_str", pa.array(label_strs, type=pa.string()))
    _variant_table_cache[dataset] = table
    return table


@app.get("/api/variant_datasets")
def list_variant_datasets():
    """Metadata for all available variant datasets — used to populate the
    tabs in the right-hand variant panel."""
    out = []
    for name, cfg in VARIANT_DATASETS.items():
        try:
            t = _load_variant_table(name)
            n = t.num_rows
            # cheap label counts
            labels = t["label_str"].to_pylist()
            n_pos = sum(1 for x in labels if x == "pathogenic")
            n_neg = n - n_pos
        except HTTPException:
            continue
        out.append({
            "name": name,
            "display": cfg["display"],
            "total": n,
            "n_pathogenic": n_pos,
            "n_benign": n_neg,
            "has_gene": cfg["gene_col"] is not None,
        })
    return {"datasets": out}


@app.get("/api/variants")
def list_variants(
    dataset: str,
    limit: int = Query(200, ge=1, le=2000),
    offset: int = Query(0, ge=0),
    label: str = Query("", description="Filter by 'pathogenic' or 'benign' (empty = all)"),
    coding: str = Query("", description="Filter by 'coding' or 'non-coding' (empty = all)"),
    search: str = Query("", description="Substring match on gene symbol or chrom:pos"),
):
    """Paginated variant listing for the right-hand panel. Returns chrom, pos,
    ref, alt, normalized label, gene, and coding/non-coding class."""
    table = _load_variant_table(dataset)
    cfg = VARIANT_DATASETS[dataset]

    # Label filter
    if label in ("pathogenic", "benign"):
        mask = pc.equal(table["label_str"], label)
        table = table.filter(mask)

    # Coding/non-coding filter — "coding" means genomic_element == "CDS".
    # If the dataset doesn't carry genomic_element, this filter is a no-op
    # (we can't apply the predicate without the column) and a warning header
    # would be overkill here.
    if coding in ("coding", "non-coding") and "genomic_element" in table.column_names:
        if coding == "coding":
            mask = pc.equal(table["genomic_element"], "CDS")
        else:
            mask = pc.not_equal(table["genomic_element"], "CDS")
        table = table.filter(mask)

    # Search filter — substring match on gene (if present) or chrom:pos
    if search:
        needle = search.lower()
        gene_col = cfg["gene_col"]
        chroms = table["chrom"].to_pylist()
        poses = table["pos"].to_pylist()
        genes = table[gene_col].to_pylist() if gene_col else [None] * len(chroms)
        keep = []
        for i, (c, p, g) in enumerate(zip(chroms, poses, genes)):
            if g and needle in str(g).lower():
                keep.append(i)
                continue
            if needle in f"{c}:{p}".lower():
                keep.append(i)
        table = table.take(pa.array(keep, type=pa.int64()))

    total_after_filter = table.num_rows
    table = table.slice(offset, limit)

    chroms = table["chrom"].to_pylist()
    poses = table["pos"].to_pylist()
    refs = table["ref"].to_pylist()
    alts = table["alt"].to_pylist()
    labels = table["label_str"].to_pylist()
    gene_col = cfg["gene_col"]
    genes = table[gene_col].to_pylist() if gene_col else [None] * len(chroms)
    cons_col = "consequence" if "consequence" in table.column_names else None
    cons = table[cons_col].to_pylist() if cons_col else [None] * len(chroms)
    elem_col = "genomic_element" if "genomic_element" in table.column_names else None
    elems = table[elem_col].to_pylist() if elem_col else [None] * len(chroms)

    # Normalize the coding/non-coding call. "Coding" = CDS only — UTRs, splice
    # sites, introns, and intergenic all read as non-coding. This matches the
    # convention the COSMIC/ClinVar stratifications use in evoeval.
    def classify(elem):
        if elem is None:
            return None
        return "coding" if elem == "CDS" else "non-coding"

    variants = []
    for c, p, r, a, lab, g, co, el in zip(chroms, poses, refs, alts, labels, genes, cons, elems):
        variants.append({
            "chrom": c,
            "pos": int(p),
            "ref": r,
            "alt": a,
            "label": lab,
            "gene": g,
            "consequence": co,
            "genomic_element": el,
            "coding_class": classify(el),
        })

    return {
        "dataset": dataset,
        "total": total_after_filter,
        "offset": offset,
        "limit": limit,
        "variants": variants,
    }


# ─── Minimal FAI-based fasta slice reader ─────────────────────────────────
# Avoids the pyfaidx dependency. The .fai index gives (length, byte_offset,
# linebases, linewidth) per chromosome; to read seq[start:end] we seek to the
# corresponding byte range and strip newlines.

_fai_index: dict[str, tuple[int, int, int, int]] | None = None


def _load_fai():
    global _fai_index
    if _fai_index is not None:
        return _fai_index
    fai_path = REFERENCE_FASTA + ".fai"
    if not os.path.exists(fai_path):
        raise HTTPException(status_code=500, detail=f"Missing FAI: {fai_path}")
    idx: dict[str, tuple[int, int, int, int]] = {}
    with open(fai_path) as f:
        for line in f:
            parts = line.rstrip().split("\t")
            if len(parts) < 5:
                continue
            chrom, length, offset, linebases, linewidth = parts[:5]
            idx[chrom] = (int(length), int(offset), int(linebases), int(linewidth))
    _fai_index = idx
    return idx


def _read_fasta_slice(chrom: str, start: int, end: int) -> str:
    idx = _load_fai()
    if chrom not in idx:
        raise HTTPException(status_code=404, detail=f"Chrom not in FASTA: {chrom}")
    length, byte_offset, linebases, linewidth = idx[chrom]
    start = max(0, min(start, length))
    end = max(0, min(end, length))
    if end <= start:
        return ""
    line_start = start // linebases
    col_start = start % linebases
    byte_start = byte_offset + line_start * linewidth + col_start
    # Over-read to cover embedded newlines, then trim to exact length.
    span = end - start
    n_newlines = span // linebases + 2
    raw = b""
    with open(REFERENCE_FASTA, "rb") as f:
        f.seek(byte_start)
        raw = f.read(span + n_newlines)
    seq = raw.replace(b"\n", b"").replace(b"\r", b"")[:span]
    return seq.decode("ascii").upper()


@app.get("/api/variant_sequence")
def get_variant_sequence(
    chrom: str,
    pos: int = Query(..., ge=1),
    window: int = Query(8192, ge=2, le=50_000),
    ref: str = Query("", description="expected ref base for verification"),
):
    """Return a reference window centered on a 1-based variant position.

    The frontend uses this when a user clicks a variant row to show the raw
    human sequence with the variant highlighted — a stopgap until the gapped
    WGA view is wired up.

    `pos` is 1-based (VCF convention); internally we convert to 0-based.
    """
    half = window // 2
    start0 = max(0, pos - 1 - half)
    end0 = start0 + window
    seq = _read_fasta_slice(chrom, start0, end0)
    variant_offset = (pos - 1) - start0  # 0-based offset of the variant base

    observed_ref = seq[variant_offset] if 0 <= variant_offset < len(seq) else ""
    ref_match = None
    if ref:
        ref_match = observed_ref.upper() == ref.upper()

    return {
        "chrom": chrom,
        "pos": pos,
        "window": window,
        "start": start0 + 1,      # 1-based start for display
        "end": start0 + len(seq),  # 1-based inclusive end
        "variant_offset": variant_offset,
        "observed_ref": observed_ref,
        "expected_ref": ref or None,
        "ref_match": ref_match,
        "seq": seq,
    }


@app.get("/api/variant_context")
def get_variant_context(
    chrom: str,
    pos: int = Query(..., ge=1),
    window: int = Query(8192, ge=2, le=50_000),
    n_species: int = Query(10, ge=1, le=50),
    exclude_primates: bool = Query(True),
    filter_size: bool = Query(False, description="Enable the min_fragment_size filter."),
    filter_quality: bool = Query(False, description="Enable the min_quality filter."),
    min_fragment_size: int = Query(20, ge=0, description="Threshold used when filter_size=true."),
    min_quality: float = Query(0.0, description="Threshold used when filter_quality=true."),
):
    """Construct an 'evolutionary context prompt' for one variant.

    Takes the 8192bp human window around the variant, fetches every aligned
    block in that window, runs the adaptive-stratified species selection over
    the species that actually have coverage, and returns for each selected
    species the concatenation of all its aligned fragments (gaps stripped),
    with explicit block boundaries preserved so the frontend can demarcate
    them. The final response also carries the human reference window.

    Two independent fragment filters are available:
      - `filter_size`:    drop fragments shorter than `min_fragment_size` bp
                          (after gap-strip). Empirically the highest-impact
                          filter — typical windows drop ~85% of fragments
                          while keeping ~65% of bp.
      - `filter_quality`: drop fragments whose parent block has
                          quality_proxy = score/(size×n_species) below
                          `min_quality`. Removes net-negative-evidence blocks.

    Both default to false so the raw context is shown unless the user opts in.
    The two filters compose with AND semantics when both are enabled.

    This is the exact construction our WGA-ICL scorer feeds Evo2 at inference
    time — exposing it in the UI so the user can see what the model sees.
    """
    half = window // 2
    win_start = max(0, pos - 1 - half)
    win_end = win_start + window

    # Pull every row overlapping the window in one parquet query.
    dataset = _get_dataset(chrom)
    avail = _available_columns(chrom)
    expr = (pads.field("human_start") < win_end) & (pads.field("human_end") > win_start)
    cols = ["human_start", "human_end", "assembly", "gapped_seq"]
    if "score" in avail:
        cols.append("score")
    for opt in ("species_chrom", "species_start", "species_end", "strand"):
        if opt in avail:
            cols.append(opt)
    table = dataset.to_table(filter=expr, columns=cols)

    # Group rows by (human_start, human_end) → per-block records.
    # block_by_span: key = (hs, he), value = {"score": float, "species_rows": list[dict]}
    from collections import OrderedDict
    blocks: "OrderedDict[tuple[int, int], dict]" = OrderedDict()
    n_rows = table.num_rows
    for i in range(n_rows):
        hs = int(table["human_start"][i].as_py())
        he = int(table["human_end"][i].as_py())
        asm = str(table["assembly"][i].as_py())
        seq = str(table["gapped_seq"][i].as_py())
        score = float(table["score"][i].as_py()) if "score" in table.column_names and table["score"][i].as_py() is not None else None
        sp_chrom = table["species_chrom"][i].as_py() if "species_chrom" in table.column_names else None
        sp_start = table["species_start"][i].as_py() if "species_start" in table.column_names else None
        sp_end = table["species_end"][i].as_py() if "species_end" in table.column_names else None
        strand = table["strand"][i].as_py() if "strand" in table.column_names else None
        key = (hs, he)
        if key not in blocks:
            blocks[key] = {"score": score, "species_rows": []}
        blocks[key]["species_rows"].append({
            "assembly": asm,
            "gapped_seq": seq,
            "species_chrom": sp_chrom,
            "species_start": int(sp_start) if sp_start is not None else None,
            "species_end": int(sp_end) if sp_end is not None else None,
            "strand": strand,
        })

    sorted_block_keys = sorted(blocks.keys())

    # Available species (those with at least one fragment in the window).
    available_assemblies: set[str] = set()
    for (_, _), binfo in blocks.items():
        for r in binfo["species_rows"]:
            if r["assembly"] != "hg38":
                available_assemblies.add(r["assembly"])

    # Run the same adaptive stratified selection the WGA-ICL scorer uses.
    selected: list[str] = select_n_stratified_assemblies(
        n=n_species,
        available=available_assemblies,
        exclude_primates=exclude_primates,
    )

    # For each selected species, walk the blocks in human-order and collect
    # its fragments. Gaps are stripped so the frontend can show a clean
    # context string, but per-fragment bp counts and positions are preserved
    # so block separators can be drawn.
    def clean_bases(s: str) -> str:
        # Alignment rows can contain gaps ('-') and lowercase soft-masked bases.
        # Strip gaps; uppercase so the context matches what Evo2 sees.
        return s.replace("-", "").upper()

    # Pre-compute per-block quality_proxy = score / (size × n_species_in_block).
    # n_species_in_block is just the length of that block's species_rows list
    # (each row is one species contributing to the block). Blocks with no score
    # column get quality_proxy = None and will pass the quality filter only
    # when it's effectively disabled.
    block_quality: dict[tuple[int, int], float | None] = {}
    for (hs, he), binfo in blocks.items():
        score = binfo["score"]
        size = he - hs
        n_sp = len(binfo["species_rows"])
        if score is None or size <= 0 or n_sp <= 0:
            block_quality[(hs, he)] = None
        else:
            block_quality[(hs, he)] = score / (size * n_sp)

    # Resolve filter thresholds. Each filter is independently togglable;
    # disabling a filter sets its cut to a value that never triggers.
    size_cut = min_fragment_size if filter_size else 0
    qual_cut = min_quality if filter_quality else float("-inf")

    species_out = []
    total_frags_before = 0
    total_frags_after = 0
    total_bp_before = 0
    total_bp_after = 0

    for asm in selected:
        if asm == "hg38":
            name, mya = "human", 0
        else:
            name, mya = SPECIES_DIVERGENCE.get(asm, (asm, -1))
        fragments = []
        total_bp = 0
        n_before = 0
        bp_before = 0
        n_dropped_size = 0
        n_dropped_qual = 0
        for (hs, he) in sorted_block_keys:
            binfo = blocks[(hs, he)]
            for r in binfo["species_rows"]:
                if r["assembly"] != asm:
                    continue
                bases = clean_bases(r["gapped_seq"])
                if not bases:
                    continue
                n_before += 1
                bp_before += len(bases)

                q = block_quality[(hs, he)]
                # A fragment passes iff EITHER quality is unknown (legacy
                # parquet, no score) OR quality ≥ cut. Unknown quality only
                # matters when apply_filter=True AND min_quality > -inf.
                fails_size = len(bases) < size_cut
                fails_qual = (
                    q is not None and q < qual_cut
                )
                if fails_size:
                    n_dropped_size += 1
                    continue
                if fails_qual:
                    n_dropped_qual += 1
                    continue

                fragments.append({
                    "human_start": hs,
                    "human_end": he,
                    "block_score": binfo["score"],
                    "block_quality": q,
                    "seq": bases,
                    "length": len(bases),
                    "species_chrom": r["species_chrom"],
                    "species_start": r["species_start"],
                    "species_end": r["species_end"],
                    "strand": r["strand"],
                })
                total_bp += len(bases)

        species_out.append({
            "assembly": asm,
            "name": name,
            "mya": mya,
            "is_primate": asm in PRIMATE_ASSEMBLIES,
            "n_fragments": len(fragments),
            "n_fragments_before_filter": n_before,
            "n_dropped_size": n_dropped_size,
            "n_dropped_quality": n_dropped_qual,
            "total_bp": total_bp,
            "total_bp_before_filter": bp_before,
            "fragments": fragments,
        })
        total_frags_before += n_before
        total_frags_after += len(fragments)
        total_bp_before += bp_before
        total_bp_after += total_bp

    # Human reference window + variant offset for the bottom-of-modal display.
    human_seq = _read_fasta_slice(chrom, win_start, win_end)
    variant_offset_in_window = (pos - 1) - win_start

    return {
        "chrom": chrom,
        "pos": pos,
        "window": window,
        "window_start": win_start + 1,    # 1-based for display
        "window_end": win_start + len(human_seq),
        "n_species_requested": n_species,
        "n_species_available": len(available_assemblies),
        "n_species_selected": len(species_out),
        "n_blocks_in_window": len(sorted_block_keys),
        "exclude_primates": exclude_primates,
        "filter": {
            "filter_size": filter_size,
            "filter_quality": filter_quality,
            "min_fragment_size": min_fragment_size,
            "min_quality": min_quality,
            "total_fragments_before": total_frags_before,
            "total_fragments_after": total_frags_after,
            "total_bp_before": total_bp_before,
            "total_bp_after": total_bp_after,
        },
        "human_seq": human_seq,
        "variant_offset_in_window": variant_offset_in_window,
        "species": species_out,
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("server:app", host="0.0.0.0", port=8000, reload=False)
