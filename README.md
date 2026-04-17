# wga-visualizer

Interactive browser for exploring whole-genome alignment blocks from the
multiz100way dataset. Built to develop intuition about how the WGA data
actually looks — which species are present where, how blocks are
fragmented, how conservation depth varies across the genome.

## Layout

```
wga-visualizer/
├── backend/          FastAPI server — reads the parquet index
│   ├── requirements.txt
│   └── server.py
├── frontend/         React + Vite — the browser UI
│   ├── package.json
│   ├── vite.config.js
│   ├── index.html
│   └── src/
└── scripts/
    └── select_species.py   species/divergence-time table used by the backend
```

## Parquet data location

The backend reads a directory of per-chromosome parquet files
(`chr1.parquet`, `chr2.parquet`, …). By default it points to:

```
/large_storage/hsulab/joetey/datasets/wga_parquet_100species_with_human
```

This is hard-coded as the default in `backend/server.py` (see the
`PARQUET_DIR` assignment near the top of the file). Override it without
editing the source by setting the `MULTIZ_PARQUET_DIR` environment
variable before launching the server, e.g.:

```bash
MULTIZ_PARQUET_DIR=/large_storage/hsulab/joetey/datasets/wga_parquet_100species \
  python server.py
```

Other parquet directories that exist on this host:
- `/large_storage/hsulab/joetey/datasets/wga_parquet_100species` (no human row)
- `/large_storage/hsulab/joetey/datasets/wga_parquet_10species`

## Setup and running

### 1. Backend

```bash
cd backend
pip install -r requirements.txt
python server.py
```

Serves on `http://localhost:8000`. Sanity-check with:

```bash
curl http://localhost:8000/api/chromosomes | head -c 200
```

### 2. Frontend

In a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Serves on `http://localhost:5173`. Open that URL in a browser.

The frontend calls the backend directly at `http://localhost:8000/api`
via CORS (the backend sets `allow_origins=["*"]`). To point the
frontend at a different backend URL, set `VITE_API_BASE` when launching
vite, e.g. `VITE_API_BASE=http://host:8000/api npm run dev`.

## API endpoints

- `GET /api/chromosomes` — available chromosomes + aligned-range bounds
- `GET /api/species` — species sorted by divergence time from human
- `GET /api/coverage?chrom=…&start=…&end=…&n_bins=500` — per-species binned coverage (zoomed-out view)
- `GET /api/blocks?chrom=…&start=…&end=…` — individual blocks (zoomed-in view)
- `GET /api/block_detail?chrom=…&start=…&end=…` — gapped sequences for one block

Coverage queries are LRU-cached, so panning/zooming back to a
previously-seen range is instant. Max query range is 20 Mb per call.

There are additional `/api/variants`, `/api/variant_sequence`, and
`/api/variant_context` endpoints powering the variant viewer. They
depend on four files (hg38 FASTA + .fai, plus two variant parquets)
that are too large / too specific to commit. They live on large_storage
alongside the WGA parquet index, and the repo symlinks them in:

```
evoeval/reference/hg38.fa                                → /large_storage/hsulab/joetey/datasets/visualizer_assets/hg38.fa
evoeval/reference/hg38.fa.fai                            → /large_storage/hsulab/joetey/datasets/visualizer_assets/hg38.fa.fai
evoeval/datasets/gpn_star/cosmic.parquet                 → /large_storage/hsulab/joetey/datasets/visualizer_assets/cosmic.parquet
data/filtered_datasets/easy_clinvar_missense_snv.parquet → /large_storage/hsulab/joetey/datasets/visualizer_assets/easy_clinvar_missense_snv.parquet
```

After cloning on a machine that has access to `/large_storage/...`,
recreate them with:

```bash
mkdir -p evoeval/reference evoeval/datasets/gpn_star data/filtered_datasets
ASSETS=/large_storage/hsulab/joetey/datasets/visualizer_assets
ln -sf $ASSETS/hg38.fa                          evoeval/reference/hg38.fa
ln -sf $ASSETS/hg38.fa.fai                      evoeval/reference/hg38.fa.fai
ln -sf $ASSETS/cosmic.parquet                   evoeval/datasets/gpn_star/cosmic.parquet
ln -sf $ASSETS/easy_clinvar_missense_snv.parquet data/filtered_datasets/easy_clinvar_missense_snv.parquet
```

## Using it

- **Chromosome dropdown** — switch between chromosomes
- **Position / range inputs** — jump to a specific locus
- **Scroll wheel over the plot** — zoom in/out centered on the cursor
- **Click-drag on the plot** — pan
- **Click a block** (only visible when zoomed to ≤100kb) — open a panel
  showing the full per-species gapped sequences for that block

## What you'll see

- The top portion of the browser shows all 88 non-primate species as
  horizontal heatmap tracks, ordered by divergence from human (top =
  closest, bottom = most distant).
- Color intensity = alignment density in that bin (more blocks = brighter).
- Color hue encodes phylogenetic depth (blue = close mammals, red = deep
  vertebrates).
- When you zoom in below 100kb, faint vertical lines mark individual block
  boundaries — you'll see the indel junction fragmentation directly.
- When you click a block, the bottom panel opens with every species'
  gapped sequence so you can eyeball the column structure.

## Tips for exploration

- Start with `chr22` at position ~20,000,000 to see a typical coding-dense
  region with good vertebrate coverage.
- Navigate to `chr17:7675088` to see a TP53 region.
- Zoom all the way out (20 Mb) to see overall coverage structure — you'll
  notice gene-dense zones with deep species rows and gene-poor zones where
  only primates/close mammals align.
- Zoom in to ~1-10 kb to see individual blocks; click one to see the
  column-aligned view.
